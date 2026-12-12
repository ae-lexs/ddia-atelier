// Command report turns a finished run into CSVs.
//
// -mode sweep (default): a sweep, one CSV row per step, on stdout.
// -mode phases: a phase run, see phases.go.
//
// It reads results/<run>/run.json (written by k6's handleSummary) for the
// step windows, then asks Prometheus for each window's numbers. The first
// SETTLE_SECONDS of every step are skipped so the ramp between steps does not
// leak into the next step's row.
//
//	go run . -run <run_id>
package main

import (
	"encoding/csv"
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"log"
	"math"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"
)

type runMeta struct {
	RunID         string  `json:"run_id"`
	StartedAtMs   int64   `json:"started_at_ms"`
	StepSeconds   int     `json:"step_seconds"`
	Rates         []int   `json:"rates"`
	RunDurationMs float64 `json:"run_duration_ms"` // shorter than steps × step_seconds when stopped early
	Phases        []phase `json:"phases"`          // phase runs only
	OfferedTotal  float64 `json:"-"`               // phase runs: from k6-summary.json
	Config        struct {
		ClientRetries   int    `json:"clientRetries"`
		ClientTimeoutMs int    `json:"clientTimeoutMs"`
		DeadlineScope   string `json:"deadlineScope"`
		RetryBudget     any    `json:"retryBudget"` // "off" in runs before Session 4, then a bool
		BackoffJitter   bool   `json:"backoffJitter"`
	} `json:"config"`
}

