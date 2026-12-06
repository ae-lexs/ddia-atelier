// Command report turns a finished sweep into a CSV, one row per step.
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
	"time"
)

type runMeta struct {
	RunID       string `json:"run_id"`
	StartedAtMs int64  `json:"started_at_ms"`
	StepSeconds int    `json:"step_seconds"`
	Rates       []int  `json:"rates"`
}

func main() {
	runID := flag.String("run", "", "run id (folder name under results/)")
	results := flag.String("results", "/results", "results directory")
	prom := flag.String("prometheus", "http://prometheus:9090", "Prometheus base URL")
	settle := flag.Int("settle", 15, "seconds skipped at the start of each step")
	flag.Parse()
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
		{"client_p99_ms", `histogram_quantile(0.99, sum(rate(k6_http_req_duration_seconds{` + run + `}` + r + `)))`, 1000},
		{"client_timeouts_per_s", `sum(rate(k6_client_timeouts_total{` + run + `}` + r + `)) or vector(0)`, 1},
		{"server_rps", `sum(rate(requests_total` + r + `))`, 1},
		{"cache_hit_ratio", `sum(rate(cache_hits_total` + r + `)) / (sum(rate(cache_hits_total` + r + `)) + sum(rate(cache_misses_total` + r + `)))`, 1},
		{"db_pool_wait_p99_ms", `histogram_quantile(0.99, sum(rate(db_pool_wait_seconds` + r + `)))`, 1000},
		{"max_inflight", `max_over_time(sum(inflight_requests)[` + strconv.Itoa(window) + `s:1s])`, 1},
		{"dropped_iterations", `sum(increase(k6_dropped_iterations_total{` + run + `}` + r + `)) or vector(0)`, 1},
	}

	out := csv.NewWriter(os.Stdout)
	header := []string{"step", "target_rps", "window_start_utc", "window_end_utc"}
	for _, c := range columns {
		header = append(header, c.name)
	}
	out.Write(header)

	for i, rate := range meta.Rates {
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
		out.Write(row)
	}
	out.Flush()
}

// instant runs one PromQL instant query and returns its single value (NaN if empty).
func instant(base, query string, at time.Time) (float64, error) {
	q := url.Values{"query": {query}, "time": {strconv.FormatInt(at.Unix(), 10)}}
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
