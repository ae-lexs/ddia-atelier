# Cross-model consistency: what differs between the three setups

A review of the three models' files, loaders, indexes and measurements, after the graph phase (2026-12-25), looking for differences that aren't part of the model being tested. Each item is either **fixed** (layout and documentation only, no result changed) or **open**. Open items would change a measured number if fixed, so each one waits for a decision and a rerun.

The check that nothing moved: `queries/RESULTS-all.md` was regenerated from the existing protocol logs after the fixes, and every number in it is identical to the previous version. Only file names and links changed.

## Fixed

| # | Inconsistency | Fix |
|---|---|---|
| 1 | The SQL queries sat at the top of `queries/`, while Mongo and Cypher had their own folders. The Postgres side of question 6 lived in `queries/mongo/` and was named `m6_rename_party.sql`. | Moved into `queries/sql/`; the Postgres side of 6 is now `q6_rename_party.sql`, so every store numbers its files q/m/c 1–6. `queries/README.md` maps each question to its three files. |
| 2 | Two measurement harnesses coexisted. Session 3's (`make results-postgres`, `make results-mongo`) took one cold and one warm run with server-side times; `make results-all` uses the shared protocol. | Session 3's harness retired: the targets, `scripts/run-queries.sh`, `tools/lab/results_postgres.py` and `tools/lab/results_mongo.py`. `RESULTS-postgres.md` and `RESULTS-mongo.md` stay, marked as archived and superseded. |
| 3 | Provenance was recorded as undesigned in the graph doc only. The document model doesn't design it either: `m5` reads a placeholder `provenance` array that no document has. | `DOCUMENT-DESIGN.md` §6 says so; `docs/README.md` has a provenance row for all three models. |
| 4 | `docs/README.md` still called the graph method "to come", described §5 as single warm runs, and didn't describe the protocol. | Brought up to date: the stores and their reports, the protocol, the fairness fix, the provenance row. |
| 5 | The lab README's "Run it" had no `make neo4j-load` or `make results-all`; its file table listed the retired harness; the results table had no Q5. | Updated. |
| 6 | The method headings numbered the moves "(0–7)" and "(0–6)" in two docs, and not at all in the document doc. | `DOCUMENT-DESIGN.md` §1 now says "six moves, in order (0–5)". |

## Open (fixing them would change results)

| Question | Options | Evidence | Recommendation | What changes if yes |
|---|---|---|---|---|
| Should Postgres index `artwork.period` and `artwork.begin_year`? | Add both indexes (migration 003), or leave Postgres without them. | Mongo indexes `{period: 1}` and `{date.begin: 1}` ([`ingest/core_to_mongo.py`](../../ingest/core_to_mongo.py)); Neo4j indexes `:Artwork(period)` and `:Artwork(begin_year)` (BRIEF-04); `postgres/migrations/` has no index on either column. | Add them, by the same fairness rule as `:Party(name)`. Q4 aggregates over all Met works, so a scan may still win, and the planner should be the one to decide. | Q4's Postgres numbers, after a rerun. |
| Should the three caches be the same size? | Leave the defaults, or give all three the same memory. | Postgres `shared_buffers` 128 MB, Mongo's WiredTiger cache 3.4 GiB (its default), Neo4j's page cache 512 MiB, which is smaller than its 540 MiB store (`queries/RESULTS-all.md`, "Machine and memory"). | Report the difference now, and decide before any result is read as "store X is faster". | Every warm time, mostly the full scans (Q4, Q5). |
| Should Mongo time the smaller-party merge? | Measure it (rolled back), or keep its cost as a count. | Postgres measures both directions of the merge (16.0 ms keeping the smaller id); Mongo gives only the count, 2,210 documents to rewrite ([`DOCUMENTS.md`](../../DOCUMENTS.md), M6). | Measure it, and revert it by hand like the other Mongo writes (a standalone server has no transaction to roll back). | A new row, Mongo only. |
| Should m3b's client-side set work be timed? | Replay the three finds only (now), or port the edge-set code into the harness. | The replay times m3b's three round trips with their keys already computed (`queries/RESULTS-all.md`, "Time"). | Keep it, as stated, unless the app-side cost becomes the question. | Mongo's Q3 hand-planned time would rise by the client work. |
| Should `make mongo-query` measure like the protocol? | Leave each `.js` file's own passes (explain first, then a timed run), or remove them. | Interactive runs print `RESULT` lines with explain's `executionTimeMillis`; the protocol replays the operations without explain. | Leave them, labelled in `queries/README.md` as a quick look, not the protocol. | Nothing measured; the scripts get shorter. |

## Deliberate differences (not inconsistencies)

- **Mongo's `parties` has no unique index on `(name, party_kind)`.** Postgres's caught the duplicate in m6, and Mongo would have accepted it. That's the finding, so the index is not added (`DOCUMENTS.md`, M6).
- **Mongo has no depth sweep.** BRIEF-04 asks for SQL and Cypher only.
- **Each store loads `core.*` with its own tool** (pymongo inserts; `neo4j-admin database import`). Load times are reported, not compared.

## References

- [`docs/README.md`](../README.md): the fairness rule and the protocol.
- [`queries/RESULTS-all.md`](../../queries/RESULTS-all.md): the numbers, the machine and the caches.
- PostgreSQL, `CREATE INDEX`: <https://www.postgresql.org/docs/current/sql-createindex.html>
- MongoDB, WiredTiger cache size: <https://www.mongodb.com/docs/manual/core/wiredtiger/#memory-use>
- Neo4j Operations Manual, memory configuration: <https://neo4j.com/docs/operations-manual/current/performance/memory-configuration/>

## Changelog

- **2026-12-25**: First version.
