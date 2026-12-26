# data-models-lab

**Goal:** model one domain, museum collections, three times (relational in Postgres, document in MongoDB, property graph in Neo4j), ask the same questions of each model, and observe what each makes easy, painful or impossible to express; later, measure what a schema change costs in each. Companion to *Designing Data-Intensive Applications* (2nd ed.), Chapter 3 (Data Models and Query Languages).

**Where it stands:** session 1 built the environment, the raw data, a schema-on-read landing of the Met CSV in Postgres, and [`PROFILE.md`](PROFILE.md). Session 2 loaded the Met into the relational model v1 (`postgres/migrations/`, [`docs/RELATIONAL-DESIGN.md`](docs/RELATIONAL-DESIGN.md)); [`INGEST.md`](INGEST.md) reports the load, and [`docs/findings/constituent-id-spike.md`](docs/findings/constituent-id-spike.md) the check of the CSV's Constituent ID against the Met API. Session 3 closed the relational phase ([`queries/RESULTS-postgres.md`](queries/RESULTS-postgres.md), [`docs/findings/backlog.md`](docs/findings/backlog.md)) and built the document model in MongoDB; [`DOCUMENTS.md`](DOCUMENTS.md) compares the two on the same questions. Session 4 loaded the graph model into Neo4j ([`docs/GRAPH-DESIGN.md`](docs/GRAPH-DESIGN.md), [`GRAPH.md`](GRAPH.md)) and measured every question in all three stores under one protocol ([`queries/RESULTS-all.md`](queries/RESULTS-all.md)).

## What's here

| Path | What it is |
|---|---|
| `docker-compose.yml` | Postgres 19.0, MongoDB 9.0.9, Neo4j 2026.11.0 Community (each with a named volume and a health check), and a `tools` container |
| `tools/` | Python 3.15 image with `psycopg`, `pymongo`, `neo4j`, `polars`, locked with uv (`pyproject.toml`, `uv.lock`) |
| `tools/lab/fetch.py` | Downloads both datasets into `data/raw/` and records URL, date, size and sha256 in `data/raw/MANIFEST.json` |
| `tools/lab/load_raw.py` | Loads `MetObjects.csv` into `raw.met_objects`, every column `text`, and checks the row count against the CSV |
| `tools/lab/profile.py` | Reads the raw files (no database needed) and writes `PROFILE.md` |
| `tools/lab/migrate.py` | Applies `postgres/migrations/*.sql` in order, each once (`public.schema_migrations`) |
| `tools/lab/spike_constituents.py` | The Constituent ID spike: 320 objects from the Met API, cached in `data/raw/met-api-spike.json` |
| `ingest/met_to_core.py`, `ingest/report.py` | `raw.met_objects` → `core.*` (truncate and reload), and `INGEST.md` |
| `ingest/core_to_neo4j.py`, `scripts/neo4j-load.sh` | `core.*` → CSV → `neo4j-admin database import`, then the constraints, indexes and count checks (`make neo4j-load`) |
| `ingest/core_to_mongo.py` | `core.*` → MongoDB `artworks`, `constituents`, `parties` (drop and reload), and the indexes |
| `queries/` | The five experiment queries, written by hand (`q1_one_artwork.sql` … `q5_provenance.sql`); run with `make query`. `RESULTS-postgres.md` and `RESULTS-mongo.md` are generated |
| `queries/mongo/` | The same questions on the document model (`m1` … `m6`, mongosh scripts), plus the Postgres side of m6; run with `make mongo-query` |
| `queries/cypher/` | The same questions on the graph model (`c1` … `c6`, plus `c3_depth_sweep.cypher`); run with `make cypher-query`. `queries/q3_depth_sweep.sql` is its SQL side |
| `tools/lab/protocol.py`, `tools/lab/results_all.py`, `scripts/run-protocol.sh` | The one protocol for all three stores (one Python harness, uninstrumented timing runs, a separate profiling run), and `queries/RESULTS-all.md` (`make results-all`) |
| `tools/lab/results_postgres.py`, `tools/lab/results_mongo.py`, `scripts/run-queries.sh` | Run the query files cold and warm and write the `RESULTS-*.md` files |
| `data/raw/` | The downloaded files; git-ignored |
| `postgres/migrations/` | The relational model: `001_core_schema.sql` as designed, `002_profile_corrections.sql` from the profile |
| `docs/README.md` | Index of the design docs: the shared seven-section skeleton, the fairness rule, the cross-model comparison |
| `docs/RELATIONAL-DESIGN.md` | Method, decisions and sources behind the relational model, with its ER diagram |
| `docs/DOCUMENT-DESIGN.md` | The same for the document model, with its class diagram |
| `docs/GRAPH-DESIGN.md` | The same for the graph model (Neo4j), with its diagram and the results of all three stores |
| `docs/briefs/` | The brief for each session |
| `docs/findings/` | Findings that changed a decision |
| `.env.example` | Local credentials; `make up` copies it to `.env` (git-ignored) when missing |

