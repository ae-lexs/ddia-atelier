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
| Redis 7.4 | Read-through cache (TTL `CACHE_TTL_SECONDS`, default 60 s) | The cache hit ratio decides how much load reaches Postgres, which is how a cold cache can trigger the failure. |
| Toxiproxy 2.12 | TCP proxy between the service and Postgres | Injects latency on demand, without touching the service or Postgres. |
| OpenTelemetry SDK + Collector 0.140 | Server-side metrics, exported every 1 s over OTLP | Vendor-neutral instrumentation; exponential histograms need no hand-picked bucket boundaries. |
| Prometheus 3.5 | Stores server metrics (OTLP receiver) and k6 metrics (remote write) | Native histograms give p50/p99 directly from `histogram_quantile`, never from averages. |
| Grafana 12.3 | One dashboard, provisioned from `grafana/dashboards/` | Dashboard as code: every run is read through the same panels. |
| k6 1.4 | Load generator, `constant-arrival-rate` executor only | Open-loop arrivals: new requests start on schedule even when the service slows down, so there is no coordinated omission. |

### Configuration flags

Every phase and every mitigation is selected by environment variables on the same binary and the same k6 script, so two runs differ in exactly the flags they were started with. The service logs its configuration at startup (`make config`) and exports it as the labels of `lab_config_info`. k6 logs its configuration in `setup()` and attaches it as labels to every k6 series. The dashboard's top row shows both.

| Flag | Where | Default | Session 1 status |
|---|---|---|---|
| `DB_POOL_SIZE` | service | `10` | active |
| `CACHE_TTL_SECONDS` | service | `60` | active |
| `DEADLINE_PROPAGATION` | service | `false` | reserved: parsed and reported only |
| `LOAD_SHEDDING`, `MAX_INFLIGHT` | service | `false`, `0` | reserved: parsed and reported only |
| `CLIENT_RETRIES` | k6 | `3` (total attempts; `make sweep` forces `1`) | active |
| `CLIENT_TIMEOUT_MS` | k6 | `250` | active |
| `RETRY_BUDGET`, `BACKOFF_JITTER` | k6 | `off`, `false` | reserved: parsed and reported only |
| `ZIPF_S` | k6 | `1.1` | active (key popularity skew) |
| `SWEEP_RATES`, `STEP_SECONDS` | k6 | `50,100,…,2000`, `60` | active (sweep shape) |

Set a flag from the shell, for example `CLIENT_TIMEOUT_MS=500 make sweep`. Service flags take effect on `make up`.

### Metrics

| Metric | Source | Meaning |
|---|---|---|
| `requests_total{attempt, outcome}` | service | `attempt` is `1` (original) or `retry`, from `X-Attempt` |
| `request_duration_seconds{outcome}` | service | native histogram; from handler entry to response written |
| `inflight_requests` | service | requests inside the handler |
| `db_pool_wait_seconds` | service | native histogram; time waiting for a pool connection |
| `cache_hits_total`, `cache_misses_total` | service | |
| `late_completions_total{attempt}` | service | finished after `X-Deadline`: the client had already given up |
| `lab_config_info{…}` | service | always 1; labels are the active configuration |
| `k6_original_requests_total` | k6 | offered load: logical requests started |
| `k6_attempts_total{attempt}` | k6 | every HTTP attempt, originals and retries |
| `k6_goodput_total` | k6 | logical requests answered 2xx before their deadline |
| `k6_client_timeouts_total`, `k6_server_errors_total` | k6 | attempts abandoned by the client / answered 5xx |
| `k6_http_req_duration_seconds` | k6 | native histogram; client-side latency, capped by the timeout |

`X-Deadline` is absolute Unix time in milliseconds: the moment this attempt's client gives up (attempt start + `CLIENT_TIMEOUT_MS`). k6 and the service share the Docker VM's clock.

## Setup

Everything runs in Docker Compose; install nothing on the host.

```bash
make up            # build and start the stack, wait until healthy
make seed          # 100,000 items in Postgres, empty cache
make sweep         # capacity sweep, retries off; prints the table, writes results/<run>/sweep.csv
make down          # stop and delete volumes
```

