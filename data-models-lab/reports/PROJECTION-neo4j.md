# The graph model: load, counts, and what it measured

Session 4 of the lab ([`docs/briefs/BRIEF-04-neo4j.md`](../docs/briefs/BRIEF-04-neo4j.md)), following [`docs/GRAPH-DESIGN.md`](../docs/GRAPH-DESIGN.md). The query numbers for all three stores, under one protocol, are in [`queries/RESULTS-all.md`](../queries/RESULTS-all.md) (`make results-all`); the lab README has the summary table.

## Load

- **Method:** `neo4j-admin database import full`, the brief's recommended path, and it worked first time. `projection/core_to_neo4j.py export` writes one CSV per label and per relationship type from `core.*` into `data/neo4j-import/` (git-ignored, 325 MiB), with the importer's typed headers (`:ID(Artwork)`, `begin_year:int`, `:START_ID(Artwork)` …). `projection/core_to_neo4j.sh` stops the server, imports into the default database with `--overwrite-destination`, starts it again, then `core_to_neo4j.py finish` creates the constraints and indexes and checks every count against `core.*`.
- **Clean state:** the Neo4j volume was removed and `make project-neo4j && make results-all` run from it: same counts, 44 of 44 query checks matching.
- **Times** (the last clean-state run): import 24 s from stopping the server to its end (the importer itself reports `IMPORT DONE in 20s 58ms`; an earlier run took 11.2 s, so the importer's time varies with the machine); constraints and indexes 3.0 s; the CSV export about 1.5 s.
- **Constraints and indexes:** a uniqueness constraint on `artwork_id`, `constituent_id`, `party_id`, `place_id` and `term_id`; indexes on `:Artwork(source_id, source_object_id)`, `:Artwork(period)`, `:Artwork(begin_year)`, `:Party(party_kind)` and `:Party(name)`. The last is not in the brief: it is a fairness fix, because Postgres finds a party by name through `UNIQUE (name, party_kind)` and Neo4j otherwise scans every `:Party` node (`docs/GRAPH-DESIGN.md` §6).
- **Where the loader had to choose:**
  - Properties are exactly the ones in the design's diagram. A NULL in `core.*` becomes an absent property, because Neo4j doesn't store nulls.
  - `:Anonymous` is set at import, from `core.constituent.is_anonymous`. The diagram has no `is_anonymous` property, so it couldn't be set from one afterwards.
  - `title_original` is the part before the first `|`, only when there is one; `title_display` is the full title (the same split as the Mongo loader).

## Counts

| | Neo4j | `core.*` | Brief |
|---|---|---|---|
| `:Artwork` | 504,013 | 504,013 | 504,013 |
| `:Constituent` | 63,076 | 63,076 | 63,076 |
| `:Anonymous` | 245 | 245 | 245 |
| `:Party` | 17,932 | 17,932 | 17,932 |
| `:Place` | 7,491 | 7,491 | 7,491 |
| `:Term` | 1,910 | 1,910 | 1,910 |
| `MADE_BY` | 479,648 | 479,648 | 479,648 |
| `ACQUIRED_FROM` | 551,308 | 551,308 | 551,308 |
| `LOCATED` | 98,387 | 98,387 | 98,387 |
| `TAGGED` | 911,962 | 911,962 | 911,962 |
| `WITHIN` | 5,382 | 5,382 places with a parent | places with a parent |

594,422 nodes and 2,046,687 relationships in all.

## Size on disk

| Store | Data | Indexes | Other |
|---|---|---|---|
| Neo4j | 540.2 MiB (`/data/databases/neo4j`: store files and indexes together) | (included) | 258 MiB of transaction logs (`/data/transactions/neo4j`) |
| Postgres `core` (12 tables) | 325.1 MiB | 217.0 MiB | |
| Mongo (3 collections) | 631.6 MiB uncompressed, 384.0 MiB on disk | 47.0 MiB | measured after the protocol run, whose 11 merges and reverts each rewrite 2,211 documents; `reports/PROJECTION-mongo.md` has 308.3 MiB from just after a load |

Every store runs with the same memory budget: a 3 GiB container and a 1 GiB database cache. For Neo4j that is a 1 GiB page cache, larger than its 540 MiB store, and a heap fixed at 1 GiB; for Postgres `shared_buffers` 1 GB; for Mongo `--wiredTigerCacheSizeGB 1`. Postgres also reads through the OS page cache inside its limit (`queries/RESULTS-all.md`, "Machine and memory"). Before this budget the page cache was 512 MiB, smaller than the store.

## c6: one fact changed

| Change | Nodes / relationships changed | Warm median / p95 ms (client wall) | db hits |
|---|---|---|---|
| (a) rename "Mrs. H. O. Havemeyer" to "Louisine Waldron Havemeyer" | 1 node, 1 property set | 4.7 / 7.9 | 4 |
| (b) merge "Louisine W. Havemeyer" into the larger party, one statement | 1 node removed, 1 node renamed; 1 relationship created, 1 removed | 7.4 / 11.2 | 24 |

- **One statement, one transaction:** the merge is a single Cypher statement in an auto-commit transaction, so it is atomic, as the Postgres merge is.
- **A relationship can't be repointed.** Its end node is fixed, so moving the smaller party's `ACQUIRED_FROM` means creating a copy on the surviving node and removing the original. The copy carries the removed party's id (`m6_moved_from`) until the revert; that's the role the temporary tables play in the SQL.
- **Before the `:Party(name)` index the db hits were the lookup, not the change:** finding the party by name read all 17,932 `:Party` nodes, 33,724 db hits for the rename and 67,465 for the merge. With the index they are 4 and 24.
- **Reverted:** after the file, "Mrs. H. O. Havemeyer" has 2,210 `ACQUIRED_FROM` relationships and "Louisine W. Havemeyer" 1, with the same `party_id` as before and no marker left, in every one of the 11 runs.

## Things the queries showed

- **c1's naive version, as the brief words it** (every relationship type in one `MATCH`), returns **0 rows**: a comma pattern is all-or-nothing, and the anchor has no place. The analogue of SQL's chain of LEFT JOINs, one `OPTIONAL MATCH` per type, returns the same 6 rows as Q1a. Both are in `q1_one_artwork.cypher`.
- **c3 and the depth sweep** count new works as the size difference of two consecutive frontiers. That holds because a frontier contains the works it was reached from; the k = 1 and k = 2 counts equal 2,689 and 18,739, and k = 3 equals the SQL's 154,197.
- **c5 names a relationship type that doesn't exist** (`OWNED_BY`), because the design has no provenance relationship yet (Q5 is phase 2). It returns 0 rows, and Neo4j warns that the type and the property are unknown.
- **Cold runs in Neo4j cost 0.4–2.5 s** whatever the query, against 32.4 ms for Postgres's cold Q1. The first run after a restart also plans and compiles the query.
- **Instrumented times were not comparable across stores.** The first protocol run timed each store with its own instrument; EXPLAIN ANALYZE's per-node timing put Postgres's declarative Q3 at 2,829 ms, against 2,309 ms uninstrumented. Times now come from one uninstrumented client harness.

## References

- Neo4j Operations Manual, "Import" (`neo4j-admin database import full`): <https://neo4j.com/docs/operations-manual/current/tools/neo4j-admin/neo4j-admin-import/>
- Neo4j Cypher Manual, "Constraints" and "Search-performance indexes": <https://neo4j.com/docs/cypher-manual/current/constraints/>, <https://neo4j.com/docs/cypher-manual/current/indexes/search-performance-indexes/>
- Neo4j Cypher Manual, `PROFILE` and db hits: <https://neo4j.com/docs/cypher-manual/current/planning-and-tuning/>
- Neo4j Python driver, `ResultSummary` (`result_available_after`, `result_consumed_after`, `profile`): <https://neo4j.com/docs/api/python-driver/current/api.html>
- PostgreSQL, `EXPLAIN` (the ANALYZE timing overhead): <https://www.postgresql.org/docs/current/sql-explain.html>

## Changelog

- **2026-12-25**: c6 times and the cold range from the rerun with `core.artwork_doc` present.
- **2026-12-25**: Rerun under the equal memory budget (3 GiB container, 1 GiB cache per store).
- **2026-12-25**: Rerun with timing separate from profiling; `:Party(name)` index added.
- **2026-12-25**: First version. Session 4: the Neo4j load, its counts and size, c6, and the protocol run.