`docs/RELATIONAL-DESIGN.md` was renamed from the earlier schema-design file on 2026-12-25. Briefs are historical records, so only their real links were updated. A repo-wide grep for the old file name is expected to find one line, line 7 of `docs/briefs/BRIEF-02-core-schema.md`, which quotes the name as it was pasted.

## Data

| Dataset | Source | License | This session |
|---|---|---|---|
| The Met, `MetObjects.csv` | [metmuseum/openaccess](https://github.com/metmuseum/openaccess), Git LFS; fetched from the LFS media URL and checked against the pointer's sha256 | CC0 | Downloaded, landed in `raw.met_objects`, profiled |
| Art Institute of Chicago, `artic-api-data.tar.bz2` | Bulk dump linked from [art-institute-of-chicago/api-data](https://github.com/art-institute-of-chicago/api-data) (not the rate-limited REST API) | CC0, except `description`, which is CC BY 4.0 | Downloaded and inventoried from the tarball; not extracted, not loaded |

Chicago's `description` field is excluded from anything loaded or published: `profile.py` lists it among the fields but never prints its values.

## Run it

Everything runs in Docker; nothing is installed on the host.

```sh
make up          # Postgres, MongoDB, Neo4j healthy; builds the tools image; output in logs/
make fetch-data  # ~340 MB (Met) + ~125 MB (Chicago) into data/raw/; FORCE=1 downloads again
make load-raw    # raw.met_objects, fails if its row count differs from the CSV's
make profile     # writes PROFILE.md
make migrate     # applies postgres/migrations/*.sql, each once
make ingest      # raw.met_objects -> core.*, writes INGEST.md (~45 s; loads the raw table first if it is missing)
make mongo-load  # core.* -> MongoDB artworks, constituents, parties, and their indexes (~30 s)
```

`make spike` reruns the Constituent ID spike from its cache (it fetches only objects whose last answer was not HTTP 200).

| Command | What it does |
|---|---|
| `make psql` / `make mongosh` / `make cypher-shell` | A shell in each database container |
| Neo4j browser | <http://127.0.0.1:7474>, user `neo4j`, password from `.env` |
| `make down` / `make reset` | Stop; `reset` also deletes the three volumes |
| `make lock` | Re-resolve `tools/uv.lock` after editing `tools/pyproject.toml` |

Only Neo4j's ports (7474, 7687) are published, on 127.0.0.1. Postgres and MongoDB are reached through the `make` shells or the `tools` container.

## Running the queries

```sh
make query FILE=queries/q1_one_artwork.sql
```

Runs the file as-is with `psql` inside the Postgres container, against the `museum` database, and stops at the first error (`ON_ERROR_STOP`, non-zero exit). The path is relative to `data-models-lab/`; `make query` fails with a message if `FILE` is not set or the file does not exist.

```sh
make mongo-query FILE=queries/mongo/m1_one_artwork.js
```

Copies the file into the MongoDB container and runs it with `mongosh --file` against the `museum` database, with the same checks on `FILE`. Each `m*.js` makes 1 cold and 10 warm passes and prints one `RESULT` line per measurement. With `LAB_SPEC=1` it instead prints its operations as Extended JSON, which `make results-all` replays.

```sh
make cypher-query FILE=queries/cypher/c1_one_artwork.cypher
```

Copies the file into the Neo4j container and runs it with `cypher-shell --fail-fast`, with the same checks on `FILE`.

| Command | What it does |
|---|---|
| `make results-postgres` | Every `queries/q*.sql` cold and warm (logs in `logs/queries/postgres/`), then `queries/RESULTS-postgres.md`; fails on a count that differs from the expected one |
| `make results-all` | The one protocol for every query file in all three stores (logs in `logs/protocol/`), then `queries/RESULTS-all.md`; fails on a count that differs between stores |
| `make results-mongo` | Every `queries/mongo/m*.js` after a Mongo restart, and the m6 SQL cold and warm (logs in `logs/queries/mongo/`), then `queries/RESULTS-mongo.md`; fails on a count that differs from Postgres |

## Results across models

`make neo4j-load && make results-all` rebuilds the graph and measures every query file in all three stores the same way: restart the database container, 1 cold run, 10 warm runs, then one profiling run. Each cell is **warm median / p95 ms · work examined · lines of query code**. Times are client wall time from one Python harness (`tools/lab/protocol.py`) with no instrumentation; writes include their commit. Work is rows read (Postgres), documents / keys examined (Mongo) and db hits (Neo4j), from the profiling run. Cold times, max, every statement and the 44 count checks are in [`queries/RESULTS-all.md`](queries/RESULTS-all.md); the load is in [`GRAPH.md`](GRAPH.md).

| Question | Postgres | Mongo | Neo4j | Files |
|---|---|---|---|---|
| Q1 one artwork | 1.2 / 1.5 · 13 · 55 | 0.2 / 2.1 · 1 / 1 · 2 | 4.2 / 10.9 · 65 · 25 | [`q1_one_artwork.sql`](queries/q1_one_artwork.sql), [`m1_one_artwork.js`](queries/mongo/m1_one_artwork.js), [`c1_one_artwork.cypher`](queries/cypher/c1_one_artwork.cypher) |
| Q2 same donor | 3.4 / 3.5 · 4,503 · 18 | 10.3 / 11.5 · 2,304 / 4,498 · 13 | 8.0 / 16.0 · 9,003 · 7 | [`q2_same_donor.sql`](queries/q2_same_donor.sql), [`m2_same_donor.js`](queries/mongo/m2_same_donor.js), [`c2_same_donor.cypher`](queries/cypher/c2_same_donor.cypher) |
| Q3 declarative | 2,308.5 / 2,506.3 · 1,615,978 · 36 | 146.4 / 220.0 · 26,876 / 33,779 · 29 | 36.0 / 44.4 · 109,220 · 15 | [`q3_two_hops.sql`](queries/q3_two_hops.sql), [`m3_two_hops.js`](queries/mongo/m3_two_hops.js), [`c3_two_hops.cypher`](queries/cypher/c3_two_hops.cypher) |
| Q3 hand-planned | 24.8 / 32.6 · 47,103 · 45 | 48.1 / 67.8 · 24,120 / 33,779 · 20 | same as declarative | [`q3_two_hops_local.sql`](queries/q3_two_hops_local.sql), [`m3_two_hops.js`](queries/mongo/m3_two_hops.js) |
| Q3 depth k = 3 (154,197 new works; the sweep runs k = 1..3) | 313.9 / 412.6 · 435,851 · 62 | not written | 103.4 / 132.5 · 1,000,945 · 24 | [`q3_depth_sweep.sql`](queries/q3_depth_sweep.sql), [`c3_depth_sweep.cypher`](queries/cypher/c3_depth_sweep.cypher) |
| Q4 per period | 297.6 / 384.7 · 2,016,052 · 24 | 1,319.4 / 1,597.4 · 1,110,701 / 1,191,205 · 17 | 483.6 / 508.6 · 4,719,015 · 14 | [`q4_per_period.sql`](queries/q4_per_period.sql), [`m4_per_period.js`](queries/mongo/m4_per_period.js), [`c4_per_period.cypher`](queries/cypher/c4_per_period.cypher) |
| Rename | 1.2 / 4.2 · 1 · 1 | 21.5 / 26.6 · 2,211 / 2,211 · 6 | 5.2 / 8.0 · 4 · 3 | [`m6_rename_party.sql`](queries/mongo/m6_rename_party.sql), [`m6_rename_party.js`](queries/mongo/m6_rename_party.js), [`c6_rename_party.cypher`](queries/cypher/c6_rename_party.cypher) |
| Merge | 7.0 / 10.7 · 7 · 3 | 21.1 / 26.8 · 2,213 / 2,215 · 9 | 6.3 / 10.5 · 25 · 10 | [`m6_rename_party.sql`](queries/mongo/m6_rename_party.sql), [`m6_rename_party.js`](queries/mongo/m6_rename_party.js), [`c6_rename_party.cypher`](queries/cypher/c6_rename_party.cypher) |

The machine: a Docker VM with 7.8 GiB and 10 CPUs, no container memory limits; Postgres `shared_buffers` 128 MB, Mongo's WiredTiger cache 3.4 GiB (default), Neo4j page cache 512 MiB and heap 1 GiB. The caches differ, so the stores are not equally provisioned.

**Superseded:** the first version of this table (commit 40feea3) used each store's server-side instrument for time. Those numbers are kept, labelled superseded, in §6 of each design doc.

## The document model

The document store is a **derived projection of the relational one**: `make mongo-load` reads `core.*` in Postgres, not the CSV, so identity, anonymous flags, parsed parties and places are decided once, in one place, and Mongo is rebuilt from them. Keeping one model to write and deriving another to read is itself a CQRS-style decision (command query responsibility segregation).

One document per artwork in `artworks`, with constituents, acquisition parties, places (paths, leaf to root) and terms embedded, names copied next to their keys. `constituents` and `parties` hold one document per entity. Indexes on `artworks`:

| Index | For |
|---|---|
| `{source.id: 1, source.object_id: 1}`, unique | Finding an artwork by its source id (m1, the anchor of m2, m3) |
| `{constituents.key: 1}` | Works by a constituent (m3) |
| `{acquisition.party_key: 1}` | Works by a party (m2, m3, m6) |
| `{period: 1}` | Per period (m4) |
| `{date.begin: 1}` | Per century (m4) |

`constituents` and `parties` have only `_id`. In particular, `parties` has no unique index on `(name, party_kind)`, unlike `core.party`; see `DOCUMENTS.md`, M6.

## Raw landing

`raw.met_objects` is the schema-on-read zone: column names are the CSV header snake_cased (`Object ID` → `object_id`), every value is `text` exactly as in the file (empty fields stay `''`, not `NULL`), and the only key is `load_row`, the record's position in the file. `make load-raw` drops and reloads it.

## References

- Martin Kleppmann and Chris Riccomini, *Designing Data-Intensive Applications*, 2nd ed., O'Reilly, Chapter 3.
- The Metropolitan Museum of Art, Open Access: <https://github.com/metmuseum/openaccess>
- Art Institute of Chicago, API data dump: <https://github.com/art-institute-of-chicago/api-data>; API docs: <https://api.artic.edu/docs>
- PostgreSQL `COPY` (`FORCE_NOT_NULL`): <https://www.postgresql.org/docs/current/sql-copy.html>
- MongoDB, `mongosh --file`: <https://www.mongodb.com/docs/mongodb-shell/write-scripts/>; indexes on arrays (multikey): <https://www.mongodb.com/docs/manual/core/indexes/index-types/index-multikey/>
- Martin Fowler, CQRS: <https://martinfowler.com/bliki/CQRS.html>

## Changelog

- **2026-12-25**: Measurement fix. Timing and profiling are separate runs; times come from one uninstrumented Python harness for all three stores (the Mongo scripts print their operations with `LAB_SPEC=1`). `:Party(name)` indexed in Neo4j as a fairness fix. The results table and every design doc §5 regenerated; the instrumented numbers are superseded.
- **2026-12-25**: Session 4. `make neo4j-load` (`ingest/core_to_neo4j.py`, `scripts/neo4j-load.sh`), `make cypher-query`, `queries/cypher/` (c1–c6, the depth sweep) and `queries/q3_depth_sweep.sql`, `GRAPH.md`. `make results-all` measures every query in all three stores under one protocol and writes `queries/RESULTS-all.md`; the README has the results across models. The Mongo scripts make 11 passes, explain first.
- **2026-12-25**: The relational design doc renamed `docs/RELATIONAL-DESIGN.md`; `docs/README.md` indexes the design docs, which share one skeleton.
- **2026-12-25**: Session 3. `make mongo-load` (`ingest/core_to_mongo.py`), `make mongo-query`, `make results-mongo`, `queries/mongo/` (m1–m4, m6 with its Postgres side), `queries/RESULTS-mongo.md`, `DOCUMENTS.md`. `make results-postgres` and `queries/RESULTS-postgres.md` closed the relational phase. The README now says the document store is a projection of `core.*` and lists its indexes.
- **2026-12-25**: `make query FILE=...` runs a SQL file with `psql` in the Postgres container, stopping at the first error.
- **2026-12-25**: Places in the 1,669 rows whose geography counts disagree are skipped, not chained (they stay in `raw.met_objects`). `INGEST.md` §4 counts `name_bio` constituents whose name equals a `ulan` constituent's. `make up` writes its output to `logs/up-<UTC time>.log` (git-ignored) and keeps its exit status.
- **2026-12-25**: Session 2. Migration `002_profile_corrections.sql` (constituent identity basis and anonymous flag, ULAN/Wikidata no longer unique, `artwork.source_constituent_ids_raw`, places `UNIQUE NULLS NOT DISTINCT`, term identity by label), `make migrate`, `make ingest`, `make spike`, `INGEST.md`, `docs/findings/constituent-id-spike.md`, `queries/`. `load_raw.py` exposes `load()` for the ingest.
- **2026-12-25**: Relational model v1 added (`postgres/migrations/001_core_schema.sql`, `docs/RELATIONAL-DESIGN.md`) and the session briefs (`docs/briefs/`). `PROFILE.md` generated: the Met CSV has 504,013 records and `raw.met_objects` 504,013 rows. `PROFILE.md` counts values of only spaces separately and reports that multi-artist rows join their `Constituent ID`s with no delimiter.
- **2026-12-23**: Setup session. Compose stack (Postgres 19.0, MongoDB 9.0.9, Neo4j 2026.11.0 Community, tools on Python 3.15.3 and uv 0.14.0), `make` targets, data fetch with provenance manifest, `raw.met_objects` landing, `PROFILE.md`.
