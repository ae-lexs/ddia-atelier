# queries/

The questions of the chapter 3 experiment, one per model. Claude wrote them (see the lab README, Working agreement). One folder per store, named for the store; one file per question, with the same stem in every folder and the extension for the language:

| # | Question | Postgres (`postgres/`, `.sql`) | MongoDB (`mongo/`, `.js`) | Neo4j (`neo4j/`, `.cypher`) |
|---|---|---|---|---|
| 1 | One artwork, everything about it | [`q1_one_artwork.sql`](postgres/q1_one_artwork.sql); [`q1_jsonb_read_model.sql`](postgres/q1_jsonb_read_model.sql) (the same document as `q1_one_artwork.js`, from `core.artwork_doc`) | [`q1_one_artwork.js`](mongo/q1_one_artwork.js) | [`q1_one_artwork.cypher`](neo4j/q1_one_artwork.cypher) |
| 2 | Artworks that share a donor | [`q2_same_donor.sql`](postgres/q2_same_donor.sql) | [`q2_same_donor.js`](mongo/q2_same_donor.js) | [`q2_same_donor.cypher`](neo4j/q2_same_donor.cypher) |
| 3 | Two hops through shared artists or donors | [`q3_two_hops.sql`](postgres/q3_two_hops.sql) (declarative), [`q3_two_hops_local.sql`](postgres/q3_two_hops_local.sql) (hand-planned) | [`q3_two_hops.js`](mongo/q3_two_hops.js) (both, as (a) and (b)) | [`q3_two_hops.cypher`](neo4j/q3_two_hops.cypher) |
| 3, depth | New works at k = 1, 2, 3 hops | [`q3_depth_sweep.sql`](postgres/q3_depth_sweep.sql) | not written (BRIEF-04 asks for SQL and Cypher only) | [`q3_depth_sweep.cypher`](neo4j/q3_depth_sweep.cypher) |
| 4 | Works per period (and per culture) | [`q4_per_period.sql`](postgres/q4_per_period.sql) | [`q4_per_period.js`](mongo/q4_per_period.js) | [`q4_per_period.cypher`](neo4j/q4_per_period.cypher) |
| 5 | A provenance chain (phase 2: 0 rows today) | [`q5_provenance.sql`](postgres/q5_provenance.sql) | [`q5_provenance.js`](mongo/q5_provenance.js) | [`q5_provenance.cypher`](neo4j/q5_provenance.cypher) |
| 6 | One fact changed: a rename and an identity merge, reverted | [`q6_rename_party.sql`](postgres/q6_rename_party.sql); [`q6_rename_with_doc.sql`](postgres/q6_rename_with_doc.sql) (the rename with every `core.artwork_doc` copy, one transaction) | [`q6_rename_party.js`](mongo/q6_rename_party.js) | [`q6_rename_party.cypher`](neo4j/q6_rename_party.cypher) |

`q1_jsonb_read_model.sql` and `q6_rename_with_doc.sql` are the absorption test of [ADR-001](../adr/ADR-001-data-model-selection.md) §6. They read `core.artwork_doc` (migration 005), so run `make project-artwork_doc` after `make migrate` and before `make results-all`; on an empty table `q1_jsonb_read_model.sql` returns no document and its check fails.

Every file starts with the same header: the question, its anchor (object 45434, the Havemeyer Great Wave) and the decisions it makes. The measured results are in [`reports/RESULTS-all.md`](../reports/RESULTS-all.md), not in the files.

## Running one

```sh
make query        FILE=queries/postgres/q1_one_artwork.sql
make query  FILE=queries/mongo/q1_one_artwork.js
make query FILE=queries/neo4j/q1_one_artwork.cypher
```

Each runs the file in its database container and stops at the first error. A Mongo script also measures itself (1 cold and 10 warm passes, one `RESULT` line each); that output is a quick look, not the protocol.

## Measuring all of them

`make results-all` runs every file in all three stores under one protocol and writes [`reports/RESULTS-all.md`](../reports/RESULTS-all.md). [`RESULTS-postgres.md`](../reports/archive/RESULTS-postgres.md) and [`RESULTS-mongo.md`](../reports/archive/RESULTS-mongo.md) are archived session 3 reports, superseded.

## References

- PostgreSQL, `psql`: <https://www.postgresql.org/docs/current/app-psql.html>
- MongoDB, `mongosh --file`: <https://www.mongodb.com/docs/mongodb-shell/write-scripts/>
- Neo4j, `cypher-shell`: <https://neo4j.com/docs/operations-manual/current/tools/cypher-shell/>

## Changelog

- **2026-12-26**: Authorship stated; empty PREDICTIONS and RESULT blocks removed from the headers; results moved to `reports/`.
- **2026-12-25**: One naming scheme (`docs/findings/lab-structure-audit.md`): `ingest/` (source → core), `projection/` (core → each projection), `reports/`, queries in `queries/postgres|mongo|neo4j/` with one stem per question, one `make query`, `make ingest` and `make project` umbrellas; findings renamed `<scope>-<topic>.md` and indexed.
- **2026-12-25**: q1c and q6c, the JSONB read model's read and write (the absorption test).
- **2026-12-25**: SQL files moved into `sql/`, next to `mongo/` and `cypher/`; the Postgres side of m6 moved from `mongo/m6_rename_party.sql` to `sql/q6_rename_party.sql`. The README lists all six questions in all three stores.
- **2026-12-25**: First version, the five SQL questions.
