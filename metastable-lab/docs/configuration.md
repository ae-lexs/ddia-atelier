# Configuration: flags, profiles and metrics

How a run is configured and what it emits. Moved whole from the lab README on 2026-12-26; paths are relative to the lab folder.

## Configuration flags

Every phase and every mitigation is selected by environment variables on the same binary and the same k6 script, so two runs differ in exactly the flags they were started with. The service logs its configuration at startup (`make config`) and exports it as the labels of `lab_config_info`. k6 logs its configuration in `setup()` and attaches it as labels to every k6 series. The dashboard's top row shows both.

| Flag | Where | Default | Status |
|---|---|---|---|
| `LAB_PROFILE` | make | `knee` | active: selects `profiles/<name>.mk` |
| `DB_POOL_SIZE` | service | `10` (profile `knee`: 5) | active |
| `CACHE_TTL_SECONDS` | service | `3600` | active |
| `CACHE_MAXMEMORY` | Valkey | `0` = unbounded (profile `knee`: 3500000 bytes) | active: Valkey `maxmemory`, policy `allkeys-lru`; both reported from `CONFIG GET` |
| `BASE_DB_LATENCY_MS` | Toxiproxy | `0` (profile `knee`: 40) | active: applied by `make up` as toxic `base_latency`, downstream only |
| `DEADLINE_PROPAGATION` | service | `false` | active (Session 4): see [Mitigation flags](#mitigation-flags) |
| `LOAD_SHEDDING`, `MAX_DB_WAITERS` | service | `false`, `23` | active (Session 4): see [Mitigation flags](#mitigation-flags) |
| `SLO_TARGET` | service | `0.99` | active: the user contract, SLO on goodput ÷ offered; exported as the gauge `slo_target` (and the `lab_config_info` label `slo_target`) for the "User contract" row; the service does not act on it. Error budget = 1 − `SLO_TARGET` |
| `CLIENT_RETRIES` | k6 | `3` (total attempts; `make sweep` forces `1`; `make phases` requires it) | active |
| `CLIENT_TIMEOUT_MS` | k6 | `250` | active |
| `DEADLINE_SCOPE` | k6 | `logical` | active: `logical` = one deadline per logical request; `attempt` = one per attempt (Session 1 behaviour) |
| `RETRY_BUDGET`, `BACKOFF_JITTER` | k6 | `false`, `false` | active (Session 4): see [Mitigation flags](#mitigation-flags) |
| `ZIPF_S` | k6 | `1.1` | active (key popularity skew) |
| `SWEEP_RATES`, `STEP_SECONDS` | k6 | `50,100,…,2000`, `60` (profile `knee`: `100,…,800`) | active (sweep shape) |
| `PHASE_RATES`, `PHASE_SECONDS` | k6 | `280,400,400,280,150`, `120,180,300,180,180` | active: rate (req/s) and duration (s) of phases A–E of `PROFILE=phases` |
| `STOP_BELOW` | sweep | `0` = run every step (profile `knee`: `0.80`) | active: after the first step whose goodput < `STOP_BELOW` × offered, run one more step, then stop |
| `WARM` | make | `1` | active: `WARM=0 make sweep` skips the warm-up |
| `WARM_RATE`, `WARM_SECONDS` | warm-up | `2000` (profile `knee`: 300), `30` | active (warm-up shape) |
| `WARM_TOLERANCE`, `WARM_STABLE_ROUNDS`, `WARM_MAX_ROUNDS` | warm-up | `0.01`, `3`, `20` | active: stable when the last 3 rounds all lie within ±0.01 of their mean |

Set a flag from the shell, for example `CLIENT_TIMEOUT_MS=500 make sweep`. Service flags take effect on `make up` or `make service`; `make phases` runs `make service` itself, so a phase run always gets the service flags of the shell that started it.

## Mitigation flags

Three fixes, all off by default, each with a counter that exists at 0 from startup and a panel in the dashboard's "Mitigations" row. Every 5xx they produce is retried by k6 like any other 5xx, so each fix meets the same client.

| Flag | Where | What it does | Counter |
|---|---|---|---|
| `DEADLINE_PROPAGATION=true` | service | Reads `X-Attempt-Deadline` (the moment the client abandons this attempt). If it has passed before the cache lookup, answers 504 at once. Otherwise it is the context deadline of the pool acquire, so a request still waiting for a connection when the deadline passes leaves the queue and gets 504. A query that has started runs to the end and fills the cache. | `requests_total{outcome="expired"}` |
| `RETRY_BUDGET=true` | k6 | A retry is sent only while this VU's retries in the last 10 s are fewer than 10% of its original requests in the last 10 s; otherwise the logical request fails without the retry. k6 VUs share no state, so **the budget is per VU**, not per client: each VU keeps its own 10 s window. | `k6_retries_denied_total` |
| `BACKOFF_JITTER=true` | k6 | Before retry n+1 (n = the attempt that just failed) waits random(0, min(1000 ms, 50 ms × 2ⁿ)): exponential backoff with full jitter, 0–100 ms before the second attempt and 0–200 ms before the third. | `k6_backoff_seconds_total` (total wait) |
| `LOAD_SHEDDING=true`, `MAX_DB_WAITERS` | service | Sheds at the database queue, not at the front door: on a cache miss, if `MAX_DB_WAITERS` requests are already waiting for a pool connection, answers 503 at once without querying. Hits are never shed. | `requests_total{outcome="shed"}`; gauge `db_pool_waiters` |

`RETRY_BUDGET` and `BACKOFF_JITTER` are separate flags but one fix: Session 4 runs them together. With `BACKOFF_JITTER`, `maxVUs` and `gracefulStop` include the longest backoff (rate × (retries × timeout + Σ caps) × 4 + 100; 1,780 VUs at 400 req/s with 3 attempts).

`MAX_DB_WAITERS` defaults to 23, from Little's Law: waiters ≈ pool throughput × the time a waiter can still afford to wait. Pool throughput ≈ 116 connections/s (5 connections, ≈ 43 ms per query: the 40 ms toxic plus the query; measured during the drain after `trigger-retries`). The wait budget is the client timeout minus one query, 250 − ≈ 45 ≈ 200 ms. 116 × 0.2 ≈ 23.

`late_completions_total` counts requests that finished after their `X-Attempt-Deadline`, except `outcome="expired"`: a 504 from `DEADLINE_PROPAGATION` is the server giving up, not completed work.

## Profiles

A profile, `profiles/<name>.mk`, fixes the system's shape: pool size, base DB latency, cache size, warm-up rate, sweep rates and stop rule. `LAB_PROFILE` selects it (default `knee`); any value in it can still be overridden from the shell (`DB_POOL_SIZE=8 make up`). The profile name is a label of `lab_config_info`.

| Profile | `DB_POOL_SIZE` | `BASE_DB_LATENCY_MS` | `CACHE_MAXMEMORY` | `WARM_RATE` | `SWEEP_RATES` | `STOP_BELOW` |
|---|---|---|---|---|---|---|
| `knee` (Session 2) | 5 | 40 | 3500000 (≈ 0.80 hit ratio) | 300 | 100 … 800 | 0.80 |
| `baseline-v1` (Session 1b) | 10 | 0 | 0 (unbounded) | 2000 | 50 … 2000 | 0 (never stop) |

## Metrics

Every counter series exists from the start at 0, for every label value it can take: the service creates them at startup, k6 in `setup()`. On the dashboard, "no data" means a broken pipeline, never "nothing happened". The exception is k6's built-in `dropped_iterations`, which k6 creates on the first drop.

| Metric | Source | Meaning |
|---|---|---|
| `requests_total{attempt, outcome}` | service | `attempt` is `1` (original) or `retry`, from `X-Attempt`; `outcome` is `ok`, `not_found`, `client_error`, `error`, `expired` (504, `DEADLINE_PROPAGATION`) or `shed` (503, `LOAD_SHEDDING`) |
| `request_duration_seconds{outcome}` | service | native histogram; from handler entry to response written |
| `inflight_requests` | service | requests inside the handler |
| `db_pool_wait_seconds` | service | native histogram; time waiting for a pool connection |
| `cache_hits_total`, `cache_misses_total` | service | |
| `late_completions_total{attempt}` | service | finished after `X-Attempt-Deadline`: the client had already abandoned that attempt (`outcome="expired"` excluded) |
| `db_pool_waiters` | service | requests waiting for a pool connection right now |
| `slo_target` | service | gauge: the `SLO_TARGET` flag (0–1) |
| `sli:goodput_ratio:rate1m`, `sli:goodput_ratio:rate5m` | Prometheus recording rule (`prometheus/rules.yml`) | SLI = `sum(rate(k6_goodput_total[w])) / sum(rate(k6_original_requests_total[w]))`, w = 1 m, 5 m; no unit, 0–1; summed over every k6 series. Panel "SLI: goodput ÷ offered, against the SLO" (with `slo_target` as the SLO line) |
| `sli:goodput_ratio:rate1h` | Prometheus recording rule | the same over 1 h, for the 1 h burn rate |
| `slo:burn_rate:5m`, `slo:burn_rate:1h` | Prometheus recording rule | burn rate = error rate ÷ error budget = (1 − SLI) ÷ (1 − `slo_target`), over 5 m and 1 h; no unit; 1 = the budget spent exactly over the SLO window. Panel "Error budget burn rate (5 m and 1 h)", with a reference line at 1 |
| `lab_config_info{…}` | service | always 1; labels are the active configuration, including `cache_engine` and `cache_version` (read from the cache server's `INFO` at startup) |
| `k6_original_requests_total` | k6 | offered load: logical requests started |
| `k6_attempts_total{attempt}` | k6 | every HTTP attempt, originals and retries |
| `k6_goodput_total` | k6 | logical requests answered 2xx before `X-Deadline` (404s never count) |
| `k6_not_found_total{attempt}` | k6 | attempts answered 404, counted apart from goodput and errors |
| `k6_client_timeouts_total`, `k6_server_errors_total` | k6 | attempts abandoned by the client / answered 5xx |
| `k6_retries_denied_total`, `k6_backoff_seconds_total` | k6 | retries refused by `RETRY_BUDGET` / seconds waited by `BACKOFF_JITTER` |
| `k6_http_req_duration_seconds` | k6 | native histogram; client-side latency, capped by the timeout |
| `container_cpu_usage_seconds_total`, `container_cpu_cfs_periods_total`, `container_cpu_cfs_throttled_periods_total`, `container_spec_cpu_quota`, `container_spec_cpu_period` | cAdvisor | container CPU used, CFS periods, throttled periods, CPU limit (Prometheus keeps only these) |

Both deadline headers are absolute Unix time in milliseconds; k6 and the service share the Docker VM's clock.

- `X-Deadline`: with `DEADLINE_SCOPE=logical`, first attempt start + `CLIENT_TIMEOUT_MS`, the same on every attempt; with `attempt`, this attempt's start + `CLIENT_TIMEOUT_MS`. Goodput is judged against it.
- `X-Attempt-Deadline`: always this attempt's start + `CLIENT_TIMEOUT_MS`, the moment the client abandons the attempt. `late_completions_total` is judged against it.

## References

- Prometheus, recording rules: <https://prometheus.io/docs/prometheus/latest/configuration/recording_rules/>
- Prometheus, native histograms: <https://prometheus.io/docs/specs/native_histograms/>
- OpenTelemetry Go, metric SDK (exponential histogram aggregation): <https://pkg.go.dev/go.opentelemetry.io/otel/sdk/metric>
- Valkey key eviction (`maxmemory`, `allkeys-lru`): <https://valkey.io/topics/lru-cache/>
- k6, constant-arrival-rate executor: <https://grafana.com/docs/k6/latest/using-k6/scenarios/executors/constant-arrival-rate/>
- Betsy Beyer et al. (eds.), *Site Reliability Engineering*, Ch. 4 "Service Level Objectives": <https://sre.google/sre-book/service-level-objectives/>
- *The Site Reliability Workbook*, Ch. 5 "Alerting on SLOs" (burn rate): <https://sre.google/workbook/alerting-on-slos/>
- Marc Brooker, "Exponential Backoff And Jitter", AWS Architecture Blog, 2015: <https://aws.amazon.com/blogs/architecture/exponential-backoff-and-jitter/>

## Changelog

- **2026-12-26**: Moved from the README (sections Configuration flags, Mitigation flags, Profiles, Metrics), text unchanged.
