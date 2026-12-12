# metastable-lab

**Goal:** reproduce a metastable failure in a small service, measure it, then remove it one mitigation at a time. Companion to *Designing Data-Intensive Applications* (2nd ed.), Chapter 2 (non-functional requirements).

**Primary source:** Lexiang Huang et al., "Metastable Failures in the Wild", *OSDI '22*.

## Concepts

## Methodology

## Stack

| Component | Role | Why this one |
|---|---|---|
| Service (Go 1.26, `net/http`) | `GET /item/{id}`, read-through cache in front of Postgres | Small, explicit concurrency: every queue in the request path is visible in the code. |
| Postgres 17 | Source of truth, 100,000 items | The slow, connection-limited resource behind the cache; its pool wait is the hidden queue. |
| Valkey 9.2.1 | Read-through cache (TTL `CACHE_TTL_SECONDS`, default 3600 s: longer than any run), bounded by `CACHE_MAXMEMORY` with `allkeys-lru` eviction | Open-source (BSD), RESP-compatible fork of Redis; the Go client (go-redis) works unchanged. The hit ratio decides how much load reaches Postgres, which is how a cold cache can trigger the failure. |
| Toxiproxy 2.12 | TCP proxy between the service and Postgres | Adds the profile's base DB latency (toxic `base_latency`, part of the system) and trigger latency on demand (toxic `fault_latency`), without touching the service or Postgres. |
| OpenTelemetry SDK + Collector 0.140 | Server-side metrics, exported every 1 s over OTLP | Vendor-neutral instrumentation; exponential histograms need no hand-picked bucket boundaries. |
| Prometheus 3.5 | Stores server metrics (OTLP receiver) and k6 metrics (remote write) | Native histograms give p50/p99 directly from `histogram_quantile`, never from averages. |
| cAdvisor 0.61.1 | Per-container CPU usage and CFS throttling, scraped by Prometheus | Shows whether the service is CPU-bound or throttled by its Compose CPU limit, which the service cannot see from inside. |
| Grafana 12.3 | One dashboard, provisioned from `grafana/dashboards/` | Dashboard as code: every run is read through the same panels. |
| k6 1.4 | Load generator, `constant-arrival-rate` executor only | Open-loop arrivals: new requests start on schedule even when the service slows down, so there is no coordinated omission. |

### Configuration flags

Every phase and every mitigation is selected by environment variables on the same binary and the same k6 script, so two runs differ in exactly the flags they were started with. The service logs its configuration at startup (`make config`) and exports it as the labels of `lab_config_info`. k6 logs its configuration in `setup()` and attaches it as labels to every k6 series. The dashboard's top row shows both.

| Flag | Where | Default | Status |
|---|---|---|---|
| `LAB_PROFILE` | make | `knee` | active: selects `profiles/<name>.mk` |
| `DB_POOL_SIZE` | service | `10` (profile `knee`: 5) | active |
| `CACHE_TTL_SECONDS` | service | `3600` | active |
| `CACHE_MAXMEMORY` | Valkey | `0` = unbounded (profile `knee`: 3500000 bytes) | active: Valkey `maxmemory`, policy `allkeys-lru`; both reported from `CONFIG GET` |
| `BASE_DB_LATENCY_MS` | Toxiproxy | `0` (profile `knee`: 40) | active: applied by `make up` as toxic `base_latency`, downstream only |
| `DEADLINE_PROPAGATION` | service | `false` | reserved: parsed and reported only |
| `LOAD_SHEDDING`, `MAX_INFLIGHT` | service | `false`, `0` | reserved: parsed and reported only |
| `CLIENT_RETRIES` | k6 | `3` (total attempts; `make sweep` forces `1`; `make phases` requires it) | active |
| `CLIENT_TIMEOUT_MS` | k6 | `250` | active |
| `DEADLINE_SCOPE` | k6 | `logical` | active: `logical` = one deadline per logical request; `attempt` = one per attempt (Session 1 behaviour) |
| `RETRY_BUDGET`, `BACKOFF_JITTER` | k6 | `off`, `false` | reserved: parsed and reported only |
| `ZIPF_S` | k6 | `1.1` | active (key popularity skew) |
| `SWEEP_RATES`, `STEP_SECONDS` | k6 | `50,100,…,2000`, `60` (profile `knee`: `100,…,800`) | active (sweep shape) |
| `PHASE_RATES`, `PHASE_SECONDS` | k6 | `280,400,400,280,150`, `120,180,300,180,180` | active: rate (req/s) and duration (s) of phases A–E of `PROFILE=phases` |
| `STOP_BELOW` | sweep | `0` = run every step (profile `knee`: `0.80`) | active: after the first step whose goodput < `STOP_BELOW` × offered, run one more step, then stop |
| `WARM` | make | `1` | active: `WARM=0 make sweep` skips the warm-up |
| `WARM_RATE`, `WARM_SECONDS` | warm-up | `2000` (profile `knee`: 300), `30` | active (warm-up shape) |
| `WARM_TOLERANCE`, `WARM_STABLE_ROUNDS`, `WARM_MAX_ROUNDS` | warm-up | `0.01`, `3`, `20` | active: stable when the last 3 rounds all lie within ±0.01 of their mean |

