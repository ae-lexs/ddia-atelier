# Brief 04: the graph model (Neo4j), and one measurement protocol for all three stores

## Context

Session 4 of the chapter 3 lab, in `ddia-atelier/data-models-lab/`. Postgres and Mongo are loaded and measured. This session builds the **same facts as a property graph**, following `docs/GRAPH-DESIGN.md`, and runs the same questions. It then **re-measures all three stores under one protocol**, so the README comparison is fair.

**Implement `docs/GRAPH-DESIGN.md` as written.** If the data contradicts it, stop and report. Don't redesign. Leave every PREDICTIONS block empty.

## 1. Load: `core.*` → Neo4j Community (the container already exists)

- Source of truth is `core.*` in Postgres, as for Mongo. Use the same title split as the Mongo loader (`title_original` only when the title has a `|`).
- Recommended path: export node and relationship CSVs from Postgres, then run `neo4j-admin database import full` into an empty database. Batched `UNWIND` through the driver is acceptable if import doesn't work. Record which one you used, and why.
- **Create constraints and indexes after the load:**
  - a uniqueness constraint on each label's key (`artwork_id`, `constituent_id`, `party_id`, `place_id`, `term_id`);
  - an index on `(:Artwork {source_id, source_object_id})`;
  - an index on `:Artwork(period)` and on `:Artwork(begin_year)`;
  - an index on `:Party(party_kind)`.
- Add the `:Anonymous` label to every constituent with `is_anonymous = true`.
- `make neo4j-load` must rebuild everything from a clean state.
- **Expected counts (stop if any differ):**

| | Count | Source |
|---|---|---|
| `:Artwork` | 504,013 | `core.artwork` |
| `:Constituent` | 63,076 | `core.constituent` |
| `:Anonymous` | 245 | anonymous constituents |
| `:Party` | 17,932 | `core.party` |
| `:Place` | 7,491 | `core.place` |
| `:Term` | 1,910 | `core.term` |
| `MADE_BY` | 479,648 | `core.artwork_constituent` |
| `ACQUIRED_FROM` | 551,308 | `core.artwork_acquisition` |
| `LOCATED` | 98,387 | `core.artwork_place` |
| `TAGGED` | 911,962 | `core.artwork_term` |
| `WITHIN` | places with a parent | `core.place` |

## 2. Queries → `queries/cypher/`, one file per question

Use the same header format as the SQL and JS files, with the PREDICTIONS block empty. Run with `cypher-shell`, and add `make cypher-query FILE=...`.

- **c1_one_artwork.cypher:** the anchor (`met` / `45434`), with its constituents (role on the relationship), terms, acquisition and place paths, as one map using `collect()` per relationship type. Also include a naive version that pattern-matches all relationship types in one `MATCH`, and report its row count (the Q1a fan-out).
- **c2_same_donor.cypher:** works sharing a party with the anchor, counted per party, with `party_kind IN ['person','collection']`. **Must equal 2,285 and 2,209.**
- **c3_two_hops.cypher:** works within two hops through `MADE_BY` or `ACQUIRED_FROM`, excluding `:Anonymous` constituents and funds. Write it as patterns, not procedures. **Must equal hop 1 = 2,689 and hop 2 = 18,739.** Stop if it doesn't.
- **c3_depth_sweep.cypher, plus `queries/q3_depth_sweep.sql`:** count the new works reached at k = 1, 2 and 3, in Cypher, and in SQL by extending the local frontier with one more entity/artwork CTE pair. The k = 1 and k = 2 counts must match the numbers above. The k = 3 counts must match each other.
- **c4_per_period.cypher:** coverage, the top 30 periods, the Edo variants and the by-century count. Must match Q4 (91,589 / 1,933 / 71 / 96).
- **c5_provenance.cypher:** returns 0, as in the other stores.
- **c6_rename_party.cypher:** rename "Mrs. H. O. Havemeyer" to "Louisine Waldron Havemeyer", then do the smart merge exactly as m6 (b) did, then revert. Report the nodes and relationships changed, and the time.

## 3. One measurement protocol, all three stores

Re-measure **every** query in Postgres (`queries/*.sql`), Mongo (`queries/mongo/*.js`) and Neo4j (`queries/cypher/*`) the same way:

- Restart the database container, then do 1 cold run, then 10 warm runs.
- Report the cold time, the warm median, the warm p95 and the warm max. Report the server-side time: `EXPLAIN ANALYZE` execution time for Postgres, `executionTimeMillis` for Mongo, and the `PROFILE` total time for Neo4j. If a store can't report a server-side time, use client wall time and label it as such.
- **Work examined:** rows (Postgres), docs and keys examined (Mongo), db hits (Neo4j).
- **Lines of query code,** excluding headers and comments.
- `make results-all` reruns everything and writes `queries/RESULTS-all.md`.
- Same machine, nothing else running, and container memory limits recorded.

## 4. Report → `GRAPH.md`, plus the README table

- `GRAPH.md`: load method and time, node and relationship counts, store size on disk, and the c6 result.
- **Update section 5 (Measured results) of `docs/GRAPH-DESIGN.md`** with the Neo4j numbers.
- **Update section 5 of `RELATIONAL-DESIGN.md` and `DOCUMENT-DESIGN.md`** to the new protocol's numbers. Keep the old single-run numbers in their Revisions sections, labeled as superseded.
- **Lab README: add a "Results across models" table.** One row per question (Q1, Q2, Q3 declarative, Q3 hand-planned, Q3 depth k = 3, Q4, rename, merge), with columns for each store's warm median and p95, work examined, and lines of code. Link each row to its query files.
- `docs/README.md`: add the graph column to "The three models compared".

## Done when
- `make neo4j-load && make results-all` reproduces every number from a clean state.
- Every count check matches across all three stores.
- Committed to `main` and pushed.

## Out of scope
Chicago data (phase 2), schema changes in Postgres or Mongo, and Neo4j Enterprise features.
