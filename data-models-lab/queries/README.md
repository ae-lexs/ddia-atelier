# queries/

The questions of the chapter 3 experiment, written by hand against each model. One folder per store, one file per question, and the same number in every folder:

| # | Question | Postgres (`sql/`) | MongoDB (`mongo/`) | Neo4j (`cypher/`) |
|---|---|---|---|---|
| 1 | One artwork, everything about it | [`q1_one_artwork.sql`](sql/q1_one_artwork.sql); [`q1c_jsonb_read_model.sql`](sql/q1c_jsonb_read_model.sql) (the same document as m1, from `core.artwork_doc`) | [`m1_one_artwork.js`](mongo/m1_one_artwork.js) | [`c1_one_artwork.cypher`](cypher/c1_one_artwork.cypher) |
| 2 | Artworks that share a donor | [`q2_same_donor.sql`](sql/q2_same_donor.sql) | [`m2_same_donor.js`](mongo/m2_same_donor.js) | [`c2_same_donor.cypher`](cypher/c2_same_donor.cypher) |
| 3 | Two hops through shared artists or donors | [`q3_two_hops.sql`](sql/q3_two_hops.sql) (declarative), [`q3_two_hops_local.sql`](sql/q3_two_hops_local.sql) (hand-planned) | [`m3_two_hops.js`](mongo/m3_two_hops.js) (both, as (a) and (b)) | [`c3_two_hops.cypher`](cypher/c3_two_hops.cypher) |
| 3, depth | New works at k = 1, 2, 3 hops | [`q3_depth_sweep.sql`](sql/q3_depth_sweep.sql) | not written (BRIEF-04 asks for SQL and Cypher only) | [`c3_depth_sweep.cypher`](cypher/c3_depth_sweep.cypher) |
| 4 | Works per period (and per culture) | [`q4_per_period.sql`](sql/q4_per_period.sql) | [`m4_per_period.js`](mongo/m4_per_period.js) | [`c4_per_period.cypher`](cypher/c4_per_period.cypher) |
| 5 | A provenance chain (phase 2: 0 rows today) | [`q5_provenance.sql`](sql/q5_provenance.sql) | [`m5_provenance.js`](mongo/m5_provenance.js) | [`c5_provenance.cypher`](cypher/c5_provenance.cypher) |
| 6 | One fact changed: a rename and an identity merge, reverted | [`q6_rename_party.sql`](sql/q6_rename_party.sql); [`q6c_rename_with_doc.sql`](sql/q6c_rename_with_doc.sql) (the rename with every `core.artwork_doc` copy, one transaction) | [`m6_rename_party.js`](mongo/m6_rename_party.js) | [`c6_rename_party.cypher`](cypher/c6_rename_party.cypher) |

q1c and q6c are the absorption test of [ADR-001](../adr/ADR-001-data-model-selection.md) §6. They read `core.artwork_doc` (migration 005), so run `make doc-load` after `make migrate` and before `make results-all`; on an empty table q1c returns no document and its check fails.

Every file starts with the same header: the question, its anchor (object 45434, the Havemeyer Great Wave), the decisions it makes, an empty **PREDICTIONS** block to fill in before running, and a **RESULT** block. The queries and predictions are part of the experiment, and Alexis writes them.

## Running one

```sh
make query        FILE=queries/sql/q1_one_artwork.sql
make mongo-query  FILE=queries/mongo/m1_one_artwork.js
make cypher-query FILE=queries/cypher/c1_one_artwork.cypher
```

Each runs the file in its database container and stops at the first error. A Mongo script also measures itself (1 cold and 10 warm passes, one `RESULT` line each); that output is a quick look, not the protocol.

## Measuring all of them

`make results-all` runs every file in all three stores under one protocol and writes [`RESULTS-all.md`](RESULTS-all.md): see the lab README, "Results across models". [`RESULTS-postgres.md`](RESULTS-postgres.md) and [`RESULTS-mongo.md`](RESULTS-mongo.md) are archived session 3 reports, superseded.

## References

- PostgreSQL, `psql`: <https://www.postgresql.org/docs/current/app-psql.html>
- MongoDB, `mongosh --file`: <https://www.mongodb.com/docs/mongodb-shell/write-scripts/>
- Neo4j, `cypher-shell`: <https://neo4j.com/docs/operations-manual/current/tools/cypher-shell/>

## Changelog

- **2026-12-25**: q1c and q6c, the JSONB read model's read and write (the absorption test).
- **2026-12-25**: SQL files moved into `sql/`, next to `mongo/` and `cypher/`; the Postgres side of m6 moved from `mongo/m6_rename_party.sql` to `sql/q6_rename_party.sql`. The README lists all six questions in all three stores.
- **2026-12-25**: First version, the five SQL questions.
