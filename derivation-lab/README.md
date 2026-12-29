# derivation-lab

**Question:** one Postgres table is the source of truth, and several readers need it in different shapes. For a given read target and freshness budget, which derived copy earns its place: an index, a materialized view or a columnar copy? Who pays for it, and when? Companion to *Designing Data-Intensive Applications* (2nd ed.), chapter 4 (Storage and Retrieval).

**Primary source:** Manos Athanassoulis et al., "Designing Access Methods: The RUM Conjecture", *EDBT 2016*.

## Status

Six months of trips are downloaded and profiled: [`reports/PROFILE.md`](reports/PROFILE.md). Baseline session 1 has run: [`reports/BASELINE.md`](reports/BASELINE.md). Two of its five windows are invalid (`RATE` 2000 and 4000 at fillfactor 100). The slowdown one reader causes was investigated: [`reports/READER.md`](reports/READER.md). Brief 02 is measured: [`reports/OPTIONS.md`](reports/OPTIONS.md). [ADR-001](adr/ADR-001-serve-the-dashboard-from-a-view.md) is proposed. Session 2 ran on its design: [`reports/DESIGN.md`](reports/DESIGN.md). Every target is met with paced readers; the write target is missed with a non-stop reader and right after a restart.

## Working agreement

| Artifact | Written by |
|---|---|
| The lab's concept (data derivation) and the first budgets, seconds and minutes | Alexis |
| Dataset, lab shape and the three derived copies | proposed by Claude, accepted by Alexis |
| Brief 01 | Claude |
| The write target and the analyst's 1 hour | proposed by Claude, accepted by Alexis on 2026-12-28 |
| The other targets: the three response times, and 5 seconds and 5 minutes of staleness | proposed by Claude, accepted by Alexis after part A of brief 02 |
| Brief 02 | carried over by Alexis; who drafted it is not recorded |
| Brief 01b (addendum) | carried over by Alexis; who drafted it is not recorded |
| Loading rules and measurement windows (Data, Method) | proposed by Claude, accepted by Alexis with conditions |
| Schema, queries, loader, replayer, measurement harness, `PROFILE.md`, this README | Claude |
| The rule that chose between two indexes and the view | Alexis; the margins for "too close to call" are Claude's |
| ADR-001 (draft) and "What transfers" (draft) | Claude, from Alexis's outline |
| Predictions ([`docs/predictions.md`](docs/predictions.md)) | Alexis, after discussing the mechanism with Claude |

## Concepts and readings

[`docs/UPDATE-PATH.md`](docs/UPDATE-PATH.md): when an update has to touch the indexes, and who pays for it.

## Readers and targets

| Query | Reader | Answer within | Can be stale by |
|---|---|---|---|
| Q1: trips in progress now, by pickup zone | dispatcher | 100 ms | 5 seconds, counted on the screen, asked every 2 s |
| Q2: trips, revenue and average duration by pickup hour and zone, last 30 replayed days | operations dashboard | 1 second | 5 minutes |
| Q3: tipping by month over the full history, filtered on fields nobody would index | analyst | 5 seconds | 1 hour |

**Writes, with readers on:** the replay stays on schedule, and p95 commit time is at most twice its no-reader value.

Who set which target is in the working agreement.

## Method

Reads follow [protocol v1](../docs/measurement-protocol.md), profile A; the replay is open loop, profile B.

