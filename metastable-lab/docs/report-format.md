# Report format: the sweep CSV and the phase report

What `make sweep-report`, `make phases-report` and `make compare` write, and how each number is read from Prometheus. Moved whole from the lab README on 2026-12-26; paths are relative to the lab folder. The measurement rules these implement are [protocol v1](../../docs/measurement-protocol.md), profile B.

## The sweep CSV

`make sweep-report` reads the step windows from `results/<run>/run.json` (written by k6) and queries Prometheus once per step. Each row covers the last 45 s of its 60 s step; the first 15 s are skipped so the transition between steps does not leak into the next row. Server quantiles come from `request_duration_seconds`; client quantiles from `k6_http_req_duration_seconds`, which a client timeout caps. `outside_handler_p50_ms` / `_p99_ms` are client quantile minus server quantile (a difference of quantiles, not a quantile of differences). `client_mean_ms` / `server_mean_ms` are rate(sum) / rate(count) of the same histograms, for capacity arithmetic only. `service_cpu_cores` comes from cAdvisor. `server_not_found` / `client_not_found` cover the whole step; the report exits non-zero if the service or k6 saw any 404 during the run, which fails `make sweep`. A sweep stopped early by `STOP_BELOW` reports only its completed steps (k6 records the actual run duration in `run.json`).

## The phase script and its report

`PROFILE=phases` is one continuous k6 run: a constant-arrival-rate scenario per phase (`phase_A` … `phase_E`), back to back, open loop throughout. Every sample a phase's scenario emits carries the labels `phase` (A–E), `phase_name` and `target_rps`; `k6_dropped_iterations_total` carries only `scenario=phase_<id>`, and the global k6 series (`vus`, `vus_max`) carry no phase. `maxVUs` = rate × `CLIENT_RETRIES` × timeout (s) × 4 + 100. A phase's `gracefulStop` is retries × timeout + 1 s, so requests started in one phase finish their retries (tagged with that phase) instead of being cut off. `scripts/phases.sh` times everything from the scenarios' zero, which k6 logs in `setup()`: a Grafana annotation (tag `phase`) at every phase change and at the end, and `FLUSHALL` at the start of C, timed on Valkey's own clock (annotation tag `fault`; the delay after the start of C is printed and saved in `results/<run>/flush_ms`). Nothing else changes during the run. After E, `scripts/phases.sh` waits for the drain (no request in flight, up to `DRAIN_MAX_SECONDS_AFTER_RUN`, 3600 s) and then records the host's sleeps over the run and the drain in `results/<run>/host_sleeps` (`scripts/host-sleeps.sh`, from the macOS power log `pmset -g log`; "unchecked" elsewhere). On macOS, `make phases` holds a no-sleep assertion with the built-in `caffeinate -is` through the warm-up, the run and the drain (idle sleep froze the Docker VM for 43 s in the first `trigger-control` attempt, and for 156 s during the drain after `trigger-retries`); closing the lid still sleeps the machine.

`make phases-report` writes, next to `run.json`:

- `phases.csv`: one row per phase, over its last 60 s: offered, attempts and goodput per second, amplification (attempts ÷ offered), goodput ÷ offered, cache hit ratio, DB pool wait p99, in-flight average and maximum, late completions per second, client timeouts per second, dropped iterations.
- `timeseries.csv`: the same columns in 15 s rows from the start of C to the end of E. Rows never straddle a phase change.
- `drain.csv`: the drain after E, one row per 60 s from the end of E and one at the first second with nothing in flight: in-flight requests, late completions since the end of E (all, and `attempt=retry`), and the seconds of host sleep inside the row.
- `summary.txt` (also printed): first, `VALID` or `INVALID RUN`. A run is invalid if any phase dropped more than 0.5% of its scheduled iterations, if k6 ran more than 5 s longer than scheduled (the host or VM stalled), if Prometheus holds a different count of original requests than k6's own summary (more than 0.5% apart), or if the host slept during the run. Next, `DRAIN OVERLAPPED HOST SLEEP` if the host slept during the drain (the drain time then includes frozen time). Then dropped iterations per whole phase, the phase table, and for C, D and E the first 15 s row whose goodput ÷ offered is ≥ 0.99, in seconds after the phase started (the row's end), with the number of later rows below 0.99; last, the drain: in flight at the end of E, seconds to the first 0, late completions during the drain and the `attempt=retry` share.

`summary.txt` also prints the client flags (from `run.json`) and the server flags (`lab_config_info` at the start of C), and the cache hit ratio of each 15 s row of C. Since Session 4, `phases.csv` and `timeseries.csv` have three more columns: `expired_per_s` and `shed_per_s` (server outcomes), `retries_denied_per_s` (k6).

`make compare` recomputes, for each run, from Prometheus: goodput ÷ offered over the last 60 s of C, D and E (as in the phase table); the end of the first 15 s row of C with goodput ÷ offered ≥ 0.99, in seconds after C started; the peak of in-flight requests (1 s resolution) from the scenarios' zero to the end of the drain; late completions over the same span plus 2 s; the drain time (end of E to the first second with nothing in flight) and the host sleep inside it; and the first word of the run's `summary.txt` (`VALID` or `INVALID RUN`).

k6 counters are read per phase (label `phase`) as the value at a window's end minus the value at its start. k6 pushes every 2 s, so a read at t is taken at t + 1 s (the count at a phase's start is 0 by definition). k6 pushes a counter only when it changes, so the read is `last_over_time` back to the phase's start, which also skips the stale markers k6 writes on exit. Because 15 s is not a multiple of the 2 s push interval, a 15 s row holds 7 or 8 pushes' worth of counts: per-second k6 rates in `timeseries.csv` alternate around the true rate (e.g. 373 and 427 at 400 req/s); ratios (amplification, goodput ÷ offered) are not affected, and the 60 s rows of `phases.csv` hold whole pushes. Server metrics have no phase label and are read over the same time windows.

## References

- k6, Prometheus remote write output: <https://grafana.com/docs/k6/latest/results-output/real-time/prometheus-remote-write/>
- k6 end-of-test summary (`handleSummary`, `state.testRunDurationMs`): <https://grafana.com/docs/k6/latest/results-output/end-of-test/custom-summary/>
- Prometheus native histogram functions (`histogram_sum`, `histogram_count`): <https://prometheus.io/docs/prometheus/latest/querying/functions/>

## Changelog

- **2026-12-26**: Moved from the README (sections The sweep CSV, The phase script and its report), text unchanged.
