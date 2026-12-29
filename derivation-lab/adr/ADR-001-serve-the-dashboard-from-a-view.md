# ADR-001: Two indexes on the table, and a materialized view for the dashboard

- **Status:** Proposed. Accepted after baseline session 2.
- **Date:** 2026-12-28
- **Evidence:** [`reports/OPTIONS.md`](../reports/OPTIONS.md), [`reports/READER.md`](../reports/READER.md), [`reports/BASELINE.md`](../reports/BASELINE.md)
- **Environment:** the [README baseline](../README.md#environment-and-baseline), no differences. One session: every number is one run.

## 1. Decision

`core.trips` stays the only source of truth, with three derived structures inside Postgres:

| Reader | Served from | Kept in sync |
|---|---|---|
| Q1, dispatcher | partial index `(pickup_zone) WHERE dropoff_at IS NULL` | inside every write |
| Q2, dashboard | materialized view, refreshed every 4 minutes with `CONCURRENTLY` | on a schedule |
| The view's refresh | BRIN index on `pickup_at` | inside the write; summaries also by `VACUUM` |
| Q3, analyst | the table itself | not needed |

**Move Q3 and Q2 to the Parquet copy with DuckDB when either is true:**

1. **Q3's median passes 5 seconds** in a paced window. It reads the full history and took 2.1 to 3.2 s with about 5½ months. If time grows in line with history, that happens at 9 to 13 months.
2. **The dashboard needs a refresh more often than every 3 minutes.** Below that, the copy costs less CPU (calculated, at 2 reads a minute).

## 2. Problem

Three readers share one table with live writes. With no derived structure and readers at a plausible pace, commit p95 rose from 0.49 to 2.24 ms against a limit of 0.99 ms, and Q1 and Q2 missed their response times by far.

The [targets](../README.md#readers-and-targets) differ per reader, so each was given the cheapest change that meets its own.

## 3. Theoretical grounding

**The RUM conjecture** (Athanassoulis et al.): an access method that bounds two of read, update and memory overhead can't also reduce the third without limit. Each structure here pays in a different place:

- **The partial index** buys reads with update cost. The end of a trip changes a column in its condition, so no such update can be heap-only (HOT): the share went from 45% to 0.
- **BRIN** stays tiny by being imprecise. It works because trips are stored almost in pickup order.
- **The view** buys reads with staleness, and with a refresh that is paid whether or not anyone reads.

**When a copy pays.** Refreshing the view costs about as much as running its query once (2.5 against 2.4 CPU-seconds). So it saves work as soon as it is read more than about once per refresh. The dashboard reads it 8 times.

## 4. Genealogy

- **Materialized views:** Blakeley, Larson and Tompa (1986) maintain a view from the changes alone. Postgres's `REFRESH` recomputes it in full, which is why narrowing its input matters here.
- **BRIN:** Moerkotte's small materialized aggregates (1998) keep a summary per bucket of rows, stored in order, to skip buckets. BRIN keeps one per block range.
- **Columnar copies:** C-Store (2005) argued for storing columns apart for read-mostly work. Parquet with DuckDB is that idea in files.

## 5. Evidence

All at `RATE` 2000 with paced readers. Limits: commit p95 0.99 ms, Q2 1 s, Q3 5 s.

| Design | Commit p95 ms | Q2 median | Q3 median | Dashboard's CPU-s per 10 min |
|---|---|---|---|---|
| No derived structure | **2.24** | **3.04 s** | 2.4 s | – |
| Dispatcher index | 0.64 | **2.35 s** | 2.1 s | – |
| Both indexes (3-minute window) | 0.50 | **1.30 s** | 3.2 s, one run | – |
| Dispatcher index and view, every minute | 0.46 | 0.18 s | 3.2 s | 99 |
| Dispatcher index and Parquet copy, every minute | 0.59 | 0.31 s | 0.44 s | 14 |
| **Chosen: both indexes, view every 4 minutes** | **not run yet** | – | – | 8 to 14, calculated |

Bold times miss their limit.

- **The rule** was fixed before measuring: two indexes and no copy if Q2's median was at most 1 s. It took 1.30 s in the window and 1.15 s idle.
- **The pickup index earns its place through the refresh:** 8.3 to 2.5 CPU-seconds, ranges apart. It holds 0.1 MB and added no visible WAL.
- **At a 5-second target for Q2, the dispatcher index alone would meet every target.** The view exists because of the 1-second target.

## 6. Trade-offs: who pays

| Who | Pays |
|---|---|
| Every trip that ends | 340 B of WAL instead of 311, and no HOT updates |
| The dashboard's users | Answers up to about 4 minutes 10 seconds old, or 4 minutes 40 on a screen that asks every 30 s (calculated; the budget is 5 minutes) |
| Whoever runs it | A schedule, and an alert on the view's age: a refresh that stops raises no error in the dashboard |
| The analyst | Response times that grow with history, until trigger 1 |

A bad refresh repairs itself, because the next one starts again from the table. That, and running nothing outside Postgres, is what the view has over the Parquet copy.

## 7. Alternatives considered

- **Parquet copy with DuckDB.** Meets every target, and is the fastest for Q3. Against the view as first measured it used a seventh of the CPU; with the pickup index and a 4-minute refresh that gap closes. It adds an export, reconciliation, 1,440 files a day at one a minute, and merging, whose cost wasn't measured. Not now; section 1 says when. **Its known trap:** an export "up to now" by timestamp lost a trip for good when a slow transaction committed behind it. Any copy fed by timestamp has this risk. Ours stops at the oldest open transaction.
- **Two indexes, no copy.** The simplest design, and it misses only Q2, by 0.3 s. The scan is now about a quarter of that query; the rest is a sort, which spills to disk at the default `work_mem`, and the grouping. Raising `work_mem` for the dashboard's connection might remove the need for the view. Not measured, because tuning Postgres was outside the brief.
- **Read replica. Not measured.** Its benefit is separate hardware, which one laptop can't show. The query would do the same work there, so a replica might protect the writers, but wouldn't be expected to bring Q2 under 1 second.
- **Turning off parallel query for the readers.** Nothing to keep in sync, but Q1 and Q2 still miss.
- **A change stream (Debezium).** More to run than these budgets need.

## 8. Residual risk

1. **The chosen combination hasn't run as one window.** Session 2 is its first test, also with the non-stop reader. If it misses a target, this ADR changes before it is accepted.
2. **One session, one laptop.** The designs are compared by work done, not by isolation. Flushes here don't reach stable storage, so the slowdown ratios belong to this machine.
3. **Q1 is fresh when it arrives, not on the screen.** Its answer is typically 0.03 s old, but asking every 5 s keeps it on screen past the 5-second target. Asking every 2 s would fix that at 0.005 CPU-seconds a query.
4. **BRIN depends on physical order.** A bulk backfill or a rewrite in another order would make the refresh read the whole table again, silently. Watch the refresh's duration.
5. **A long transaction** delays cleanup of the dead versions that every trip end now leaves.

## References

- Manos Athanassoulis et al., "Designing Access Methods: The RUM Conjecture", *EDBT 2016*. <https://openproceedings.org/2016/conf/edbt/paper-12.pdf>
- José A. Blakeley, Per-Åke Larson, Frank Wm. Tompa, "Efficiently Updating Materialized Views", *SIGMOD 1986*. DOI [10.1145/16894.16861](https://doi.org/10.1145/16894.16861)
- Guido Moerkotte, "Small Materialized Aggregates: A Light Weight Index Structure for Data Warehousing", *VLDB 1998*. <https://madoc.bib.uni-mannheim.de/14129/>
- Mike Stonebraker et al., "C-Store: A Column-oriented DBMS", *VLDB 2005*, 553–564.
- PostgreSQL 19: [BRIN indexes](https://www.postgresql.org/docs/19/brin.html), [`REFRESH MATERIALIZED VIEW`](https://www.postgresql.org/docs/19/sql-refreshmaterializedview.html), [Heap-Only Tuples](https://www.postgresql.org/docs/19/storage-hot.html)

## Changelog

- **2026-12-28**: Proposed. Drafted by Claude; the rule that chose the design is Alexis's.