| Command | What it does |
|---|---|
| `make up` / `make down` | Start the stack / stop it and delete its volumes |
| `make seed` | Load the items and flush Redis |
| `make sweep` | Step offered load 50 → 2000 req/s, 60 s per step, `CLIENT_RETRIES=1`; then `make sweep-report` |
| `make sweep-report RUN_ID=<run>` | Rebuild `results/<run>/sweep.csv` from Prometheus |
| `make inject-latency LATENCY_MS=100 JITTER_MS=0` | Add latency on the Postgres proxy (both annotated in Grafana) |
| `make clear-faults` | Remove every toxic |
| `make flush-cache` | Empty Redis |
| `make annotate TEXT="…"` | Mark a phase change on the dashboard |
| `make config` | Print the service's active configuration |

| UI | URL |
|---|---|
| Grafana (dashboard `metastable-lab`, home page) | <http://127.0.0.1:3000> |
| Prometheus | <http://127.0.0.1:9090> |
| Service | <http://127.0.0.1:8080/item/1> |

### The sweep CSV

`make sweep-report` reads the step windows from `results/<run>/run.json` (written by k6) and queries Prometheus once per step. Each row covers the last 45 s of its 60 s step; the first 15 s are skipped so the transition between steps does not leak into the next row. Server quantiles come from `request_duration_seconds`; client quantiles from `k6_http_req_duration_seconds`, which a client timeout caps.

### CPU budget

All containers share the Docker Desktop VM (10 CPUs, ≈7.75 GiB on the machine used for Session 1). `compose.yaml` limits the service to 2 CPUs, Postgres to 2, k6 to 3, Redis and Toxiproxy to 1 each, so the load generator cannot starve the service and capacity numbers repeat. A changed limit is a changed system: record it next to any result.

### Layout

```
.
├── compose.yaml          # the whole stack; k6, report and curl are one-off "tools"
├── Makefile
├── service/              # Go service: main.go (handler), config.go (flags), metrics.go (OTel)
├── k6/load.js            # the only load script; PROFILE selects the load shape
├── report/               # Go: sweep run → CSV, via the Prometheus HTTP API
├── seed/seed.sql
├── toxiproxy/toxiproxy.json
├── otel-collector/config.yaml
├── prometheus/prometheus.yml
├── grafana/              # datasource, dashboard provider, dashboard JSON
└── results/              # one folder per run (git-ignored)
```

## Experiment Phases

## Results

## ADRs

## Appendix — Five Questions

## References

- Lexiang Huang, Matt Magnusson, Abishek Bangalore Muralikrishna, Salman Estyak, Rebecca Isaacs, Abutalib Aghayev, Timothy Zhu, Aleksey Charapko. "Metastable Failures in the Wild." *OSDI '22*. <https://www.usenix.org/conference/osdi22/presentation/huang-lexiang>
- Betsy Beyer et al. (eds.). *Site Reliability Engineering*. O'Reilly, 2016. Ch. 6 "Monitoring Distributed Systems" (the four golden signals), Ch. 21 "Handling Overload", Ch. 22 "Addressing Cascading Failures". <https://sre.google/sre-book/table-of-contents/>
- Martin Kleppmann, Chris Riccomini. *Designing Data-Intensive Applications*, 2nd ed. O'Reilly.
- k6, constant-arrival-rate executor: <https://grafana.com/docs/k6/latest/using-k6/scenarios/executors/constant-arrival-rate/>
- k6, Prometheus remote write output: <https://grafana.com/docs/k6/latest/results-output/real-time/prometheus-remote-write/>
- Prometheus, OTLP receiver: <https://prometheus.io/docs/guides/opentelemetry/>
- Prometheus, native histograms: <https://prometheus.io/docs/specs/native_histograms/>
- OpenTelemetry Go, metric SDK (exponential histogram aggregation): <https://pkg.go.dev/go.opentelemetry.io/otel/sdk/metric>
- Toxiproxy: <https://github.com/Shopify/toxiproxy>
- Grafana provisioning: <https://grafana.com/docs/grafana/latest/administration/provisioning/>

## Changelog

- **2026-12-05**: Session 1. Scaffolded the stack (service, Postgres, Redis, Toxiproxy, OTel Collector, Prometheus, Grafana, k6), the instrumentation, the provisioned dashboard, the capacity sweep and its CSV report. Mitigation flags reserved.