Set a flag from the shell, for example `CLIENT_TIMEOUT_MS=500 make sweep`. Service flags take effect on `make up`.

### Profiles

A profile, `profiles/<name>.mk`, fixes the system's shape: pool size, base DB latency, cache size, warm-up rate, sweep rates and stop rule. `LAB_PROFILE` selects it (default `knee`); any value in it can still be overridden from the shell (`DB_POOL_SIZE=8 make up`). The profile name is a label of `lab_config_info`.

| Profile | `DB_POOL_SIZE` | `BASE_DB_LATENCY_MS` | `CACHE_MAXMEMORY` | `WARM_RATE` | `SWEEP_RATES` | `STOP_BELOW` |
|---|---|---|---|---|---|---|
| `knee` (Session 2) | 5 | 40 | 3500000 (≈ 0.80 hit ratio) | 300 | 100 … 800 | 0.80 |
| `baseline-v1` (Session 1b) | 10 | 0 | 0 (unbounded) | 2000 | 50 … 2000 | 0 (never stop) |

### Metrics

Every counter series exists from the start at 0, for every label value it can take: the service creates them at startup, k6 in `setup()`. On the dashboard, "no data" means a broken pipeline, never "nothing happened". The exception is k6's built-in `dropped_iterations`, which k6 creates on the first drop.

