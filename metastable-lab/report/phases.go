package main

// The phase report (-mode phases). From results/<run>/run.json it writes:
//
//	phases.csv     one row per phase, over the last 60 s of the phase
//	timeseries.csv 15 s rows from the start of C to the end of E
//
// and prints a summary: the validity check on dropped iterations (first),
// the phase table, and for C, D and E the first 15 s row whose
// goodput ÷ offered is ≥ 0.99.
//
// k6 counters are read as value at the end minus value at the start of a
// window, for the window's phase only (label phase=<id>; dropped iterations
// carry only scenario=phase_<id>), so a series that first appears inside a
// window still counts from 0. k6 pushes every 2 s, so a counter read at t
// holds the count as of 0–2 s before t: every read is taken at t + 1 s, and
// at a phase's start the count is 0 by definition. k6 pushes a counter only
// when it changes, so the read is last_over_time back to the phase's start
// (which also skips the stale markers k6 writes when it exits). Server metrics have no phase label;
// they are read over the same time window.

import (
	"encoding/csv"
	"encoding/json"
	"fmt"
	"log"
	"math"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"text/tabwriter"
	"time"
)

type phase struct {
	ID      string `json:"id"`
	Name    string `json:"name"`
	Rate    int    `json:"rate"`
	Seconds int    `json:"seconds"`
}

const (
	tableSeconds  = 60    // phase table: last 60 s of each phase
	bucketSeconds = 15    // time series resolution
	maxDropped    = 0.005 // a phase with more dropped iterations invalidates the run
	recovered     = 0.99  // goodput ÷ offered threshold for "returned"
)

var phaseColumns = []string{
	"offered_rps", "attempts_rps", "amplification", "goodput_rps", "goodput_ratio",
	"cache_hit_ratio", "db_pool_wait_p99_ms", "avg_inflight", "max_inflight",
	"late_completions_per_s", "client_timeouts_per_s", "dropped_iterations",
}

// window computes every column for one phase over [from, to].
func window(prom, run string, p phase, from, to time.Time) map[string]float64 {
	w := to.Sub(from).Seconds()
	r := fmt.Sprintf("[%ds]", int(w))
	k6 := func(metric string) float64 { return k6Delta(prom, run, p, metric, from, to) }
	q := func(query string) float64 {
		v, err := instantMs(prom, query, to)
		if err != nil {
			log.Printf("%s: %v", query, err)
		}
		return v
	}

	m := map[string]float64{}
	offered, attempts, good := k6("original_requests"), k6("attempts"), k6("goodput")
	m["offered_rps"] = offered / w
	m["attempts_rps"] = attempts / w
	m["amplification"] = attempts / offered
	m["goodput_rps"] = good / w
	m["goodput_ratio"] = good / offered
	m["cache_hit_ratio"] = q(`sum(increase(cache_hits_total` + r + `)) / (sum(increase(cache_hits_total` + r + `)) + sum(increase(cache_misses_total` + r + `)))`)
	m["db_pool_wait_p99_ms"] = q(`histogram_quantile(0.99, sum(rate(db_pool_wait_seconds`+r+`)))`) * 1000
	m["avg_inflight"] = q(`avg_over_time(sum(inflight_requests)[` + strconv.Itoa(int(w)) + `s:1s])`)
	m["max_inflight"] = q(`max_over_time(sum(inflight_requests)[` + strconv.Itoa(int(w)) + `s:1s])`)
	m["late_completions_per_s"] = q(`sum(rate(late_completions_total` + r + `))`)
	m["client_timeouts_per_s"] = k6("client_timeouts") / w
	m["dropped_iterations"] = k6("dropped_iterations")
	return m
}

// phaseStart is filled by phaseReport: a k6 count at a phase's start is 0.
var phaseStart = map[string]time.Time{}

// k6Delta is a k6 counter's increase over [from, to] for one phase.
func k6Delta(prom, run string, p phase, metric string, from, to time.Time) float64 {
	sel := fmt.Sprintf(`{%s,phase=%q}`, run, p.ID)
	if metric == "dropped_iterations" {
		sel = fmt.Sprintf(`{%s,scenario="phase_%s"}`, run, p.ID)
	}
	at := func(t time.Time) float64 {
		if t.Equal(phaseStart[p.ID]) {
			return 0
		}
		// k6 pushes a counter only when it changes: look back to the
		// phase's start, so a counter that stopped moving keeps its value.
		lookback := int(t.Sub(phaseStart[p.ID]).Seconds()) + 5
		q := fmt.Sprintf("sum(last_over_time(k6_%s_total%s[%ds])) or vector(0)", metric, sel, lookback)
		v, err := instantMs(prom, q, t.Add(time.Second))
		if err != nil {
			log.Printf("%s: %v", q, err)
		}
		return v
	}
	return at(to) - at(from)
}

