# ADR-001: Two indexes on the table, and a materialized view for the dashboard

- **Status:** Proposed
- **Date:** 2026-12-28
- **Evidence:** [`reports/DESIGN.md`](../reports/DESIGN.md), [`reports/OPTIONS.md`](../reports/OPTIONS.md), [`reports/READER.md`](../reports/READER.md), [`reports/BASELINE.md`](../reports/BASELINE.md)
- **Environment:** the [README baseline](../README.md#environment-and-baseline), no differences. Two sessions on the same night, one run per window.

**The write target is missed in two of session 2's three windows.** With the paced readers, every target is met.

- **An analyst who never stops asking** pushes commit p95 to 3.27 ms (limit 0.99), and only 74% of events are sent in time. This design does nothing for Q3.
- **Right after a restart,** with no reader at all, p95 was 1.87 ms and the replay ran up to 97 s late. It recovered within about 4 minutes.

## 1. Decision

`core.trips` stays the only source of truth, with three derived structures inside Postgres:

| Reader | Served from | Kept in sync |
|---|---|---|
| Q1, dispatcher, asking every 2 s | partial index `(pickup_zone) WHERE dropoff_at IS NULL` | inside every write |
| Q2, dashboard | materialized view, refreshed every 4 minutes with `CONCURRENTLY` | on a schedule |
| The view's refresh | BRIN index on `pickup_at` | inside the write; summaries also by `VACUUM` |
| Q3, analyst | the table itself | not needed |

**Move Q3 and Q2 to the Parquet copy with DuckDB when any of these is true:**

1. **Q3's median passes 5 seconds** in a paced window. It reads the full history and took 2.1 to 3.2 s (window medians) with about 5½ months. Growing in line with history, it gets there at 9 to 13 months.
2. **The dashboard needs a refresh more often than every 3 minutes.** Below that, the copy costs less CPU (calculated, at 2 reads a minute).
3. **Commit p95 passes 0.99 ms because Q3 runs often.** While Q3 runs, commits have a p95 of 3.5 to 4.1 ms. At one every 5 minutes, the total doesn't show it.

## 2. Problem

Three readers share one table with live writes. With no derived structure and paced readers, commit p95 rose from 0.49 to 2.24 ms against a limit of 0.99 ms, and Q1 and Q2 missed their response times.

The [targets](../README.md#readers-and-targets) differ per reader, so each got the cheapest change that meets its own.

## 3. Theoretical grounding

**The RUM conjecture** (Athanassoulis et al.): an access method that bounds two of read, update and memory overhead can't also reduce the third without limit. Each structure pays in a different place:

- **The partial index** buys reads with update cost. The end of a trip changes a column in its condition, so no such update can be heap-only (HOT): the share went from 45% to 0.
- **BRIN** stays tiny by being imprecise. It works because trips are stored almost in pickup order.
- **The view** buys reads with staleness, and with a refresh that is paid whether or not anyone reads.

**When a copy pays.** Refreshing the view costs about as much as running its query once (2.5 against 2.4 CPU-seconds, session 1). So it saves work once it is read more than about once per refresh. The dashboard reads it 8 times.

## 4. Genealogy

- **Materialized views:** Blakeley, Larson and Tompa (1986) maintain a view from the changes alone. Postgres's `REFRESH` recomputes it in full, so its input matters.
- **BRIN:** Moerkotte's small materialized aggregates (1998) keep a summary per bucket of rows, to skip buckets. BRIN keeps one per block range.
- **Columnar copies:** C-Store (2005) stores columns apart for read-mostly work. Parquet with DuckDB is that idea in files.

## 5. Evidence

All at `RATE` 2000 with paced readers. Limits: commit p95 0.99 ms, Q2 1 s, Q3 5 s. **Bold** misses its limit.

| Design | Commit p95 ms | Q2 median | Q3 median | Dashboard's CPU-s per 10 min |
|---|---|---|---|---|
| No derived structure | **2.24** | **3.04 s** | 2.4 s | – |
| Dispatcher index | 0.64 | **2.35 s** | 2.1 s | – |
| Both indexes (3-minute window) | 0.50 | **1.30 s** | 3.2 s, one run | – |
| Both indexes, `work_mem` 512 MB (3-minute window) | 0.38 | **1.50 s** | – | – |
| Dispatcher index and Parquet copy, every minute | 0.59 | 0.31 s | 0.44 s | 10 to 14 |
| Dispatcher index and view, every minute | 0.46 | 0.18 s | 3.2 s | 99 |
| **Chosen: both indexes, view every 4 minutes** (session 2) | 0.65 | 0.11 s | 3.0 s | 7 to 8, calculated |

**Ranges over both sessions.** Session 1's window with the view had no pickup index and refreshed every minute; its other two had only the primary key.

| | Session 1 to session 2 |
|---|---|
| Paced: commit p95; Q2; Q3 | 0.46 to 0.65 ms; 0.11 to 0.18 s; 3.0 to 3.2 s |
| Refresh with the pickup index, idle | 2.1 to 2.5 CPU-seconds |
| Non-stop reader: commit p95 | **3.19 to 3.27 ms** |
| No reader: commit p95 | 0.49 to **1.87 ms** (after a restart) |

- **The rules** were fixed before measuring: no copy if Q2's median was at most 1 s with two indexes, then at most 0.9 s with more `work_mem`. Neither was met.
- **The pickup index earns its place through the refresh:** 8.3 to 2.5 CPU-seconds in session 1, ranges apart. It holds 0.1 MB, with no visible cost to the writers.
- **At a 5-second target for Q2, the dispatcher index alone would meet every target.**

## 6. Trade-offs: who pays

| Who | Pays |
|---|---|
| Every trip that ends | 340 B of WAL instead of 311, and no HOT updates |
| The dashboard's users | Answers up to 3 minutes 33 seconds old on arrival in session 2. The worst possible is about 4 minutes 40, on a screen that asks every 30 s (calculated; the budget is 5 minutes) |
| Whoever runs it | A schedule, and an alert on the view's age: a refresh that stops raises no error in the dashboard |
| The analyst | Response times that grow with history, until trigger 1 |

A bad refresh is repaired by the next one. That, and running nothing outside Postgres, is the view's advantage over the Parquet copy.

## 7. Alternatives considered

- **Parquet copy with DuckDB.** Meets every target, and is the fastest for Q3. Against the view as first measured it used a seventh of the CPU; the pickup index and a 4-minute refresh closed that gap. It adds an export, reconciliation, and 1,440 files a day to merge, at a cost not measured. Section 1 says when to move. **Its known trap:** an export "up to now" by timestamp lost a trip for good when a slow transaction committed behind it. Any copy fed by timestamp has this risk. Ours stops at the oldest open transaction.
- **Two indexes, no copy.** Misses only Q2, and more `work_mem` on the dashboard's connection didn't fix it. At 512 MB, Q2 groups in memory (about 92 MB per connection) for half the CPU, but without parallel workers: 0.93 to 0.97 s idle, 1.50 s under traffic. Postgres overestimates the groups sixteenfold, so statistics on the hour might help. Not tested.
- **Read replica. Not measured.** Its benefit is separate hardware, which one laptop can't show. It might protect the writers, but the query would do the same work, so Q2 wouldn't be expected to get under 1 second.
- **Turning off parallel query for the readers.** Nothing to keep in sync, but Q1 and Q2 still miss.
- **A change stream (Debezium).** More to run than these budgets need.

## 8. Residual risk

1. **The analyst is only paced, not limited.** Nothing stops someone from asking Q3 without a pause.
2. **Restarts.** The slow start came with many small disk reads and slow WAL flushes. The cause isn't proven, seen once.
3. **One laptop, one night.** The designs are compared by work done, not by isolation. Flushes here don't reach stable storage, so the slowdown ratios belong to this machine.
4. **BRIN depends on physical order.** A backfill or a rewrite in another order could silently make the refresh read the whole table again. Watch the refresh's duration.

## References

- Manos Athanassoulis et al., "Designing Access Methods: The RUM Conjecture", *EDBT 2016*. <https://openproceedings.org/2016/conf/edbt/paper-12.pdf>
- José A. Blakeley, Per-Åke Larson, Frank Wm. Tompa, "Efficiently Updating Materialized Views", *SIGMOD 1986*. DOI [10.1145/16894.16861](https://doi.org/10.1145/16894.16861)
- Guido Moerkotte, "Small Materialized Aggregates: A Light Weight Index Structure for Data Warehousing", *VLDB 1998*. <https://madoc.bib.uni-mannheim.de/14129/>
- Mike Stonebraker et al., "C-Store: A Column-oriented DBMS", *VLDB 2005*, 553–564.
- PostgreSQL 19: [BRIN indexes](https://www.postgresql.org/docs/19/brin.html), [`REFRESH MATERIALIZED VIEW`](https://www.postgresql.org/docs/19/sql-refreshmaterializedview.html), [Heap-Only Tuples](https://www.postgresql.org/docs/19/storage-hot.html)

## Changelog

- **2026-12-29**: Session 2: ranges, two missed windows, trigger 3; `work_mem` tested; Q1 asked every 2 s.
- **2026-12-28**: Proposed. Drafted by Claude; the rules that chose the design are Alexis's.