| Metric | Source | Meaning |
|---|---|---|
| `requests_total{attempt, outcome}` | service | `attempt` is `1` (original) or `retry`, from `X-Attempt` |
| `request_duration_seconds{outcome}` | service | native histogram; from handler entry to response written |
| `inflight_requests` | service | requests inside the handler |
| `db_pool_wait_seconds` | service | native histogram; time waiting for a pool connection |
| `cache_hits_total`, `cache_misses_total` | service | |
| `late_completions_total{attempt}` | service | finished after `X-Attempt-Deadline`: the client had already abandoned that attempt |
| `lab_config_info{…}` | service | always 1; labels are the active configuration, including `cache_engine` and `cache_version` (read from the cache server's `INFO` at startup) |
| `k6_original_requests_total` | k6 | offered load: logical requests started |
| `k6_attempts_total{attempt}` | k6 | every HTTP attempt, originals and retries |
| `k6_goodput_total` | k6 | logical requests answered 2xx before `X-Deadline` (404s never count) |
| `k6_not_found_total{attempt}` | k6 | attempts answered 404, counted apart from goodput and errors |
| `k6_client_timeouts_total`, `k6_server_errors_total` | k6 | attempts abandoned by the client / answered 5xx |
| `k6_http_req_duration_seconds` | k6 | native histogram; client-side latency, capped by the timeout |
| `container_cpu_usage_seconds_total`, `container_cpu_cfs_periods_total`, `container_cpu_cfs_throttled_periods_total`, `container_spec_cpu_quota`, `container_spec_cpu_period` | cAdvisor | container CPU used, CFS periods, throttled periods, CPU limit (Prometheus keeps only these) |

Both deadline headers are absolute Unix time in milliseconds; k6 and the service share the Docker VM's clock.

- `X-Deadline`: with `DEADLINE_SCOPE=logical`, first attempt start + `CLIENT_TIMEOUT_MS`, the same on every attempt; with `attempt`, this attempt's start + `CLIENT_TIMEOUT_MS`. Goodput is judged against it.
- `X-Attempt-Deadline`: always this attempt's start + `CLIENT_TIMEOUT_MS`, the moment the client abandons the attempt. `late_completions_total` is judged against it.

## Setup

Everything runs in Docker Compose; install nothing on the host.

```bash
make up            # build and start the stack (profile knee), wait until healthy, apply base DB latency
make seed          # 100,000 items in Postgres, empty cache
make sweep         # warm the cache, then capacity sweep, retries off; prints the table, writes results/<run>/sweep.csv
make phases RUN_ID=trigger-control CLIENT_RETRIES=1   # drain, warm, phases A–E, report
make down          # stop and delete volumes
```

| Command | What it does |
|---|---|
| `make up` / `make down` | Start the stack and apply the base DB latency / stop it and delete its volumes |
| `make base-latency` | Re-apply the profile's `base_latency` toxic (e.g. after a Toxiproxy restart) |
| `make seed` | Load the items and flush Valkey |
| `make warm` | Request keys (same generator as the sweep) in 30 s rounds until the last 3 rounds lie within ±0.01 of their mean, then wait until nothing is in flight; prints the ratio per round |
| `make sweep` | `make warm` (unless `WARM=0`), then step offered load over `SWEEP_RATES`, 60 s per step, `CLIENT_RETRIES=1`, stopping early per `STOP_BELOW`; then `make sweep-report` |
| `make sweep-report RUN_ID=<run>` | Rebuild `results/<run>/sweep.csv` from Prometheus |
| `make phases RUN_ID=<run> CLIENT_RETRIES=<n>` | `make drain`, `make warm`, then the phase script (k6 `PROFILE=phases`, see below), then `make phases-report` |
| `make phases-report RUN_ID=<run>` | Rebuild `results/<run>/phases.csv`, `timeseries.csv` and `summary.txt` from Prometheus |
| `make drain` | Wait until the service has no request in flight (up to `DRAIN_MAX_SECONDS`, 600) |
| `make inject-latency LATENCY_MS=100 JITTER_MS=0` | Add trigger latency on the Postgres proxy (toxic `fault_latency`, annotated in Grafana) |
| `make clear-faults` | Remove every trigger toxic; keeps `base_latency` |
| `make flush-cache` | Empty Valkey. A deliberate trigger only: sweeps start from `make warm`, never from a flush |
| `make annotate TEXT="…"` | Mark a phase change on the dashboard |
| `make config` | Print the service's active configuration |
| `./scripts/calibrate-cache.sh <bytes>…` | For each `maxmemory`: set it live, flush, warm, print the settled hit ratio |

| UI | URL |
|---|---|
| Grafana (dashboard `metastable-lab`, home page) | <http://127.0.0.1:3000> |
| Prometheus | <http://127.0.0.1:9090> |
| Service | <http://127.0.0.1:8080/item/1> |

### The sweep CSV

`make sweep-report` reads the step windows from `results/<run>/run.json` (written by k6) and queries Prometheus once per step. Each row covers the last 45 s of its 60 s step; the first 15 s are skipped so the transition between steps does not leak into the next row. Server quantiles come from `request_duration_seconds`; client quantiles from `k6_http_req_duration_seconds`, which a client timeout caps. `outside_handler_p50_ms` / `_p99_ms` are client quantile minus server quantile (a difference of quantiles, not a quantile of differences). `client_mean_ms` / `server_mean_ms` are rate(sum) / rate(count) of the same histograms, for capacity arithmetic only. `service_cpu_cores` comes from cAdvisor. `server_not_found` / `client_not_found` cover the whole step; the report exits non-zero if the service or k6 saw any 404 during the run, which fails `make sweep`. A sweep stopped early by `STOP_BELOW` reports only its completed steps (k6 records the actual run duration in `run.json`).

### The phase script and its report

`PROFILE=phases` is one continuous k6 run: a constant-arrival-rate scenario per phase (`phase_A` … `phase_E`), back to back, open loop throughout. Every sample a phase's scenario emits carries the labels `phase` (A–E), `phase_name` and `target_rps`; `k6_dropped_iterations_total` carries only `scenario=phase_<id>`, and the global k6 series (`vus`, `vus_max`) carry no phase. `maxVUs` = rate × `CLIENT_RETRIES` × timeout (s) × 4 + 100. A phase's `gracefulStop` is retries × timeout + 1 s, so requests started in one phase finish their retries (tagged with that phase) instead of being cut off. `scripts/phases.sh` times everything from the scenarios' zero, which k6 logs in `setup()`: a Grafana annotation (tag `phase`) at every phase change and at the end, and `FLUSHALL` at the start of C, timed on Valkey's own clock (annotation tag `fault`; the delay after the start of C is printed and saved in `results/<run>/flush_ms`). Nothing else changes during the run. After E, `scripts/phases.sh` waits for the drain (no request in flight, up to `DRAIN_MAX_SECONDS_AFTER_RUN`, 3600 s) and then records the host's sleeps over the run and the drain in `results/<run>/host_sleeps` (`scripts/host-sleeps.sh`, from the macOS power log `pmset -g log`; "unchecked" elsewhere). On macOS, `make phases` holds a no-sleep assertion with the built-in `caffeinate -is` through the warm-up, the run and the drain (idle sleep froze the Docker VM for 43 s in the first `trigger-control` attempt, and for 156 s during the drain after `trigger-retries`); closing the lid still sleeps the machine.

`make phases-report` writes, next to `run.json`:

- `phases.csv`: one row per phase, over its last 60 s: offered, attempts and goodput per second, amplification (attempts ÷ offered), goodput ÷ offered, cache hit ratio, DB pool wait p99, in-flight average and maximum, late completions per second, client timeouts per second, dropped iterations.
- `timeseries.csv`: the same columns in 15 s rows from the start of C to the end of E. Rows never straddle a phase change.
- `drain.csv`: the drain after E, one row per 60 s from the end of E and one at the first second with nothing in flight: in-flight requests, late completions since the end of E (all, and `attempt=retry`), and the seconds of host sleep inside the row.
- `summary.txt` (also printed): first, `VALID` or `INVALID RUN`. A run is invalid if any phase dropped more than 0.5% of its scheduled iterations, if k6 ran more than 5 s longer than scheduled (the host or VM stalled), if Prometheus holds a different count of original requests than k6's own summary (more than 0.5% apart), or if the host slept during the run. Next, `DRAIN OVERLAPPED HOST SLEEP` if the host slept during the drain (the drain time then includes frozen time). Then dropped iterations per whole phase, the phase table, and for C, D and E the first 15 s row whose goodput ÷ offered is ≥ 0.99, in seconds after the phase started (the row's end), with the number of later rows below 0.99; last, the drain: in flight at the end of E, seconds to the first 0, late completions during the drain and the `attempt=retry` share.

