# derivation-lab

**Question:** one Postgres table is the source of truth, and several readers need it in different shapes. For a given read target and freshness budget, which derived copy earns its place: an index, a materialized view or a columnar copy? Who pays for it, and when? Companion to *Designing Data-Intensive Applications* (2nd ed.), chapter 4 (Storage and Retrieval).

**Primary source:** Manos Athanassoulis et al., "Designing Access Methods: The RUM Conjecture", *EDBT 2016*.

## Start here

**In short:** one Postgres table of New York taxi trips, and three people asking it different questions. You'll build each way to answer faster (two indexes, a stored answer, a second copy in files) and see who pays for it.

| I want to… | Go to | Needs |
|---|---|---|
| Understand it by doing | **[Walkthrough](docs/WALKTHROUGH.md)** | about 30 minutes, after a 400 MB download and a load |
| See the idea in pictures | [Chapter 4 lecture](docs/pdf/ch4-what-a-copy-costs.pdf), a PDF record of the page | nothing |
| Know what was decided, and why | [ADR-001](adr/ADR-001-serve-the-dashboard-from-a-view.md) | nothing |
| Check the numbers | [`OPTIONS.md`](reports/OPTIONS.md), [`DESIGN.md`](reports/DESIGN.md) | nothing |
| Run the experiments | [Run it](#run-it) | Docker; 10 minutes to about an hour per run, on a quiet machine |

## Status

Both baseline sessions and the three derived copies are measured. [ADR-001](adr/ADR-001-serve-the-dashboard-from-a-view.md) is accepted: two indexes, and a materialized view for the dashboard, refreshed every 2 minutes. With a 4-minute refresh, paced readers met every target and a non-stop one missed the write target ([`reports/DESIGN.md`](reports/DESIGN.md)); 2 minutes has not run yet: the repeat run is pending.

## Concepts and readings

- [`docs/UPDATE-PATH.md`](docs/UPDATE-PATH.md): when an update has to touch the indexes, and who pays for it.
- The papers are under [Readings](#readings).

## Method

Reads follow [protocol v1](../docs/measurement-protocol.md), profile A; the replay of October is open loop, profile B. `RATE` is the replay's speed as a multiple of real time. The deviations, what makes a window invalid, and the rules used to compare options are in [`docs/method.md`](docs/method.md).

### Readers and targets

| Query | Reader | Answer within | Can be stale by |
|---|---|---|---|
| Q1: trips in progress now, by pickup zone | dispatcher | 100 ms | 5 seconds, counted on the screen, asked every 2 s |
| Q2: trips, revenue and average duration by pickup hour and zone, last 30 replayed days | operations dashboard | 1 second | 5 minutes |
| Q3: tipping by month over the full history, filtered on fields nobody would index | analyst | 5 seconds | 1 hour |

**Writes, with readers on:** the replay stays on schedule, and p95 commit time is at most twice its no-reader value.

## Environment and baseline

| Resource | Value | How measured |
|---|---|---|
| CPUs | 10 | `docker info` |
| VM memory | 8,321,712,128 bytes (≈7.75 GiB) | `docker info` |
| Container limits | Postgres 3 GiB memory, no CPU limit; tools: none | `compose.yaml` |
| Engine memory | `shared_buffers` 1 GB; `work_mem` 4 MB (default) | `pg_settings` |
| WAL | `wal_level=logical`, `synchronous_commit=on`, `fsync=on`, `full_page_writes=on`, `checkpoint_timeout` 5 min, `max_wal_size` 1 GB; all but `wal_level` are defaults | `pg_settings` |
| Logging | `log_autovacuum_min_duration=0`, `log_autoanalyze_min_duration=0`: every run is logged with its time and WAL; when it runs is unchanged | `compose.yaml` |
| Extensions | `pg_stat_statements` (preloaded), `pageinspect` (only for `make row-sizes`) | `compose.yaml` |
| Autovacuum | on, all defaults (`autovacuum_vacuum_scale_factor` 0.2) | `pg_settings` |
| Measured | 2026-12-28 | |

`wal_level=logical` is set before any measurement because it changes the WAL volume the baseline is measured in, and so that a later session can read the change stream.

| Piece | Version |
|---|---|
| Postgres | 19.0 |
| Tools image | Python 3.15.3, uv 0.14.0; `polars` 2.2.0, `psycopg` 3.3.11, locked in `tools/uv.lock` |

**Host dependencies (declared),** all shipped with macOS, beyond Docker and `make`:

- `uptime` reads the host's load at the start and end of a window.
- `pmset` (power log) records host sleeps, which invalidate a window; elsewhere `scripts/host-sleeps.sh` prints "unchecked".
- `caffeinate` keeps the host awake through a baseline session, when present.

No port is published.

## Run it

From an empty checkout, run the first four commands in order. `make help` lists every target with its options.

| Command | What it does |
|---|---|
| `make up` | Start Postgres, wait until healthy, build the tools image |
| `make fetch-data` | Download six months of trips and the zone lookup into `data/raw/` (about 400 MB) |
| `make load-history` | Load May to September into `core.trips`, checked against the source; `FILLFACTOR=100` |
| `make replay RATE=1000` | One 10-minute measured window, written to `results/replay-r1000/` |
| `make down` / `make reset` | Stop, keeping the volume / stop and delete it |
| `make ps`, `make logs`, `make psql` | Services and their health; the Postgres log; a shell in the database |
| `make profile` | Profile the raw files into `reports/PROFILE.md` (about 1 min) |
| `make query FILE=queries/… [NOW=…]` | Run one query file in `psql` |
| `make row-sizes` | The size of an in-progress and a finished row, and the fillfactor they imply |
| `make calibrate [WORKERS=…]` | Unpaced events for one minute, to choose the rates |
| `make replay-full RATE=…` | Replay all of October and check it against the source |
| `make reset-replay` | Return `core.trips` to its state after `load-history` (`make replay` does it first) |
| `make baseline RUN=… SESSION=… RATES="a b c" MIDDLE=b LOWER=…` | One baseline session (about 65 min) |
| `make reader-windows RUN=…`, `make flush-probe RUN=…` | Two windows, without and with a non-stop reader (25 min); a flush beside other loads (1 min) |
| `make options-windows RUN=…` | Paced readers with no change, without parallel query, and with the dispatcher index (50 min) |
| `make copies-windows RUN=…` | The view and the Parquet copy (30 min) |
| `make pickup-windows RUN=… WINDOW=… MINUTES=…` | Two indexes and no copy |
| `make work-mem-windows RUN=…` | The same, with more `work_mem` for the dashboard (15 min) |
| `make design-windows RUN=…` | ADR-001's design: no reader, paced, non-stop (45 min) |
| `make baseline-report`, `make reader-report`, `make options-report`, `make design-report` | Copy the runs they are given to `runs/` and write `reports/BASELINE.md`, `READER.md`, `OPTIONS.md` or `DESIGN.md` |
| `make lock` | Re-resolve `tools/uv.lock` |

## Working agreement

| Artifact | Written by |
|---|---|
| The lab's concept (data derivation) and the first budgets, seconds and minutes | Alexis |
| Dataset, lab shape and the three derived copies | proposed by Claude, accepted by Alexis |
| Read and write targets | proposed by Claude, accepted by Alexis: the write target and the analyst's 1 hour on 2026-12-28, the rest after part A of brief 02 |
| Loading rules and measurement windows | proposed by Claude, accepted by Alexis with conditions |
| Brief 01 | Claude |
| Briefs 01b and 02 | carried over by Alexis; who drafted them is not recorded |
| [Predictions](docs/predictions.md) | Alexis, after discussing the mechanism with Claude |
| The rules that chose between two indexes and the view | proposed by Claude, accepted by Alexis |
| [Walkthrough](docs/WALKTHROUGH.md) | carried over by Alexis; who drafted it is not recorded |
| The chapter 4 lecture | Claude, from Alexis's five ideas |
| Schema, queries, loader, replayer, measurement harness, reports, this README | Claude |
| ADR-001 | drafted by Claude from Alexis's outline; accepted by Alexis on 2026-12-29, with changes |
| "What transfers" (draft) | Claude, from Alexis's outline |

## Data

| Dataset | Source | Terms | Status |
|---|---|---|---|
| Yellow taxi trip records, 2026-05 to 2026-10, monthly Parquet | [NYC TLC trip record data](https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page) | see below | profiled |
| Taxi zone lookup, CSV | the same page | see below | profiled |

- **Pinned:** [`ingest/sources.json`](ingest/sources.json) holds each file's URL, size, sha256 and download date. `make fetch-data` fails if a published file no longer matches, because the TLC republishes past months.
- **Terms, read on 2026-12-28:** the trip data page names no data license. It says the data was collected by technology providers, was not created by the TLC, and that the TLC "makes no representations as to the accuracy of these data". The [NYC.gov terms of use](https://www.nyc.gov/main/terms-of-use) provide the site's content "as is" and reserve all rights to the City. The files are therefore downloaded, never committed; the repo holds only counts and a few sample rows.

**Loading rules.** May to September are history, October is replayed. Rows are excluded in this order; the evidence is in [`PROFILE.md`](reports/PROFILE.md), sections 3 and 4.1.

| Rule | May–Sep | Oct | Total |
|---|---|---|---|
| Drop-off at or before pickup (this removes vendor 7) | 235,573 | 53,808 | 289,381 |
| Pickup outside the file's month | 114 | 34 | 148 |
| Longer than 6 h | 3,845 | 698 | 4,543 |
| Negative fare or total | 73,103 | 16,445 | 89,548 |
| Second copy: same vendor, times and zones. The row with `payment_type` 0 stays, then the lower `total_amount` | 273,392 | 129,889 | 403,281 |
| **Kept** | **18,084,926** | **4,165,220** | **22,250,146** |

- **Refunds:** only the negative row of a refunded trip is dropped, because the trip happened. Fare revenue is therefore overstated by about 0.4% (79,575 trips, $1.87M).
- **Assumption:** `passenger_count` is known when the trip starts. The TLC's dictionary doesn't say when it is entered.

## Layout

```
.
├── compose.yaml, Makefile, .env.example   # Postgres and a tools container
├── tools/          # the tools image: Dockerfile, pyproject.toml, uv.lock
├── ingest/         # fetch.py, its pinned sources.json, profile.py; trips.py (loading rules), load_history.py
├── postgres/       # schema.sql: core.trips
├── copies/         # the materialized view and the Parquet copy, and the slow-commit check
├── replay/         # replay.py (October as live traffic), reset.py
├── queries/        # Q1 to Q3, one file per reader
├── measure/        # counters, machine load, idle reads, CPU per query, the report generators
├── scripts/        # one window, one read set, each group of windows, host sleeps
├── reports/        # PROFILE.md, BASELINE.md, READER.md, OPTIONS.md, DESIGN.md
├── runs/           # raw results of the measured windows
├── adr/            # ADR-001
├── docs/           # method.md, WALKTHROUGH.md, UPDATE-PATH.md, predictions.md, briefs/, findings/, pdf/
└── data/, logs/, results/   # downloads and scratch output (git-ignored)
```

## Results

- **The source has duplicates and gaps:** from July on, vendor 1 records its app-dispatched trips twice, and vendor 7 never records a duration ([`PROFILE.md`](reports/PROFILE.md), sections 3 and 4.1).
- **With only the primary key, 45% of trip-end updates are HOT,** and 99.8% when live trips leave room on the page (fillfactor 47). The prediction for the first was near zero ([`BASELINE.md`](reports/BASELINE.md)).
- **The dispatcher index takes that share to 0,** as predicted, even with room on the page ([`OPTIONS.md`](reports/OPTIONS.md), section 3).
- **One non-stop reader slows every commit:** p95 goes from 0.49 to 3.19 ms, because the writers wait longer for the WAL flush. Disk reads aren't the main cause ([`READER.md`](reports/READER.md)).
- **With paced readers, the dispatcher index alone meets every target but Q2's 1 second;** at 5 seconds it would meet them all ([`OPTIONS.md`](reports/OPTIONS.md), section 1).
- **Either copy brings Q2 under 1 second.** Refreshed every minute, the Parquet copy with DuckDB costs a seventh of the view's CPU, as predicted. With the pickup index and a slower refresh, the two cost about the same (calculated; [`OPTIONS.md`](reports/OPTIONS.md), sections 5 and 6, and [`DESIGN.md`](reports/DESIGN.md), section 3).
- **Two indexes and no copy miss Q2's target,** also with more `work_mem` ([`DESIGN.md`](reports/DESIGN.md), section 4).
- **The chosen design, run with a 4-minute refresh, meets every target with paced readers.** With a non-stop one the write target is still missed, because Q3 stays on the table ([`DESIGN.md`](reports/DESIGN.md)).
- **Flushes here don't reach stable storage,** so the slowdown ratios belong to this machine ([`OPTIONS.md`](reports/OPTIONS.md), section 7).

## Decisions

- [ADR-001](adr/ADR-001-serve-the-dashboard-from-a-view.md) (accepted): two indexes on the table, a materialized view for the dashboard refreshed every 2 minutes, and when to move Q3 or Q2 to a columnar copy.

## Findings

[`docs/findings/README.md`](docs/findings/README.md): commits are slow for the first minutes after a restart, and the analyst's question can be slow the first time in a new DuckDB shell.

## What transfers

**The portable tool: price a copy before building it.**

1. **Give each reader two numbers:** how fast, and how stale. A looser target can remove the copy altogether.
2. **Try the changes with nothing to keep in sync first:** an index for the reader, an index that narrows the scan, a limit on the reader.
3. **Count reads per refresh.** With `Q` the cost of the query on the source, `r` of a read from the copy and `R` of a refresh, a copy saves work when

   `reads per refresh > R ÷ (Q − r)`

   A full refresh costs about one run of the query, so the answer is often "more than one".
4. **Between two copies, find the break-even.** One is dear to refresh and cheap to read (A), the other the reverse (B). A wins when

   `reads per minute > (A's refresh cost per minute − B's refresh cost per minute) ÷ (B's read − A's read)`

   Refresh cost per minute includes the indexes the refresh needs. **The interval and the refresh's input decide as much as the kind of copy:** here, going from every minute to every 2 takes the break-even from 42 reads per minute to 19, and an index that narrows the refresh takes it to 4 or fewer (calculated).
5. **Ask what happens to a lost update:** what detects it, and what repairs it. A copy rebuilt in full repairs itself. One fed only with changes doesn't, and needs a reconciliation.
6. **If the copy is fed by timestamp, test it with a slow commit.** The timestamp is set before the commit, so "everything up to now" can skip a row for good.

**Where it applies:** one source, a few known readers, and reads that repeat the same question.

**Where it breaks down:**

- **CPU is only one price.** It says nothing about separate hardware, on-call work or licences.
- **Ad hoc questions** have no `Q` to price: a copy for them is bought for flexibility.
- **Costs that grow with history** need the formula again at next year's size.
- **When the limit is something else,** such as locks, network or memory, count that instead of CPU-seconds.

**Tried on:** The ADRs of my realtime messaging platform (003, 011 and 022), reviewed with Claude on 2026-12-28. A review on paper; nothing was run. It pointed to two places where an event might be lost between the write and Kafka, and that added the question "if an update never arrives, who notices?". Whether other ADRs already cover them was not checked.

## Lectures

- [Chapter 4: what a copy costs](docs/pdf/ch4-what-a-copy-costs.pdf): the accepted design, the price list of a copy, the break-even between two copies, and how a copy loses data. It now includes the walkthrough, pictures of the indexes and the view, and the DuckDB shell. The PDF is a record of the interactive page.

## If I came back

- `data/raw/` is git-ignored; `make fetch-data` restores it.
- `make load-history` rebuilds the table from `data/raw/`.
- Next: `make design-windows` on another day, now with the 2-minute refresh. Open: limiting the analyst's connection (ADR-001, trigger 3), and why the first minutes after a restart are slow.
- To move to other months, edit the URLs in `ingest/sources.json` and run `docker compose run --rm -e PIN=1 tools python -I ingest/fetch.py`.

## References

### Readings

- Manos Athanassoulis et al. "Designing Access Methods: The RUM Conjecture." *EDBT 2016*. <https://doi.org/10.5441/002/edbt.2016.42>
- Hironobu Suzuki. *The Internals of PostgreSQL*, selected chapters. <https://www.interdb.jp/pg/>
- Siying Dong, Andrew Kryczka, Yanqin Jin, Michael Stumm. "Evolution of Development Priorities in Key-value Stores Serving Large-scale Applications: The RocksDB Experience." *FAST '21*. <https://www.usenix.org/conference/fast21/presentation/dong>
- Daniel J. Abadi, Samuel R. Madden, Nabil Hachem. "Column-Stores vs. Row-Stores: How Different Are They Really?" *SIGMOD '08*. <https://doi.org/10.1145/1376616.1376712>
- Stavros Harizopoulos, Daniel J. Abadi, Samuel Madden, Michael Stonebraker. "OLTP Through the Looking Glass, and What We Found There." *SIGMOD '08*. <https://doi.org/10.1145/1376616.1376713>

### Other sources

- Martin Kleppmann, Chris Riccomini. *Designing Data-Intensive Applications*, 2nd ed. O'Reilly. Ch. 4.
- NYC TLC, trip record data: <https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page>; yellow trips data dictionary, 2026-11-05: <https://www.nyc.gov/assets/tlc/downloads/pdf/data_dictionary_trip_records_yellow.pdf>
- NYC.gov, terms of use: <https://www.nyc.gov/main/terms-of-use>
- PostgreSQL: [WAL settings](https://www.postgresql.org/docs/current/runtime-config-wal.html), [`fillfactor`](https://www.postgresql.org/docs/current/sql-createtable.html), [`COPY … FREEZE`](https://www.postgresql.org/docs/current/sql-copy.html), [`pg_stat_statements`](https://www.postgresql.org/docs/current/pgstatstatements.html), [table statistics](https://www.postgresql.org/docs/current/monitoring-stats.html)

## Changelog

- **2026-12-29**: Finding: a slow first run in DuckDB. Step 7 and the PDF say to run the analyst's question twice.
- **2026-12-29**: The HTML page is removed; the lecture is a PDF snapshot, now with the walkthrough, pictures of the indexes and the view, and the DuckDB shell.
- **2026-12-29**: `make lecture-pdf` removed; the committed PDFs stay.
- **2026-12-29**: "Start here" at the top; working agreement below "Run it".
- **2026-12-29**: Chapter 4 lecture, HTML and PDF; `make lecture-pdf`; `WALKTHROUGH.md`.
- **2026-12-29**: ADR-001 accepted: refresh every 2 minutes, revised triggers; the slow start after a restart as a finding.
- **2026-12-29**: README to the lab template; `docs/method.md`, findings index, Readings; scripts and targets named for what they measure.
- **2026-12-29**: Session 2 on the chosen design; `work_mem` tested; ADR-001 updated (5e8cb75, dcaebbd).
- **2026-12-28**: Pickup index for Q2; ADR-001 proposed; "What transfers" drafted (698f809, 9ff0805).
- **2026-12-28**: Brief 02, part B: the view, the Parquet copy and their break-even (55872d3).
- **2026-12-28**: Brief 02, part A: paced readers, no parallel query, dispatcher index; targets (fadb9a3).
- **2026-12-28**: The reader effect; load check moved after the preparation (d56baf9).
- **2026-12-28**: Baseline session 1; two of five windows invalid (02bcaad).
- **2026-12-28**: `core.trips`, loader, replayer and baseline harness; brief 01b (2089f14).
- **2026-12-28**: Loading rules and measurement windows decided (d34eb48).
- **2026-12-28**: Created: Postgres and tools containers, six pinned months of trips, `PROFILE.md` (59b4dda).
