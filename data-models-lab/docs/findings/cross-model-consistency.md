# Cross-model consistency: what differs between the three setups

A review of the three models' files, loaders, indexes and measurements, after the graph phase (2026-12-25), looking for differences that aren't part of the model being tested. Items 1–6 were fixed in layout and documentation only, with no result changed. Items 7–10 changed measured numbers, so they were fixed together and measured once.

For items 1–6, the check that nothing moved: `queries/RESULTS-all.md` was regenerated from the existing protocol logs after the fixes, and every number in it is identical to the previous version. Only file names and links changed.

## Fixed

| # | Inconsistency | Fix |
|---|---|---|
| 1 | The SQL queries sat at the top of `queries/`, while Mongo and Cypher had their own folders. The Postgres side of question 6 lived in `queries/mongo/` and was named `m6_rename_party.sql`. | Moved into `queries/sql/`; the Postgres side of 6 is now `q6_rename_party.sql`, so every store numbers its files q/m/c 1–6. `queries/README.md` maps each question to its three files. |
| 2 | Two measurement harnesses coexisted. Session 3's (`make results-postgres`, `make results-mongo`) took one cold and one warm run with server-side times; `make results-all` uses the shared protocol. | Session 3's harness retired: the targets, `scripts/run-queries.sh`, `tools/lab/results_postgres.py` and `tools/lab/results_mongo.py`. `RESULTS-postgres.md` and `RESULTS-mongo.md` stay, marked as archived and superseded. |
| 3 | Provenance was recorded as undesigned in the graph doc only. The document model doesn't design it either: `m5` reads a placeholder `provenance` array that no document has. | `DOCUMENT-DESIGN.md` §6 says so; `docs/README.md` has a provenance row for all three models. |
| 4 | `docs/README.md` still called the graph method "to come", described §5 as single warm runs, and didn't describe the protocol. | Brought up to date: the stores and their reports, the protocol, the fairness fix, the provenance row. |
| 5 | The lab README's "Run it" had no `make neo4j-load` or `make results-all`; its file table listed the retired harness; the results table had no Q5. | Updated. |
| 6 | The method headings numbered the moves "(0–7)" and "(0–6)" in two docs, and not at all in the document doc. | `DOCUMENT-DESIGN.md` §1 now says "six moves, in order (0–5)". |

## Resolved by the rerun (changes results)

These were open after the first review because fixing them changes measured numbers. All four were fixed together, then measured once (`make results-all`, the numbers in every design doc's §5; the previous ones are in §6, superseded).

| # | Inconsistency | Fix | What it changed |
|---|---|---|---|
| 7 | Mongo and Neo4j indexed `period` and the begin year for Q4; Postgres didn't. | `postgres/migrations/003_fairness_indexes.sql`: `artwork(period)`, `artwork(begin_year)`. The title split becomes migration 004. | Q4b reads 91,589 rows through the period index instead of 504,014; Q4's total work falls from 2,016,052 to 1,603,627 rows, its median from 297.6 to 273.5 ms. The planner doesn't use the begin-year index (Q4d still scans). |
| 8 | The caches differed: Postgres `shared_buffers` 128 MB, Mongo 3.4 GiB, Neo4j 512 MiB (smaller than its 540 MiB store); no container limits. | One budget: a 3 GiB container limit and a 1 GiB database cache for every store; Neo4j's heap fixed at 1 GiB. Postgres also uses the OS page cache inside its limit, a structural difference the budget bounds but can't remove. | Two rankings changed: Q2 (Mongo now second, 5.6 against Neo4j's 8.3 ms) and the larger-party merge (Postgres now first, 1.1 against Neo4j's 10.2 ms). |
| 9 | Mongo's smaller-party merge was counted, not timed. | m6 (b′) timed like Postgres's, and reverted by hand. | 26.6 ms in Mongo against 12.1 in Postgres; in Mongo both directions rewrite about 2,211 documents. |
| 10 | m3b's client work between round trips was not timed. | Timed end to end in the harness's Python replay; the round-trips-only number kept, labelled. | 37.8 ms end to end against 33.6 round trips only: the client work is 4.2 ms. |

## Deliberate differences (not inconsistencies)

- **Mongo's `parties` has no unique index on `(name, party_kind)`.** Postgres's caught the duplicate in m6, and Mongo would have accepted it. That's the finding, so the index is not added (`DOCUMENTS.md`, M6).
- **Mongo has no depth sweep.** BRIEF-04 asks for SQL and Cypher only.
- **Each store loads `core.*` with its own tool** (pymongo inserts; `neo4j-admin database import`). Load times are reported, not compared.

## References

- [`docs/README.md`](../README.md): the fairness rule and the protocol.
- [`queries/RESULTS-all.md`](../../reports/RESULTS-all.md): the numbers, the machine and the caches.
- PostgreSQL, `CREATE INDEX`: <https://www.postgresql.org/docs/current/sql-createindex.html>
- MongoDB, WiredTiger cache size: <https://www.mongodb.com/docs/manual/core/wiredtiger/#memory-use>
- Neo4j Operations Manual, memory configuration: <https://neo4j.com/docs/operations-manual/current/performance/memory-configuration/>

## Changelog

- **2026-12-25**: The four open items fixed and measured (items 7–10).
- **2026-12-25**: First version.