k6 counters are read per phase (label `phase`) as the value at a window's end minus the value at its start. k6 pushes every 2 s, so a read at t is taken at t + 1 s (the count at a phase's start is 0 by definition). k6 pushes a counter only when it changes, so the read is `last_over_time` back to the phase's start, which also skips the stale markers k6 writes on exit. Because 15 s is not a multiple of the 2 s push interval, a 15 s row holds 7 or 8 pushes' worth of counts: per-second k6 rates in `timeseries.csv` alternate around the true rate (e.g. 373 and 427 at 400 req/s); ratios (amplification, goodput ÷ offered) are not affected, and the 60 s rows of `phases.csv` hold whole pushes. Server metrics have no phase label and are read over the same time windows.

### CPU budget

All containers share the Docker Desktop VM (10 CPUs, ≈7.75 GiB on the machine used for Session 1). `compose.yaml` limits the service to 2 CPUs, Postgres to 2, k6 to 3, Valkey and Toxiproxy to 1 each, so the load generator cannot starve the service and capacity numbers repeat. A changed limit is a changed system: record it next to any result.

### Layout

```
.
├── compose.yaml          # the whole stack; k6, report and curl are one-off "tools"
├── Makefile
├── service/              # Go service: main.go (handler), config.go (flags), metrics.go (OTel)
├── k6/load.js            # the only load script; PROFILE selects the load shape
├── report/               # Go: sweep or phase run → CSVs, via the Prometheus HTTP API (main.go, phases.go)
├── profiles/             # knee.mk, baseline-v1.mk: the system's shape per profile
├── scripts/              # warm.sh, sweep.sh (early stop), phases.sh (annotations, flush, drain), drain.sh, host-sleeps.sh, calibrate-cache.sh
├── seed/seed.sql
├── toxiproxy/toxiproxy.json
├── otel-collector/config.yaml
├── prometheus/prometheus.yml
├── grafana/              # datasource, dashboard provider, dashboard JSON
├── results/              # one folder per run (git-ignored)
└── results-archive/      # committed copies of past runs
```