func main() {
	runID := flag.String("run", "", "run id (folder name under results/)")
	results := flag.String("results", "/results", "results directory")
	prom := flag.String("prometheus", "http://prometheus:9090", "Prometheus base URL")
	settle := flag.Int("settle", 15, "seconds skipped at the start of each step")
	mode := flag.String("mode", "sweep", "sweep, phases or compare")
	runs := flag.String("runs", "", "compare: comma-separated run ids")
	flag.Parse()
	if *mode == "compare" {
		os.Exit(compareReport(*prom, *results, strings.Split(*runs, ",")))
	}
	if *runID == "" {
		log.Fatal("-run is required")
	}

	raw, err := os.ReadFile(filepath.Join(*results, *runID, "run.json"))
	if err != nil {
		log.Fatal(err)
	}
	var meta runMeta
	if err := json.Unmarshal(raw, &meta); err != nil {
		log.Fatal(err)
	}
	if *mode == "phases" {
		os.Exit(phaseReport(*prom, filepath.Join(*results, *runID), meta))
	}

	window := meta.StepSeconds - *settle
	r := fmt.Sprintf("[%ds]", window)
	run := fmt.Sprintf(`run_id=%q`, meta.RunID)

	// Column → PromQL. Each is evaluated at the end of the step, over the
	// last `window` seconds of the step.
	columns := []struct {
		name, query string
		scale       float64
	}{
		{"offered_rps", `sum(rate(k6_original_requests_total{` + run + `}` + r + `))`, 1},
		{"goodput_rps", `sum(rate(k6_goodput_total{` + run + `}` + r + `))`, 1},
		{"server_p50_ms", `histogram_quantile(0.50, sum(rate(request_duration_seconds` + r + `)))`, 1000},
		{"server_p99_ms", `histogram_quantile(0.99, sum(rate(request_duration_seconds` + r + `)))`, 1000},
		{"client_p50_ms", `histogram_quantile(0.50, sum(rate(k6_http_req_duration_seconds{` + run + `}` + r + `)))`, 1000},
		{"client_p90_ms", `histogram_quantile(0.90, sum(rate(k6_http_req_duration_seconds{` + run + `}` + r + `)))`, 1000},
		{"client_p99_ms", `histogram_quantile(0.99, sum(rate(k6_http_req_duration_seconds{` + run + `}` + r + `)))`, 1000},
		// Means are rate(sum) / rate(count) of the same histograms: for capacity
		// (Little's law), not for experience.
		{"client_mean_ms", `histogram_sum(sum(rate(k6_http_req_duration_seconds{` + run + `}` + r + `))) / histogram_count(sum(rate(k6_http_req_duration_seconds{` + run + `}` + r + `)))`, 1000},
		{"server_mean_ms", `histogram_sum(sum(rate(request_duration_seconds` + r + `))) / histogram_count(sum(rate(request_duration_seconds` + r + `)))`, 1000},
		{"client_timeouts_per_s", `sum(rate(k6_client_timeouts_total{` + run + `}` + r + `)) or vector(0)`, 1},
		{"server_rps", `sum(rate(requests_total` + r + `))`, 1},
		{"cache_hit_ratio", `sum(rate(cache_hits_total` + r + `)) / (sum(rate(cache_hits_total` + r + `)) + sum(rate(cache_misses_total` + r + `)))`, 1},
		{"db_pool_wait_p99_ms", `histogram_quantile(0.99, sum(rate(db_pool_wait_seconds` + r + `)))`, 1000},
		{"avg_inflight", `avg_over_time(sum(inflight_requests)[` + strconv.Itoa(window) + `s:1s])`, 1},
		{"max_inflight", `max_over_time(sum(inflight_requests)[` + strconv.Itoa(window) + `s:1s])`, 1},
		{"service_cpu_cores", `sum(rate(container_cpu_usage_seconds_total{container_label_com_docker_compose_project="metastable-lab",container_label_com_docker_compose_service="service"}` + r + `))`, 1},
		{"dropped_iterations", `sum(increase(k6_dropped_iterations_total{` + run + `}` + r + `)) or vector(0)`, 1},
		// Time outside the handler: what the client saw minus what the handler saw
		// (network, accept queue, scheduling, k6 itself).
		{"outside_handler_p50_ms", `histogram_quantile(0.50, sum(rate(k6_http_req_duration_seconds{` + run + `}` + r + `))) - histogram_quantile(0.50, sum(rate(request_duration_seconds` + r + `)))`, 1000},
		{"outside_handler_p99_ms", `histogram_quantile(0.99, sum(rate(k6_http_req_duration_seconds{` + run + `}` + r + `))) - histogram_quantile(0.99, sum(rate(request_duration_seconds` + r + `)))`, 1000},
	}

	out := csv.NewWriter(os.Stdout)
	header := []string{"step", "target_rps", "window_start_utc", "window_end_utc"}
	for _, c := range columns {
		header = append(header, c.name)
	}
	header = append(header, "server_not_found", "client_not_found")
	out.Write(header)

	// A sweep stopped early reports only the steps that ran to completion.
	steps := len(meta.Rates)
	if meta.RunDurationMs > 0 {
		if done := int((meta.RunDurationMs + 2000) / float64(meta.StepSeconds*1000)); done < steps {
			steps = done
			log.Printf("sweep stopped early: %d of %d steps completed", steps, len(meta.Rates))
		}
	}
	for i, rate := range meta.Rates[:steps] {
		stepStart := time.UnixMilli(meta.StartedAtMs).Add(time.Duration(i*meta.StepSeconds) * time.Second)
		end := stepStart.Add(time.Duration(meta.StepSeconds) * time.Second)
		row := []string{
			strconv.Itoa(i + 1), strconv.Itoa(rate),
			end.Add(-time.Duration(window) * time.Second).UTC().Format(time.RFC3339),
			end.UTC().Format(time.RFC3339),
		}
		for _, c := range columns {
			v, err := instant(*prom, c.query, end)
			if err != nil {
				log.Printf("step %d %s: %v", i+1, c.name, err)
			}
			row = append(row, format(v*c.scale))
		}
		// 404s over the whole step, not just the window.
		row = append(row,
			format(counterDelta(*prom, serverNotFound, stepStart, end)),
			format(counterDelta(*prom, clientNotFound(run), stepStart, end)))
		out.Write(row)
	}
	out.Flush()

	// The key generator only produces seeded ids, so any 404 means the run is
	// not the run we think it is. Fail loudly after writing the CSV.
	runStart := time.UnixMilli(meta.StartedAtMs)
	runEnd := runStart.Add(time.Duration(steps*meta.StepSeconds) * time.Second)
	srv := counterDelta(*prom, serverNotFound, runStart, runEnd)
	cli := counterDelta(*prom, clientNotFound(run), runStart, runEnd)
	if srv > 0 || cli > 0 {
		log.Printf("FAIL: not_found during the run: server %.0f, client %.0f", srv, cli)
		os.Exit(3)
	}
	log.Printf("check: no not_found during the run")
}