func phaseReport(prom, dir string, meta runMeta) int {
	if len(meta.Phases) == 0 {
		log.Print("run.json has no phases: not a phase run")
		return 2
	}
	run := fmt.Sprintf(`run_id=%q`, meta.RunID)
	// k6's own count of logical requests, to check Prometheus against.
	if b, err := os.ReadFile(filepath.Join(dir, "k6-summary.json")); err == nil {
		var s struct {
			Metrics struct {
				OriginalRequests struct {
					Values struct {
						Count float64 `json:"count"`
					} `json:"values"`
				} `json:"original_requests"`
			} `json:"metrics"`
		}
		if json.Unmarshal(b, &s) == nil {
			meta.OfferedTotal = s.Metrics.OriginalRequests.Values.Count
		}
	}
	zero := time.UnixMilli(meta.StartedAtMs)
	starts := map[string]time.Time{}
	t := zero
	for _, p := range meta.Phases {
		starts[p.ID] = t
		phaseStart[p.ID] = t
		t = t.Add(time.Duration(p.Seconds) * time.Second)
	}
	runEnd := t
	end := func(p phase) time.Time { return starts[p.ID].Add(time.Duration(p.Seconds) * time.Second) }
	// Requests started in a phase may finish (and be counted) up to the
	// scenario's gracefulStop after it: retries × timeout + 1 s.
	grace := time.Duration(meta.Config.ClientRetries*meta.Config.ClientTimeoutMs)*time.Millisecond + 3*time.Second

	var out strings.Builder
	sum := func(format string, a ...any) { fmt.Fprintf(&out, format, a...) }
	status := 0

	// Validity: dropped iterations over each whole phase.
	var invalid []string
	var droppedLines []string
	for _, p := range meta.Phases {
		dropped := k6Delta(prom, run, p, "dropped_iterations", starts[p.ID], end(p).Add(grace))
		offered := k6Delta(prom, run, p, "original_requests", starts[p.ID], end(p).Add(grace))
		share := dropped / (dropped + offered)
		droppedLines = append(droppedLines, fmt.Sprintf("  %s %-10s dropped %6.0f of %7.0f scheduled (%.3f%%)", p.ID, p.Name, dropped, dropped+offered, share*100))
		if !(share <= maxDropped) {
			invalid = append(invalid, fmt.Sprintf("%s %.3f%%", p.ID, share*100))
		}
	}
	var problems []string
	if len(invalid) > 0 {
		problems = append(problems, "more than 0.5% of iterations dropped in phase(s) "+strings.Join(invalid, ", "))
	}

	// Two more checks, for a stalled host (e.g. the machine went to sleep):
	// k6 then runs longer than scheduled and Prometheus misses samples.
	scheduled := runEnd.Sub(zero).Seconds()
	overrun := meta.RunDurationMs/1000 - scheduled
	if overrun > 5 {
		problems = append(problems, fmt.Sprintf("k6 ran %.1f s longer than the %.0f s scheduled (host or VM stalled)", overrun, scheduled))
	}
	if meta.OfferedTotal > 0 {
		var inProm float64
		for _, p := range meta.Phases {
			inProm += k6Delta(prom, run, p, "original_requests", starts[p.ID], end(p).Add(grace))
		}
		if math.Abs(inProm-meta.OfferedTotal) > 0.005*meta.OfferedTotal {
			problems = append(problems, fmt.Sprintf("Prometheus holds %.0f original requests, k6's summary counted %.0f", inProm, meta.OfferedTotal))
		}
		sum("\nchecks: k6 run %.1f s for %.0f s scheduled; original requests %.0f in Prometheus, %.0f in k6's summary\n",
			meta.RunDurationMs/1000, scheduled, inProm, meta.OfferedTotal)
	}
	sum("\nrun %s, client_retries %d, client_timeout_ms %d, scenarios zero %s\n",
		meta.RunID, meta.Config.ClientRetries, meta.Config.ClientTimeoutMs, zero.UTC().Format(time.RFC3339Nano))
	if b, err := os.ReadFile(filepath.Join(dir, "flush_ms")); err == nil {
		if ms, err := strconv.ParseInt(strings.TrimSpace(string(b)), 10, 64); err == nil {
			sum("FLUSHALL %d ms after the start of C\n", ms-starts["C"].UnixMilli())
		}
	}
	sum("\ndropped iterations per whole phase:\n%s\n", strings.Join(droppedLines, "\n"))

	// Phase table.
	f, err := os.Create(filepath.Join(dir, "phases.csv"))
	if err != nil {
		log.Fatal(err)
	}
	cw := csv.NewWriter(f)
	cw.Write(append([]string{"phase", "name", "target_rps", "window_start_utc", "window_end_utc"}, phaseColumns...))
	for _, p := range meta.Phases {
		from := end(p).Add(-time.Duration(min(tableSeconds, p.Seconds)) * time.Second)
		m := window(prom, run, p, from, end(p))
		row := []string{p.ID, p.Name, strconv.Itoa(p.Rate), from.UTC().Format(time.RFC3339), end(p).UTC().Format(time.RFC3339)}
		for _, c := range phaseColumns {
			row = append(row, format(m[c]))
		}
		cw.Write(row)
	}
	cw.Flush()
	f.Close()

	// Time series from the start of C to the end of E, in 15 s rows that
	// never straddle a phase change.
	f, err = os.Create(filepath.Join(dir, "timeseries.csv"))
	if err != nil {
		log.Fatal(err)
	}
	cw = csv.NewWriter(f)
	cw.Write(append([]string{"phase", "seconds_since_c", "seconds_into_phase", "window_start_utc", "window_end_utc"}, phaseColumns...))
	var recovery []string
	for _, p := range meta.Phases {
		if p.ID != "C" && p.ID != "D" && p.ID != "E" {
			continue
		}
		first, below := -1, 0
		for s := 0; s < p.Seconds; s += bucketSeconds {
			from := starts[p.ID].Add(time.Duration(s) * time.Second)
			to := starts[p.ID].Add(time.Duration(min(s+bucketSeconds, p.Seconds)) * time.Second)
			m := window(prom, run, p, from, to)
			into := int(to.Sub(starts[p.ID]).Seconds())
			row := []string{p.ID, strconv.Itoa(int(to.Sub(starts["C"]).Seconds())), strconv.Itoa(into),
				from.UTC().Format(time.RFC3339), to.UTC().Format(time.RFC3339)}
			for _, c := range phaseColumns {
				row = append(row, format(m[c]))
			}
			cw.Write(row)
			switch {
			case first < 0 && m["goodput_ratio"] >= recovered:
				first = into
			case first >= 0 && !(m["goodput_ratio"] >= recovered):
				below++
			}
		}
		if first < 0 {
			recovery = append(recovery, fmt.Sprintf("  %s %-10s no: goodput ÷ offered never ≥ %.2f in a 15 s row", p.ID, p.Name, recovered))
		} else {
			recovery = append(recovery, fmt.Sprintf("  %s %-10s yes: first 15 s row ≥ %.2f ends %d s after the phase started; rows below %.2f after it: %d",
				p.ID, p.Name, recovered, first, recovered, below))
		}
	}
	cw.Flush()
	f.Close()

	// Print the phase table as aligned text too.
	sum("\nphase table (last %d s of each phase), also in phases.csv:\n", tableSeconds)
	b, _ := os.ReadFile(filepath.Join(dir, "phases.csv"))
	tw := tabwriter.NewWriter(&out, 0, 0, 2, ' ', 0)
	for _, line := range strings.Split(strings.TrimSpace(string(b)), "\n") {
		fmt.Fprintln(tw, strings.ReplaceAll(line, ",", "\t"))
	}
	tw.Flush()
	sum("\ngoodput ÷ offered back to ≥ %.2f (15 s rows, timeseries.csv):\n%s\n", recovered, strings.Join(recovery, "\n"))

	srv := counterDelta(prom, serverNotFound, zero, runEnd.Add(grace))
	cli := counterDelta(prom, clientNotFound(run), zero, runEnd.Add(grace))
	if srv > 0 || cli > 0 {
		sum("\nFAIL: not_found during the run: server %.0f, client %.0f\n", srv, cli)
		status = 3
	}
	// The verdict goes first.
	if len(problems) > 0 {
		fmt.Printf("INVALID RUN: %s\n", strings.Join(problems, "; "))
		if status == 0 {
			status = 4
		}
	} else {
		fmt.Print("VALID: no phase dropped more than 0.5% of its iterations; k6 ran on schedule; Prometheus has every original request\n")
	}
	fmt.Print(out.String())
	return status
}