## Experiment Phases

## Results

## ADRs

## Appendix — Five Questions

## References

- Lexiang Huang, Matt Magnusson, Abishek Bangalore Muralikrishna, Salman Estyak, Rebecca Isaacs, Abutalib Aghayev, Timothy Zhu, Aleksey Charapko. "Metastable Failures in the Wild." *OSDI '22*. <https://www.usenix.org/conference/osdi22/presentation/huang-lexiang>
- Betsy Beyer et al. (eds.). *Site Reliability Engineering*. O'Reilly, 2016. Ch. 6 "Monitoring Distributed Systems" (the four golden signals), Ch. 21 "Handling Overload", Ch. 22 "Addressing Cascading Failures". <https://sre.google/sre-book/table-of-contents/>
- Brendan Gregg. "The USE Method." <https://www.brendangregg.com/usemethod.html>
- Brendan Gregg. "Thinking Methodically about Performance." *ACM Queue* 10(12), December 2012. <https://queue.acm.org/detail.cfm?id=2413037> (DOI [10.1145/2405116.2413037](https://doi.org/10.1145/2405116.2413037))
- Tom Wilkie. "The RED Method: How to Instrument Your Services." Grafana Labs blog, 2018. <https://grafana.com/blog/the-red-method-how-to-instrument-your-services/>
- Martin Kleppmann, Chris Riccomini. *Designing Data-Intensive Applications*, 2nd ed. O'Reilly.
- k6, constant-arrival-rate executor: <https://grafana.com/docs/k6/latest/using-k6/scenarios/executors/constant-arrival-rate/>
- k6, Prometheus remote write output: <https://grafana.com/docs/k6/latest/results-output/real-time/prometheus-remote-write/>
- Prometheus, OTLP receiver: <https://prometheus.io/docs/guides/opentelemetry/>
- Prometheus, native histograms: <https://prometheus.io/docs/specs/native_histograms/>
- OpenTelemetry Go, metric SDK (exponential histogram aggregation): <https://pkg.go.dev/go.opentelemetry.io/otel/sdk/metric>
- Toxiproxy: <https://github.com/Shopify/toxiproxy>
- Valkey: <https://valkey.io/>; official image: <https://hub.docker.com/r/valkey/valkey>
- Valkey key eviction (`maxmemory`, `allkeys-lru`, approximated LRU): <https://valkey.io/topics/lru-cache/>
- Prometheus native histogram functions (`histogram_sum`, `histogram_count`): <https://prometheus.io/docs/prometheus/latest/querying/functions/>
- k6 end-of-test summary (`handleSummary`, `state.testRunDurationMs`): <https://grafana.com/docs/k6/latest/results-output/end-of-test/custom-summary/>
- cAdvisor: <https://github.com/google/cadvisor>; its Prometheus metrics: <https://github.com/google/cadvisor/blob/master/docs/storage/prometheus.md>
- Linux CFS bandwidth control (quota, throttling): <https://docs.kernel.org/scheduler/sched-bwc.html>
- Grafana provisioning: <https://grafana.com/docs/grafana/latest/administration/provisioning/>

## Changelog