// instant runs one PromQL instant query at a whole second and returns its
// single value (NaN if empty).
func instant(base, query string, at time.Time) (float64, error) {
	return instantMs(base, query, at.Truncate(time.Second))
}

// instantMs is instant at millisecond precision (the phase report: phases
// start at k6's own millisecond zero).
func instantMs(base, query string, at time.Time) (float64, error) {
	q := url.Values{"query": {query}, "time": {strconv.FormatFloat(float64(at.UnixMilli())/1000, 'f', 3, 64)}}
	resp, err := http.Get(base + "/api/v1/query?" + q.Encode())
	if err != nil {
		return math.NaN(), err
	}
	defer resp.Body.Close()
	body, _ := io.ReadAll(resp.Body)
	var pr struct {
		Status string `json:"status"`
		Error  string `json:"error"`
		Data   struct {
			Result []struct {
				Value [2]any `json:"value"`
			} `json:"result"`
		} `json:"data"`
	}
	if err := json.Unmarshal(body, &pr); err != nil {
		return math.NaN(), err
	}
	if pr.Status != "success" {
		return math.NaN(), fmt.Errorf("%s", pr.Error)
	}
	if len(pr.Data.Result) == 0 {
		return math.NaN(), nil
	}
	s, _ := pr.Data.Result[0].Value[1].(string)
	return strconv.ParseFloat(s, 64)
}

func format(v float64) string {
	if math.IsNaN(v) || math.IsInf(v, 0) {
		return ""
	}
	return strconv.FormatFloat(v, 'f', 2, 64)
}

const serverNotFound = `sum(requests_total{outcome="not_found"})`

func clientNotFound(run string) string { return `sum(k6_not_found_total{` + run + `})` }

// counterDelta is a counter's value at end minus its value at start, where a
// series that does not exist yet counts as 0. increase() would miss the first
// sample of a series created inside the window, which is exactly the case of
// a first 404.
func counterDelta(base, query string, start, end time.Time) float64 {
	q := query + " or vector(0)"
	a, err1 := instant(base, q, start)
	b, err2 := instant(base, q, end)
	if err1 != nil || err2 != nil {
		log.Printf("counterDelta %s: %v %v", query, err1, err2)
		return math.NaN()
	}
	return b - a
}

// labelsAt runs one PromQL instant query and returns the label sets of its series.
func labelsAt(base, query string, at time.Time) ([]map[string]string, error) {
	q := url.Values{"query": {query}, "time": {strconv.FormatFloat(float64(at.UnixMilli())/1000, 'f', 3, 64)}}
	resp, err := http.Get(base + "/api/v1/query?" + q.Encode())
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	var pr struct {
		Status string `json:"status"`
		Error  string `json:"error"`
		Data   struct {
			Result []struct {
				Metric map[string]string `json:"metric"`
			} `json:"result"`
		} `json:"data"`
	}
	if err := json.NewDecoder(resp.Body).Decode(&pr); err != nil {
		return nil, err
	}
	if pr.Status != "success" {
		return nil, fmt.Errorf("%s", pr.Error)
	}
	var out []map[string]string
	for _, r := range pr.Data.Result {
		out = append(out, r.Metric)
	}
	return out, nil
}
