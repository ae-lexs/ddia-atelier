package main

// The comparison table (-mode compare -runs a,b,...): one row per phase run,
// recomputed from Prometheus with the phase report's own windows.
//
//	goodput_ratio_C/D/E  goodput ÷ offered over the last 60 s of the phase (the phase table)
//	recovery_C_s         end of the first 15 s row of C with goodput ÷ offered ≥ 0.99,
//	                     in seconds after C started; empty if none
//	peak_inflight        max of sum(inflight_requests) (1 s) from the scenarios' zero to the drain's end
//	late_completions     late_completions_total from the scenarios' zero to the drain's end + 2 s
//	drain_s              end of E to the first second with nothing in flight
//	drain_host_sleep_s   host sleep inside the drain (counted in drain_s); empty if unchecked
//	validity             first line of results/<run>/summary.txt

import (
	"encoding/csv"
	"encoding/json"
	"fmt"
	"log"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"text/tabwriter"
	"time"
)

func compareReport(prom, results string, runs []string) int {
	header := []string{"run", "goodput_ratio_C", "goodput_ratio_D", "goodput_ratio_E", "recovery_C_s",
		"peak_inflight", "late_completions", "drain_s", "drain_host_sleep_s", "validity"}
	var rows [][]string
	for _, id := range runs {
		dir := filepath.Join(results, id)
		raw, err := os.ReadFile(filepath.Join(dir, "run.json"))
		if err != nil {
			log.Fatal(err)
		}
		var meta runMeta
		if err := json.Unmarshal(raw, &meta); err != nil {
			log.Fatal(err)
		}
		run := fmt.Sprintf(`run_id=%q`, meta.RunID)
		zero := time.UnixMilli(meta.StartedAtMs)
		starts := map[string]time.Time{}
		byID := map[string]phase{}
		t := zero
		for _, p := range meta.Phases {
			starts[p.ID], phaseStart[p.ID], byID[p.ID] = t, t, p
			t = t.Add(time.Duration(p.Seconds) * time.Second)
		}
		eEnd := t
		end := func(p phase) time.Time { return starts[p.ID].Add(time.Duration(p.Seconds) * time.Second) }
		ratio := func(p phase, from, to time.Time) float64 {
			return k6Delta(prom, run, p, "goodput", from, to) / k6Delta(prom, run, p, "original_requests", from, to)
		}

		row := []string{id}
		for _, pid := range []string{"C", "D", "E"} {
			p := byID[pid]
			row = append(row, format(ratio(p, end(p).Add(-tableSeconds*time.Second), end(p))))
		}
		c, rec := byID["C"], ""
		for s := 0; s < c.Seconds; s += bucketSeconds {
			to := min(s+bucketSeconds, c.Seconds)
			if ratio(c, starts["C"].Add(time.Duration(s)*time.Second), starts["C"].Add(time.Duration(to)*time.Second)) >= recovered {
				rec = strconv.Itoa(to)
				break
			}
		}
		row = append(row, rec)

		drained := time.Time{}
		pts, err := rangeQuery(prom, "sum(inflight_requests)", eEnd, eEnd.Add(time.Hour), time.Second)
		if err != nil {
			log.Print(err)
		}
		for _, p := range pts {
			if p.v == 0 {
				drained = p.t
				break
			}
		}
		last := drained
		if last.IsZero() && len(pts) > 0 {
			last = pts[len(pts)-1].t
		}
		peak, _ := instantMs(prom, fmt.Sprintf("max_over_time(sum(inflight_requests)[%ds:1s])", int(last.Sub(zero).Seconds())+1), last)
		q := "sum(late_completions_total) or vector(0)"
		a, _ := instantMs(prom, q, zero)
		z, _ := instantMs(prom, q, last.Add(2*time.Second))
		row = append(row, format(peak), format(z-a))
		if drained.IsZero() {
			row = append(row, "", "")
		} else {
			slept := ""
			if sleeps, ok := readSleeps(dir); ok {
				slept = strconv.Itoa(int(overlap(sleeps, eEnd, drained).Seconds()))
			}
			row = append(row, strconv.Itoa(int(drained.Sub(eEnd).Seconds())), slept)
		}
		validity := "no summary.txt"
		if b, err := os.ReadFile(filepath.Join(dir, "summary.txt")); err == nil {
			validity, _, _ = strings.Cut(string(b), "\n")
			validity, _, _ = strings.Cut(validity, ":")
		}
		rows = append(rows, append(row, validity))
	}

	cw := csv.NewWriter(os.Stdout)
	cw.Write(header)
	cw.WriteAll(rows)
	tw := tabwriter.NewWriter(os.Stderr, 0, 0, 2, ' ', 0)
	fmt.Fprintln(tw, strings.Join(header, "\t"))
	for _, r := range rows {
		fmt.Fprintln(tw, strings.Join(r, "\t"))
	}
	tw.Flush()
	return 0
}

// serverFlags reads the named labels of lab_config_info at t.
func serverFlags(prom string, t time.Time, names ...string) string {
	q := fmt.Sprintf("max by (%s) (last_over_time(lab_config_info[15s]))", strings.Join(names, ","))
	labels, err := labelsAt(prom, q, t)
	if err != nil || len(labels) == 0 {
		return fmt.Sprintf("unknown (%v)", err)
	}
	var parts []string
	for _, ls := range labels {
		var kv []string
		for _, n := range names {
			kv = append(kv, n+" "+ls[n])
		}
		parts = append(parts, strings.Join(kv, ", "))
	}
	return strings.Join(parts, " | ")
}
