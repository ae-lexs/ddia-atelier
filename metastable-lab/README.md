# metastable-lab

**Question:** can a metastable failure be reproduced in a small cached service, measured, and then removed one mitigation at a time? Companion to *Designing Data-Intensive Applications* (2nd ed.), chapter 2 (non-functional requirements).

**Primary source:** Lexiang Huang et al., "Metastable Failures in the Wild", *OSDI '22*.

## Start here

**In short:** if clients retry, emptying a cache once can keep a service broken long afterwards, even when the load drops. You'll build the queue that causes it, then fix it.

| I want to… | Go to | Needs |
|---|---|---|
| Understand it by doing | **[Walkthrough](docs/WALKTHROUGH.md)** | about 30 minutes, Docker |
| See the idea in pictures | [Concept map](docs/lectures/concept-map.html) ([PDF](docs/pdf/concept-map.pdf)), then the [lectures](#lectures) | a browser |
| Know what was decided, and why | [ADR-001](adr/ADR-001-overload-protection.md) | nothing |
| Check the numbers | [Results](#results), from the runs in [`runs/`](runs/) | nothing |
| Run the experiments | [Run it](#run-it) | Docker; about 16 minutes of load per phase run |

## Status

Sessions 1–4 are done: the knee, the trigger with and without retries, and four mitigations. [ADR-001](adr/ADR-001-overload-protection.md) is accepted.

## Concepts and readings

The chapter's six concepts (load, capacity, queue, tail, retries, metastability) are drawn as one chain in the [concept map](docs/lectures/concept-map.html) ([PDF](docs/pdf/concept-map.pdf)). The papers are under [Readings](#readings).

## Method

Open-loop load under [protocol v1](../docs/measurement-protocol.md), profile B. Two runs differ only in the flags they were started with. The service logs its configuration at startup and exports it as the labels of `lab_config_info`. The flags, profiles and metrics are in [`docs/configuration.md`](docs/configuration.md). What each report file holds, and how it is read from Prometheus, is in [`docs/report-format.md`](docs/report-format.md).

## Environment and baseline

| Resource | Value | How measured |
|---|---|---|
| CPUs | 10 | Docker Desktop VM, on the machine used for Session 1 |
| VM memory | ≈7.75 GiB | as above |
| Container CPU limits | service 2, Postgres 2, k6 3, Valkey 1, Toxiproxy 1 | `compose.yaml` |
| Container memory limits | none | `compose.yaml` |
| Engine memory | Valkey `maxmemory` per profile (`knee`: 3,500,000 bytes, `allkeys-lru`); Postgres defaults | `profiles/*.mk`, `CONFIG GET` |
| Measured | 2026-12-05 | |

The CPU limits keep the load generator from starving the service, so capacity numbers repeat. A changed limit is a changed system: record it next to any result.

| Component | Role | Why this one |
|---|---|---|
| Service (Go 1.26, `net/http`) | `GET /item/{id}`, read-through cache in front of Postgres | Small, explicit concurrency: every queue in the request path is visible in the code |
| Postgres 17 | Source of truth, 100,000 items | The slow, connection-limited resource behind the cache; its pool wait is the hidden queue |
| Valkey 9.2.1 | Read-through cache, TTL longer than any run, bounded by `CACHE_MAXMEMORY` | BSD-licensed, RESP-compatible fork of Redis. The hit ratio decides how much load reaches Postgres, which is how a cold cache triggers the failure |
| Toxiproxy 2.12 | TCP proxy between the service and Postgres | Adds the profile's base DB latency and trigger latency without touching either side |
| OpenTelemetry SDK + Collector 0.140 | Server metrics, exported every 1 s over OTLP | Vendor-neutral; exponential histograms need no hand-picked buckets |
| Prometheus 3.5 | Server metrics (OTLP receiver) and k6 metrics (remote write) | Native histograms give p50 and p99 directly, never from averages |
| cAdvisor 0.61.1 | Per-container CPU and CFS throttling | Shows whether the service is CPU-bound, which it can't see from inside |
| Grafana 12.3 | One dashboard, provisioned from `grafana/dashboards/` | Every run is read through the same panels |
| k6 1.4 | Load generator, `constant-arrival-rate` only | Open-loop arrivals, so there is no coordinated omission |

**Host dependencies (declared):**

- `pmset` (macOS power log) records host sleeps, which invalidate a run. Elsewhere `scripts/host-sleeps.sh` prints "unchecked".
- `caffeinate` holds a no-sleep assertion through long runs, when present.
- `column` formats the sweep table.

All three ship with macOS.

## Run it

From an empty checkout, run the first four commands in order.

| Command | What it does |
|---|---|
| `make up` | Build and start the stack (profile `knee`), wait until healthy, apply the base DB latency |
| `make seed` | 100,000 items in Postgres, empty cache |
| `make sweep` | Warm, then the capacity sweep with retries off; writes `results/<run>/sweep.csv` |
| `make phases RUN_ID=trigger-control CLIENT_RETRIES=1` | Drain, warm, run phases A–E, report |
| `make down` / `make reset` | Stop, keeping the volumes / stop and delete them |
| `make ps`, `make logs`, `make config` | Containers, service logs, the service's active configuration |
| `make warm`, `make drain`, `make service` | Warm until the hit ratio is stable; wait until nothing is in flight; recreate the service with the shell's flags |
| `make sweep-report`, `make phases-report`, `make compare RUNS=a,b,…` | Rebuild a run's CSVs from Prometheus; one row per phase run |
| `make inject-latency`, `make clear-faults`, `make flush-cache`, `make base-latency` | Triggers and faults; `flush-cache` is a trigger, never a setup step |
| `make annotate TEXT="…"` | Mark a phase change on the dashboard |
| `make calibrate-cache BYTES="…"` | For each `maxmemory`: set it live, flush, warm, print the settled hit ratio |
| `make lecture-pdf`, `make lock` | Print `docs/lectures/*.html` to `docs/pdf/`; tidy the service's `go.mod` and `go.sum` |

The UIs: Grafana <http://127.0.0.1:3000> (dashboard `metastable-lab`), Prometheus <http://127.0.0.1:9090>, the service <http://127.0.0.1:8080/item/1>.

## Working agreement

| Artifact | Written by |
|---|---|
| Service, k6 script, report, dashboard, scripts, Makefile | not recorded |
| ADR-001 | not recorded |
| Concept map and lectures | not recorded |
| The walkthrough | Claude |

## Configuration

Flags, mitigation flags, profiles and metrics: [`docs/configuration.md`](docs/configuration.md). Set a flag from the shell, for example `CLIENT_TIMEOUT_MS=500 make sweep`. A profile (`LAB_PROFILE`, default `knee`) fixes the system's shape.

## Layout

```
.
├── compose.yaml, Makefile   # the whole stack; k6, report and curl are one-off "tools"
├── service/                 # Go service: handler, flags, OTel metrics
├── k6/load.js               # the only load script; PROFILE selects the shape
├── report/                  # Go: a run → CSVs, via the Prometheus HTTP API
├── profiles/                # the system's shape per profile
├── scripts/                 # warm, sweep, phases, drain, host sleeps, cache calibration, lecture PDF
├── seed/, toxiproxy/, otel-collector/, prometheus/, grafana/   # infrastructure config
├── adr/                     # architecture decision records
├── docs/                    # WALKTHROUGH.md, configuration, report format, findings/, lectures/, pdf/
├── runs/                    # committed runs that the ADR and lectures cite
└── results/                 # scratch runs (git-ignored)
```

## Results

- Past the knee of the `knee-v1` sweep, goodput falls to the cache-hit share ([lecture 2](docs/lectures/lecture-2-offered-load-and-goodput.html); [`runs/knee-v1/sweep.csv`](runs/knee-v1/sweep.csv)).
- The same cache flush recovers without retries and becomes a sustained failure with them, through a load cut ([lecture 3](docs/lectures/lecture-3-retries-and-the-trigger.html); [`trigger-control`](runs/trigger-control/summary.txt), [`trigger-retries`](runs/trigger-retries/summary.txt)).
- Of the four mitigations, bounding the database queue recovers fastest, and adding the other layers doesn't speed it up ([lecture 4](docs/lectures/lecture-4-the-fixes.html); [`runs/compare-session4.csv`](runs/compare-session4.csv)).

## Decisions

- [ADR-001](adr/ADR-001-overload-protection.md): bound the database queue with load shedding as the primary overload protection, with deadline propagation and a retry budget with backoff and jitter as secondary layers.

## Findings

[`docs/findings/README.md`](docs/findings/README.md).

## Lectures

Open the HTML pages in a browser for the interactive versions (sliders, run pickers, hover details). The PDFs are static snapshots.

- [Concept map](docs/lectures/concept-map.html) ([PDF](docs/pdf/concept-map.pdf)): the six concepts as one chain, each with its formula, units, panel and measured number.
- [Lecture 1: percentiles](docs/lectures/lecture-1-percentiles.html) ([PDF](docs/pdf/lecture-1-percentiles.pdf)): p50 measures the cache and p99 the database.
- [Lecture 2: offered load and goodput](docs/lectures/lecture-2-offered-load-and-goodput.html) ([PDF](docs/pdf/lecture-2-offered-load-and-goodput.pdf)): the knee, and why goodput past it falls to the hit share.
- [Lecture 3: retries and the trigger](docs/lectures/lecture-3-retries-and-the-trigger.html) ([PDF](docs/pdf/lecture-3-retries-and-the-trigger.pdf)): the loop that kept the failure alive.
- [Lecture 4: the fixes](docs/lectures/lecture-4-the-fixes.html) ([PDF](docs/pdf/lecture-4-the-fixes.pdf)): the four Session 4 runs as a race in hit ratio after the flush.

## If I came back

- Nothing needs to be downloaded. `make up && make seed` rebuilds the stack. `make down` now keeps the volumes; `make reset` deletes them.
- A new run writes to the git-ignored `results/<run>/`. Copy a run into `runs/` when a report or ADR cites it.
- On macOS keep the lid open: host sleep freezes the Docker VM and invalidates a phase run.
- The open questions are ADR-001's residual risks: a bound by queue time instead of count, and coalescing duplicate misses.

## References

### Readings

- Jeffrey Dean, Luiz André Barroso. "The Tail at Scale." *Communications of the ACM*, 2013. <https://www.barroso.org/publications/TheTailAtScale.pdf>
- Betsy Beyer et al. (eds.). *Site Reliability Engineering*. O'Reilly, 2016. Ch. 6, "Monitoring Distributed Systems." <https://sre.google/sre-book/monitoring-distributed-systems/>
- The same book, ch. 22, "Addressing Cascading Failures." <https://sre.google/sre-book/addressing-cascading-failures/>
- Lexiang Huang et al. "Metastable Failures in the Wild." *OSDI '22*. <https://www.usenix.org/conference/osdi22/presentation/huang-lexiang>
- Richard I. Cook. "How Complex Systems Fail." <https://how.complexsystems.fail/>
- Jaz Volpert. "When Imperfect Systems are Good, Actually: Bluesky's Lossy Timelines." 2025. <https://jazco.dev/2025/02/19/imperfection/>

### Other sources

- Betsy Beyer et al. (eds.). *Site Reliability Engineering*. O'Reilly, 2016. Ch. 21, "Handling Overload." <https://sre.google/sre-book/table-of-contents/>
- Brendan Gregg. "The USE Method." <https://www.brendangregg.com/usemethod.html>
- Brendan Gregg. "Thinking Methodically about Performance." *ACM Queue* 10(12), 2012. <https://queue.acm.org/detail.cfm?id=2413037>
- Tom Wilkie. "The RED Method: How to Instrument Your Services." Grafana Labs blog, 2018. <https://grafana.com/blog/the-red-method-how-to-instrument-your-services/>
- Martin Kleppmann, Chris Riccomini. *Designing Data-Intensive Applications*, 2nd ed. O'Reilly.
- k6, constant-arrival-rate executor: <https://grafana.com/docs/k6/latest/using-k6/scenarios/executors/constant-arrival-rate/>
- Prometheus, OTLP receiver: <https://prometheus.io/docs/guides/opentelemetry/>
- Toxiproxy: <https://github.com/Shopify/toxiproxy>
- Valkey: <https://valkey.io/>
- cAdvisor: <https://github.com/google/cadvisor>
- Linux CFS bandwidth control: <https://docs.kernel.org/scheduler/sched-bwc.html>
- Grafana provisioning: <https://grafana.com/docs/grafana/latest/administration/provisioning/>

The references for the flags and metrics are in [`docs/configuration.md`](docs/configuration.md), for the reports in [`docs/report-format.md`](docs/report-format.md), and for the decision in [ADR-001](adr/ADR-001-overload-protection.md#references).

## Changelog

- **2026-12-29**: "Start here" at the top; working agreement below "Run it"; `make lock`.
- **2026-12-29**: Prometheus keeps metrics for 1 year; its default was 15 days.
- **2026-12-29**: `docs/WALKTHROUGH.md`.
- **2026-12-29**: Readings separated from other sources, three added; "Run it" as one table.
- **2026-12-26**: README to the lab template; `runs/`, `docs/configuration.md`, `docs/report-format.md`, findings index; `down` keeps volumes, `reset` deletes them.
- **2026-12-20**: PDF snapshots of the concept map and lectures (7090fe6).
- **2026-12-20**: ADR-001, concept map, four lectures; the user contract: SLO, SLI and burn-rate rules (ddcdf26).
- **2026-12-12**: Session 4: deadline propagation, retry budget with backoff and jitter, load shedding; `make compare` (9938272).
- **2026-12-12**: Drain timed under `caffeinate`, host-sleep checks, `drain.csv`; exact timeout gate on the dashboard (37753b5).
- **2026-12-12**: Session 3: phase script A–E and its report with validity checks (445b6f3); runs archived (4bb04ea).
- **2026-12-11**: Dashboard: time outside the handler gated on client p99 below the timeout (92ee90e); `knee-v1` archived (6298ad4).
- **2026-12-11**: Session 2: profiles, base DB latency, bounded cache, early-stop sweep (4ebcc5f).
- **2026-12-06**: Session 1b: Valkey replaces Redis, controlled cache state, deadline scope, 404 check (5a0258b).
- **2026-12-05**: Session 1: the stack, instrumentation, dashboard and capacity sweep (e846a4e).