- **`RATE` compresses time.** It is a multiple of real time: it raises the write rate, but not the number of trips in progress.
- **Freshness is in wall-clock seconds,** never in replayed time. For Q1, the number of events the answer is behind is reported too.
- **Deviation from profile B, windows:** every rate is measured over a window that starts at the same October timestamp, with the trips already in progress at that moment seeded first. A window lasts at least 10 wall-clock minutes, so it includes a checkpoint (`checkpoint_timeout` is 5 min).
- **Deferred cost** is autovacuum's work during the window plus a manual `VACUUM (VERBOSE)` after it: time and WAL for both, and their sum. Autovacuum stays at its defaults.
- **What triggers autovacuum here is inserted rows,** not dead rows or analyze. The insert threshold scales with the part of the table that isn't frozen, and the history is loaded frozen, so a few thousand new trips are enough. Each window records the scores (`pg_stat_autovacuum_scores`).
- **Fillfactor 47 applies to live trips only.** The table is altered after the history is loaded at 100 and before seeding, so the history keeps its size. A lower fillfactor also makes Postgres prune a page earlier, not only leave room on it; the comparison measures the two together.
- **"More efficient", for the dashboard's two copies** (Claude's definition, written on 2026-12-28 before the windows): fewer CPU-seconds, server and client together, to keep the copy up to date for 10 minutes and answer the dashboard's 20 reads. For the Parquet copy that includes the index its export needs. If the ranges overlap, neither is more efficient. Commit times, WAL and bytes held are reported beside it, not mixed in.
- **The Parquet copy's index is BRIN on `written_at`.** Three candidates were tried in short windows that aren't results. It held 0.1 MB and wrote 365 B of WAL per trip end; a B-tree on the finished trips (128 MB) or on those finished since the copy was built (2 MB) both wrote 424 B; with the dispatcher index alone it is 340 B. It relies on new row versions landing near each other in the table.
- **Choosing between two indexes and the view** (rule set by Alexis; the margins are Claude's, written on 2026-12-28 before the windows): two indexes and no copy if Q2's median is at most 1 s and commit p95 at most 0.99 ms. It is too close to call if either is within 10% of its limit, or if Q2's median in the window and idle fall on different sides of 1 s.
- **More `work_mem` for the dashboard** (rule set by Alexis on 2026-12-28): no copy if Q2's median is at most 0.9 s, idle and in a 3-minute window, and commit p95 is within its limit.
- **Staleness on the screen** is an answer's age on arrival plus the time until the next question. The paced reader asked Q1 every 5 s until session 2, and every 2 s in it.
- **DuckDB uses 3 threads,** as many processes as a Postgres scan gets here.
- **Q3 reports buffers hit and read:** the table is close to the container's memory limit and may be partly cached.
- **Every replay is checked:** rows, finished trips and total fare must equal the source's. One full replay of October does the same for the month.
- **Replayer:** a fixed number of connections (`WORKERS`), one statement per commit. A trip's `INSERT` and `UPDATE` use the same connection, in order. Late events are sent late, never dropped, and the lag is reported. Windows use 4. The highest sustained rate describes this setup with 4 connections, not Postgres's own limit.
- **Sustained** means the last event finished within 5 s of its schedule and the median lag in the last minute was at most 1 s.
- **Offered load follows the city's day.** A window at `RATE=1000` covers 7 replayed days, so its write rate rises and falls 7 times.
- **WAL per statement** comes from `pg_stat_statements`, commit records excluded; WAL per trip counts everything written during the window.
- **History is loaded with `COPY … FREEZE`,** so VACUUM skips its pages. Otherwise VACUUM would list the few free bytes at the end of each history page, and October's inserts would go there instead of to new pages.
- **Quiet machine:** a window is invalid if the 1-minute load at its start is over 2 in the Docker VM or over 4 on the host, if anything but the lab used more than 0.5 cores of the VM on average, if another container was running, or if the host slept. The load is checked after the replayer has prepared its events, just before the clock starts; until 2026-12-28 it was checked before, the preparation raised it, and two windows are invalid for it. The load at the end is recorded but includes the window's own work.
- **Commits are as durable as Docker Desktop's virtual disk.** Whether its `fsync` reaches the physical disk is not checked, so commit latency compares windows, not machines.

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

`wal_level=logical` is set before any measurement because it changes the WAL volume the baseline is measured in, and a later session reads the change stream.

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

```sh
make up          # Postgres healthy; builds the tools image
make fetch-data  # six months of trips and the zone lookup into data/raw/ (about 400 MB)
make profile     # data/raw/ -> reports/PROFILE.md (about 1 min)
make load-history FILLFACTOR=100   # May to September into core.trips, checked against the source
make replay RATE=1000              # one 10-minute measured window -> results/replay-r1000/
```

| Command | What it does |
|---|---|
| `make down` / `make reset` | Stop, keeping the volume / stop and delete it |
| `make ps`, `make logs`, `make psql` | Services and their health; the Postgres log; a shell in the database |
| `make reset-replay` | Return `core.trips` to its state after `load-history` (`make replay` does it first) |
| `make replay-full RATE=…` | Replay all of October and check it against the source |
| `make calibrate [WORKERS=…]` | Unpaced events for one minute, to choose the rates |
| `make row-sizes` | The size of an in-progress and a finished row, and the fillfactor they imply |
| `make query FILE=queries/… [NOW=…]` | Run one query file in `psql` |
| `make baseline RUN=… SESSION=… RATES="a b c" MIDDLE=b LOWER=…` | One baseline session |
| `make baseline-report RUN=…` | Copy the run to `runs/` and write `reports/BASELINE.md` |
| `make reader-windows RUN=…`, `make reader-report RUN=…` | Two watched windows, without and with a reader, and their report |
| `make part-a RUN=…`, `make part-b RUN=…`, `make pickup-index RUN=… WINDOW=… MINUTES=…`, `make options-report RUN=… COPIES=… PICKUP=…` | Brief 02: part A, part B, two indexes without a copy, and the report on every option |
| `make session-2 RUN=…`, `make design-report RUN=… WORKMEM=…` | Session 2 on ADR-001's design, and its report |
| `make lock` | Re-resolve `tools/uv.lock` |

## Data

| Dataset | Source | Terms | Status |
|---|---|---|---|
| Yellow taxi trip records, 2026-05 to 2026-10, monthly Parquet | [NYC TLC trip record data](https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page) | see below | profiled |
| Taxi zone lookup, CSV | the same page | see below | profiled |

- **Pinned:** [`ingest/sources.json`](ingest/sources.json) holds each file's URL, size, sha256 and download date. `make fetch-data` fails if a published file no longer matches, because the TLC republishes past months.
- **Terms, read on 2026-12-28:** the trip data page names no data license. It says the data was collected by technology providers, was not created by the TLC, and that the TLC "makes no representations as to the accuracy of these data". The [NYC.gov terms of use](https://www.nyc.gov/main/terms-of-use) provide the site's content "as is" and reserve all rights to the City. The files are therefore downloaded, never committed; the repo holds only counts and a few sample rows.

**Loading rules.** May to September are history, October is replayed. Rows are excluded in this order; the evidence is in [`PROFILE.md`](reports/PROFILE.md) §3 and §4.1.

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
├── measure/        # counters, machine load, idle reads, row sizes, the reports
├── scripts/        # one window, one read set, one baseline session, host sleeps
├── reports/        # PROFILE.md, BASELINE.md, READER.md, OPTIONS.md, DESIGN.md
├── runs/           # raw results of the measured windows
├── adr/            # ADR-001
├── docs/           # UPDATE-PATH.md, predictions.md, briefs/
└── data/, logs/, results/   # downloads and scratch output (git-ignored)
```

## Results

- From July on, vendor 1 records its app-dispatched trips twice, and in one week of May it did the same with a doubled total; vendor 7 never records a duration: [`reports/PROFILE.md`](reports/PROFILE.md), §3 and §4.1.

**Baseline, session 1 only** (2026-12-28, one run per window, no ranges yet; [`reports/BASELINE.md`](reports/BASELINE.md)):

- **HOT share of trip-end updates, primary key only:** 45.8% at `RATE` 1000 and 45.4% at 2000 at fillfactor 100, and 99.8% with live trips at 47. The prediction for 100 was near zero; none was made for 47.
- **Fillfactor 100 against 47, both at `RATE` 2000:** 311 against 236 B of WAL per trip end; 148 against 156 B of table growth per trip; 128 against 67 MB of WAL for the deferred work. The window at 100 is a later one from the same day, run with the corrected load check and the 50 ms sampler on.

**What one reader does to the writers** (two windows at `RATE` 2000, fillfactor 100, one run each; [`reports/READER.md`](reports/READER.md)):

- **Commits:** median 0.19 → 0.60 ms and p95 0.49 → 3.19 ms with one connection repeating Q1 to Q3. The replay no longer keeps up: 2.4M of 3.6M events were sent in time.
- **The writers wait on the WAL flush,** their own or another writer's: 69% of samples with the reader, 44% without. Running the statement takes 0.02 ms of a mean 0.73 ms.
- **Disk reads aren't the main cause.** The flush stayed about three times slower after the scans came from memory. In a separate probe, five processes copying memory slowed a plain flush 3 to 4 times with no disk reads at all. So the likely cause is the CPU and memory traffic of the scans, on this virtual machine.
- **The HOT share fell from 45.4% to 31.0%.** Likely because an open query keeps old row versions from being pruned; not tested.

**The price of each change** (brief 02, part A; one session, one run per option; [`reports/OPTIONS.md`](reports/OPTIONS.md)). Readers ask at a plausible pace: Q1 every 5 s, Q2 every 30 s, Q3 every 5 min.

- **No copy:** commit p95 is 2.24 ms against a target of 0.99, and the replay falls behind schedule. Q1 and Q2 miss their response times.
- **No parallel query for the readers:** the replay stays on schedule and commit p95 is 1.02 ms, just over the target. Q1 and Q2 still miss.
- **Dispatcher index:** commit p95 is 0.64 ms and Q1 answers in 32 ms (p95). Every target is met but one: Q2 takes 2.4 s against 1 s.
- **HOT share with the index:** 0 of 1,795,055 updates; the prediction was close to 0%. At fillfactor 47 it is also 0, so the free space no longer helps. WAL per trip end goes from 311 to 340 B at fillfactor 100, and from 236 to 304 B at 47.
- **The dashboard's two copies,** each kept up to date every minute, with the dispatcher index. Both meet every target. Q2 takes 0.18 s from the materialized view and 0.31 s from the Parquet copy with DuckDB.
- **Prediction: the DuckDB copy will be more efficient than the view.** It was, by the definition in Method: 14 CPU-seconds per 10 minutes (13 to 17) against 99 (78 to 108). A refresh costs 7.6 to 10.6 CPU-seconds and an export 0.4 to 0.5. The refresh grows with history: 2.0 CPU-seconds with one month, 7.7 with five.
- **Break-even, calculated:** the view becomes cheaper above about 42 dashboard reads per minute (23 to 52); the dashboard here makes 2.
- **The engine doesn't help when it reads rows:** DuckDB cost as much as Postgres (9 to 10 CPU-seconds, one run per query) when it still had to pull every row out of Postgres. Over the Parquet files, the layout's share and the engine's were not separated.
- **Two indexes and no copy:** with a BRIN index on `pickup_at`, Q2 reads 21% of the table and takes 1.30 s in a 3-minute window and 1.15 s idle, so it still misses 1 s. Commit p95 is 0.50 ms.
- **The same index makes the view's refresh cheaper:** 2.5 CPU-seconds instead of 8.3. Refreshed every 4 minutes, the view then costs about as much CPU as the Parquet copy, or less (8 to 14 against 10 to 14 CPU-seconds per 10 minutes, calculated).
- **At a 5-second target for Q2, the dispatcher index alone meets every target.**
- **Q1's answer is typically 0.03 s old when it arrives;** the worst, 2.9 s, came while the replay ran late. Neither includes the 5 s until the next question.
- **More `work_mem` didn't replace the view:** at 512 MB on the dashboard's connection, about 92 MB in use, Q2's median is 0.93 to 0.97 s idle and 1.50 s in a 3-minute window ([`reports/DESIGN.md`](reports/DESIGN.md)).
- **Session 2, the chosen design:** with paced readers every target is met: commit p95 0.65 ms, Q2 0.11 s, Q1 on the screen at most 3.6 s old. With a non-stop reader commit p95 is 3.27 ms, because it now spends its time on Q3. Without readers, right after a restart, it was 1.87 ms.
- **Flushes here don't reach stable storage** (0.043 ms, against 4.1 ms to force data to the same Mac's drive), so the slowdown ratios are specific to this machine.

## Decisions

- [ADR-001](adr/ADR-001-serve-the-dashboard-from-a-view.md) (proposed): two indexes on the table, a materialized view for the dashboard, and when to move to a columnar copy.

## What transfers

**The portable tool: price a copy before building it.**

1. **Give each reader two numbers:** how fast, and how stale. A looser target can remove the copy altogether.
2. **Try the changes with nothing to keep in sync first:** an index for the reader, an index that narrows the scan, a limit on the reader.
3. **Count reads per refresh.** With `Q` the cost of the query on the source, `r` of a read from the copy and `R` of a refresh, a copy saves work when

   `reads per refresh > R ÷ (Q − r)`

   A full refresh costs about one run of the query, so the answer is often "more than one".
4. **Between two copies, find the break-even.** One is dear to refresh and cheap to read (A), the other the reverse (B). A wins when

   `reads per minute > (A's refresh cost per minute − B's refresh cost per minute) ÷ (B's read − A's read)`

   Refresh cost per minute includes the indexes the refresh needs. **The interval and the refresh's input decide as much as the kind of copy:** here, going from every minute to every 4 took the break-even from 42 reads per minute to 8, and an index that narrows the refresh took it to 2 or fewer (calculated).
5. **Ask what happens to a lost update:** what detects it, and what repairs it. A copy rebuilt in full repairs itself. One fed only with changes doesn't, and needs a reconciliation.
6. **If the copy is fed by timestamp, test it with a slow commit.** The timestamp is set before the commit, so "everything up to now" can skip a row for good.

**Where it applies:** one source, a few known readers, and reads that repeat the same question.

**Where it breaks down:**

- **CPU is only one price.** It says nothing about separate hardware, on-call work or licences.
- **Ad hoc questions** have no `Q` to price: a copy for them is bought for flexibility.
- **Costs that grow with history** need the formula again at next year's size.
- **When the limit is something else,** such as locks, network or memory, count that instead of CPU-seconds.

**Tried on:** The ADRs of my realtime messaging platform (003, 011 and 022), reviewed with Claude on 2026-12-28. A review on paper; nothing was run. It pointed to two places where an event might be lost between the write and Kafka, and that added the question "if an update never arrives, who notices?". Whether other ADRs already cover them was not checked.

## If I came back

- `data/raw/` is git-ignored; `make fetch-data` restores it.
- `make load-history` rebuilds the table from `data/raw/`.
- Next: Alexis reads ADR-001 and accepts it or not. Open: why the first minutes after a restart are slow.
- To move to other months, edit the URLs in `ingest/sources.json` and run `docker compose run --rm -e PIN=1 tools python -I ingest/fetch.py`.

## References

- Martin Kleppmann and Chris Riccomini, *Designing Data-Intensive Applications*, 2nd ed., O'Reilly, chapter 4.
- NYC TLC, trip record data: <https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page>; yellow trips data dictionary, 2026-11-05: <https://www.nyc.gov/assets/tlc/downloads/pdf/data_dictionary_trip_records_yellow.pdf>
- NYC.gov, terms of use: <https://www.nyc.gov/main/terms-of-use>
- PostgreSQL: [WAL settings](https://www.postgresql.org/docs/current/runtime-config-wal.html), [`fillfactor`](https://www.postgresql.org/docs/current/sql-createtable.html), [`COPY … FREEZE`](https://www.postgresql.org/docs/current/sql-copy.html), [`pg_stat_statements`](https://www.postgresql.org/docs/current/pgstatstatements.html), [table statistics](https://www.postgresql.org/docs/current/monitoring-stats.html)

## Changelog

- **2026-12-29**: Session 2 on the chosen design, `work_mem` tested, `DESIGN.md`, ADR-001 updated.
- **2026-12-28**: Pickup index for Q2, `--keep-every`, ADR-001 proposed, "What transfers" drafted; the engine-or-layout claim corrected.
- **2026-12-28**: Brief 02, reduced part B: a materialized view and a Parquet copy for the dashboard, and their break-even.
- **2026-12-28**: Brief 02, part A: paced readers, no parallel query, dispatcher index; read and write targets.
- **2026-12-28**: The reader effect, two windows; the load check moved after the preparation; the analyst's freshness budget is 1 hour.
- **2026-12-28**: Baseline session 1; two of five windows invalid.
- **2026-12-28**: `core.trips`, loader, replayer and baseline harness; brief 01b.
- **2026-12-28**: Loading rules and measurement windows decided.
- **2026-12-28**: Created: Postgres and tools containers, six pinned months of yellow taxi trips, `PROFILE.md`.