- **2026-12-12**: Drain and dashboard fixes. `make phases` now waits for the drain after E inside its `caffeinate`, records host sleeps (`scripts/host-sleeps.sh`), and the report writes `drain.csv`, invalidates a run the host slept through and flags a drain that overlapped host sleep. `results-archive/trigger-retries/` gains `drain.csv`, `host_sleeps` and `drain-note.md` (two sleeps, 156 s, inside its 694 s drain). Dashboard: "Time outside the handler" is now gated on fewer than 1% of k6 attempts timing out (the exact form of client p99 below the timeout) instead of the interpolated client p99, and the `client_timeout_ms` variable is gone; the Session 2 gate was in place and loaded (dashboard version 2); evaluated through Grafana over `trigger-retries` C–E it shows only the first 4 s of C (down to −1.3 s), while the ungated query reaches −429 s (−7.2 min) in E. Pool wait quantiles are shown only for windows with new observations.
- **2026-12-12**: Session 3. Phase script: k6 `PROFILE=phases` (A baseline 280 req/s 2 min, B vulnerable 400 req/s 3 min, C trigger 400 req/s 5 min with `FLUSHALL` at its start, D cut 280 req/s 3 min, E deep cut 150 req/s 3 min; flags `PHASE_RATES`, `PHASE_SECONDS`), `scripts/phases.sh`, `make phases`, `make phases-report`, `make drain`; report `-mode phases` (`phases.csv`, `timeseries.csv`, `summary.txt` with the dropped-iterations validity check). k6 container: `net.ipv4.ip_local_port_range` 1024–65535 and `net.ipv4.tcp_tw_reuse` 1, because at a few hundred client timeouts per second the default port range ran out (`dial: cannot assign requested address`) in a smoke run. Report container's `results/` mount is now writable. The first `trigger-control` attempt was invalidated by macOS idle sleep (43 s during phase E); the report gained the run-duration and sample-count checks and `make phases` the `caffeinate` wrapper, and the run was repeated. References: Gregg (USE method; "Thinking Methodically about Performance"), Wilkie (RED method). Runs `trigger-control` and `trigger-retries`.
- **2026-12-11**: Dashboard fix. "Time outside the handler" subtracted a client quantile capped by the client timeout from an uncapped server quantile, so it went negative past the knee (−1.55 s at 550 req/s in `knee-v1`). Both lines now show only while client p99 is below the new dashboard variable `client_timeout_ms` (read from the k6 runs' `client_timeout_ms` label); the panel description explains the gaps. The sweep CSV's `outside_handler_*` columns are not gated: read them only for steps where `client_p99_ms` is below the timeout. `knee-v1` archived in `results-archive/`.
- **2026-12-11**: Session 2. Profiles (`profiles/knee.mk`, `profiles/baseline-v1.mk`). Profile `knee`: pool 5, base DB latency 40 ms (Toxiproxy toxic `base_latency`, applied by `make up`, kept by `make clear-faults`), Valkey bounded at 3,500,000 bytes with `allkeys-lru`, calibrated with `scripts/calibrate-cache.sh` (2.5 MB → 0.743, 3.5 MB → 0.795 and 0.802, 4.5 MB → 0.826). Every counter series starts at 0. Warm-up stop rule: last 3 rounds within ±0.01 of their mean, then no requests in flight. Sweep stops one step after goodput falls below `STOP_BELOW` × offered. `lab_config_info` gains `cache_maxmemory`, `cache_policy`, `lab_profile`, `base_db_latency_ms`. Dashboard: mean latency panel (for capacity, not experience). Sweep CSV gains client p90, means, average in-flight and service CPU.
- **2026-12-06**: Session 1b. Valkey 9.2.1 replaces Redis; `lab_config_info` gains `cache_engine` and `cache_version`. Cache TTL 3600 s and `make warm` (run before every sweep unless `WARM=0`) make the cache state a controlled variable. New `DEADLINE_SCOPE` flag (default `logical`) and `X-Attempt-Deadline` header for late completions. 404s are counted apart from goodput, and the sweep fails if any occur. Dashboard: single-source amplification ratios (30 s window, axis 1–4), time outside the handler, service container CPU and throttling (cAdvisor). The sweep CSV gains time-outside-the-handler and 404 columns. Session 1 results archived in `results-archive/`.
- **2026-12-05**: Session 1. Scaffolded the stack (service, Postgres, Redis, Toxiproxy, OTel Collector, Prometheus, Grafana, k6), the instrumentation, the provisioned dashboard, the capacity sweep and its CSV report. Mitigation flags reserved.
