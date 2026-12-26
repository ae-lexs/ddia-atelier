# data-models-lab

**Goal:** model one domain, museum collections, three times (relational in Postgres, document in MongoDB, property graph in Neo4j), ask the same questions of each model, and observe what each makes easy, painful or impossible to express; later, measure what a schema change costs in each. Companion to *Designing Data-Intensive Applications* (2nd ed.), Chapter 3 (Data Models and Query Languages).

**Where it stands:** session 1 built the environment, the raw data, a schema-on-read landing of the Met CSV in Postgres, and [`reports/PROFILE.md`](reports/PROFILE.md). Session 2 loaded the Met into the relational model v1 (`postgres/migrations/`, [`docs/RELATIONAL-DESIGN.md`](docs/RELATIONAL-DESIGN.md)); [`reports/INGEST-met.md`](reports/INGEST-met.md) reports the load, and [`docs/findings/met-constituent-id-spike.md`](docs/findings/met-constituent-id-spike.md) the check of the CSV's Constituent ID against the Met API. Session 3 closed the relational phase ([`docs/backlog.md`](docs/backlog.md)) and built the document model in MongoDB; [`reports/PROJECTION-mongo.md`](reports/PROJECTION-mongo.md) compares the two on the same questions. Session 4 loaded the graph model into Neo4j ([`docs/GRAPH-DESIGN.md`](docs/GRAPH-DESIGN.md), [`reports/PROJECTION-neo4j.md`](reports/PROJECTION-neo4j.md)) and measured every question in all three stores under one protocol ([`queries/RESULTS-all.md`](queries/RESULTS-all.md); the summary is below). Next: phase 2, the Chicago data and provenance, and the cost of a schema change in each model.

**Phase 2 (brief 05b):** Chicago's 140,380 artworks are in every store, by seven schema changes, each measured per store in [`reports/EVOLUTION-LEDGER.md`](reports/EVOLUTION-LEDGER.md). Q1–Q6 rerun with both sources: 62 of 62 checks match ([`queries/RESULTS-all.md`](queries/RESULTS-all.md)).

## What's here

| Path | What it is |
|---|---|
| `docker-compose.yml` | Postgres 19.0, MongoDB 9.0.9, Neo4j 2026.11.0 Community (each with a named volume and a health check), and a `tools` container |
| `tools/` | Python 3.15 image with `psycopg`, `pymongo`, `neo4j`, `polars`, locked with uv (`pyproject.toml`, `uv.lock`) |
| `ingest/fetch.py` | Downloads both datasets into `data/raw/` and records URL, date, size and sha256 in `data/raw/MANIFEST.json` |
| `ingest/met_to_raw.py` | Loads `MetObjects.csv` into `raw.met_objects`, every column `text`, and checks the row count against the CSV |
| `ingest/profile.py` | Reads the raw files (no database needed) and writes `reports/PROFILE.md` |
| `tools/lab/migrate.py` | Applies `postgres/migrations/*.sql` in order, each once (`public.schema_migrations`) |
| `tools/lab/met_constituent_id_spike.py` | The Constituent ID spike: 320 objects from the Met API, cached in `data/raw/met-api-spike.json` |
| `ingest/aic_to_raw.py` | The Chicago dump → `raw.aic_*`, one `jsonb` document per record (`make ingest-aic-raw`). `description` (CC BY 4.0) and the `places` endpoint (CC BY 4.0, Getty data under ODC-By) are never loaded |
| `ingest/aic_profile.py` | `raw.aic_*` against `core.*` → `reports/PROFILE-aic.md` (`make profile-aic`) |
| `ingest/met_to_core.py`, `ingest/scoped.py`, `ingest/ingest_report.py` | `raw.met_objects` → `core.*` (replaces the Met's rows only; shared constituents, parties, places and terms are deleted only when no other source references them), and `reports/INGEST-met.md` |
| `ingest/aic_to_core.py`, `ingest/provenance.py` | `raw.aic_*` → `core.*` by brief 05b's decisions (D1 places, D2 identity crosswalk, D4 terms, D6 `extra`, D7 provenance events); replaces Chicago's rows only, writes `reports/INGEST-aic.md` (`make ingest-aic`) |
| `ingest/credit_line.py`, `ingest/reparse_credit.py` | The credit-line parser every source uses (`v1`; `v0-regex` kept for the profiles), and the in-place reparse of stored acquisitions when it changes (`make reparse-credit`, writes `reports/REPARSE-credit.md`) |
| `projection/core_to_mongo.py` | `core.*` → MongoDB `artworks`, `constituents`, `parties` (drop and reload), and the indexes (`make project-mongo`) |
| `projection/core_to_neo4j.py`, `projection/core_to_neo4j.sh` | `core.*` → CSV → `neo4j-admin database import`, then the constraints, indexes and count checks (`make project-neo4j`) |
| `queries/` | The experiment's questions, written by hand, one folder per store; [`queries/README.md`](queries/README.md) maps each question to its three files. `RESULTS-all.md` is generated; `RESULTS-postgres.md` and `RESULTS-mongo.md` are archived session 3 reports |
| `queries/postgres/` | Relational: `q1_…sql` … `q6_…sql` (plus `q3_two_hops_local.sql`, `q3_depth_sweep.sql`, `q1_jsonb_read_model.sql`, `q6_rename_with_doc.sql`) |
| `queries/mongo/` | Document: `q1_…js` … `q6_…js`, mongosh scripts |
| `queries/neo4j/` | Graph: `q1_…cypher` … `q6_…cypher`, plus `q3_depth_sweep.cypher`. Every store uses the same file stem per question; `make query FILE=…` picks the store from the extension |
| `tools/lab/protocol.py`, `tools/lab/results_all.py`, `scripts/run-protocol.sh` | The one protocol for all three stores (one Python harness, uninstrumented timing runs, a separate profiling run), and `queries/RESULTS-all.md` (`make results-all`) |
| `data/raw/` | The downloaded files; git-ignored |
| `postgres/migrations/` | The relational model: `001_core_schema.sql` as designed, `002_profile_corrections.sql` from the profile, `003_fairness_indexes.sql`, `004_title_split.sql` (phase 2), `005_artwork_doc.sql` |
| `projection/core_to_artwork_doc.sql`, `projection/check_artwork_doc.py` | `core.*` → `core.artwork_doc`, the JSONB read model, and its check against `core.*` (`make project-artwork_doc`); `check_artwork_doc_vs_mongo.py` is the optional Mongo comparison (`make check-artwork_doc-vs-mongo`) |
| `adr/ADR-001-data-model-selection.md` | The decision the results support: Postgres alone, a normalized core plus a JSONB read model for the page; Neo4j only on a measured trigger |
| `adr/ADR-002-schema-evolution.md` | How the schema changes, from the evolution ledger: schema-on-write in `core` (DDL-only migrations, backfills apart), schema-on-read only at `raw.*` and `extra`, projections rebuilt shadow-then-swap, reader logic versioned and diffed, strict identity with the crosswalk as the record |
| `docs/README.md` | Index of the design docs: the shared seven-section skeleton, the measurement protocol, the fairness rule, the cross-model comparison |
| `docs/RELATIONAL-DESIGN.md` | Method, decisions and sources behind the relational model, with its ER diagram |
| `docs/DOCUMENT-DESIGN.md` | The same for the document model, with its class diagram |
| `docs/GRAPH-DESIGN.md` | The same for the graph model (Neo4j), with its diagram and the results of all three stores |
| `reports/` | Generated and hand-written reports, named by role and token: `PROFILE.md` (raw files), `INGEST-met.md` (Met → core), `INGEST-aic.md` (Chicago → core), `PROJECTION-mongo.md`, `PROJECTION-neo4j.md`, `PROJECTION-artwork_doc.md` (core → each projection) |
| `docs/briefs/` | The brief for each session |
| `docs/findings/` | One file per finding, append-only; [`docs/findings/README.md`](docs/findings/README.md) indexes them with scope, status and what resolved each |
| `docs/backlog.md` | Planned schema changes |
| `docs/lectures/`, `docs/pdf/` | The chapter 3 concepts page (HTML) and its PDF snapshot (`make lecture-pdf`); see [Lecture](#lecture) |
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
make profile     # writes reports/PROFILE.md
make migrate     # applies postgres/migrations/*.sql, each once
make ingest      # every source -> core.*: ingest-met (writes reports/INGEST-met.md), then ingest-aic (raw.aic_* -> core.*, writes reports/INGEST-aic.md, ~1 min)
make project     # core.* -> every projection: project-mongo, project-neo4j, project-artwork_doc (~2 min)
make results-all # every query in all three stores under one protocol -> queries/RESULTS-all.md (about 25 min)
```

`make ingest-met-raw` lands `MetObjects.csv` in `raw.met_objects` on its own (`make ingest-met` does it first when the table is missing). `make spike-met` reruns the Constituent ID spike from its cache (it fetches only objects whose last answer was not HTTP 200).

| Command | What it does |
|---|---|
| `make psql` / `make mongosh` / `make cypher-shell` | A shell in each database container |
| Neo4j browser | <http://127.0.0.1:7474>, user `neo4j`, password from `.env` |
| `make down` / `make reset` | Stop; `reset` also deletes the three volumes |
| `make lock` | Re-resolve `tools/uv.lock` after editing `tools/pyproject.toml` |
| `make lecture-pdf` | Print every page in `docs/lectures/` to `docs/pdf/` with headless Chromium (`mcr.microsoft.com/playwright/python:v1.66.1-noble`) |

Only Neo4j's ports (7474, 7687) are published, on 127.0.0.1. Postgres and MongoDB are reached through the `make` shells or the `tools` container.

## Running the queries

```sh
make query FILE=queries/postgres/q1_one_artwork.sql
```

Runs the file as-is with `psql` inside the Postgres container, against the `museum` database, and stops at the first error (`ON_ERROR_STOP`, non-zero exit). The path is relative to `data-models-lab/`; `make query` fails with a message if `FILE` is not set or the file does not exist.

```sh
make query FILE=queries/mongo/q1_one_artwork.js
```

Copies the file into the MongoDB container and runs it with `mongosh --file` against the `museum` database, with the same checks on `FILE`. Each `m*.js` makes 1 cold and 10 warm passes and prints one `RESULT` line per measurement. With `LAB_SPEC=1` it instead prints its operations as Extended JSON, which `make results-all` replays.

```sh
make query FILE=queries/neo4j/q1_one_artwork.cypher
```

Copies the file into the Neo4j container and runs it with `cypher-shell --fail-fast`, with the same checks on `FILE`.

| Command | What it does |
|---|---|
| `make results-all` | The one protocol for every query file in all three stores (logs in `logs/protocol/`), then `queries/RESULTS-all.md`; fails on a count that differs between stores |

## Results across models

`make project-neo4j && make results-all` rebuilds the graph and measures every query file in all three stores the same way: restart the database container, 1 cold run, 10 warm runs, then one profiling run. Each cell is **warm median / p95 ms · work examined · lines of query code**. Times are client wall time from one Python harness (`tools/lab/protocol.py`) with no instrumentation; writes include their commit. Work is rows read (Postgres), documents / keys examined (Mongo) and db hits (Neo4j), from the profiling run. Cold times, max, every statement and the 49 count checks are in [`queries/RESULTS-all.md`](queries/RESULTS-all.md); the load is in [`reports/PROJECTION-neo4j.md`](reports/PROJECTION-neo4j.md).

| Question | Postgres | Mongo | Neo4j | Files |
|---|---|---|---|---|
| Q1 one artwork | 1.7 / 2.6 · 13 · 55 | 0.1 / 0.3 · 1 / 1 · 2 | 3.4 / 9.0 · 65 · 25 | [`q1_one_artwork.sql`](queries/postgres/q1_one_artwork.sql), [`q1_one_artwork.js`](queries/mongo/q1_one_artwork.js), [`q1_one_artwork.cypher`](queries/neo4j/q1_one_artwork.cypher) |
| Q2 same donor | 4.1 / 5.4 · 4,503 · 18 | 8.0 / 8.8 · 2,304 / 4,498 · 13 | 6.9 / 15.3 · 9,003 · 7 | [`q2_same_donor.sql`](queries/postgres/q2_same_donor.sql), [`q2_same_donor.js`](queries/mongo/q2_same_donor.js), [`q2_same_donor.cypher`](queries/neo4j/q2_same_donor.cypher) |
| Q3 declarative | 2,065.0 / 2,163.7 · 1,615,978 · 36 | 123.8 / 166.7 · 26,876 / 33,779 · 29 | 51.1 / 72.3 · 109,220 · 15 | [`q3_two_hops.sql`](queries/postgres/q3_two_hops.sql), [`q3_two_hops.js`](queries/mongo/q3_two_hops.js), [`q3_two_hops.cypher`](queries/neo4j/q3_two_hops.cypher) |
| Q3 hand-planned | 22.8 / 28.1 · 47,103 · 45 | 48.0 / 86.4 end to end (51.5 / 68.2 round trips only) · 24,120 / 33,779 · 20 | same as declarative | [`q3_two_hops_local.sql`](queries/postgres/q3_two_hops_local.sql), [`q3_two_hops.js`](queries/mongo/q3_two_hops.js) |
| Q3 depth k = 3 (154,197 new works; the sweep runs k = 1..3) | 250.2 / 364.3 · 435,851 · 62 | not written | 118.0 / 161.4 · 1,000,945 · 24 | [`q3_depth_sweep.sql`](queries/postgres/q3_depth_sweep.sql), [`q3_depth_sweep.cypher`](queries/neo4j/q3_depth_sweep.cypher) |
| Q4 per period | 267.2 / 303.5 · 1,603,627 · 24 | 1,388.4 / 1,997.2 · 1,110,701 / 1,191,205 · 17 | 528.6 / 915.2 · 4,719,015 · 14 | [`q4_per_period.sql`](queries/postgres/q4_per_period.sql), [`q4_per_period.js`](queries/mongo/q4_per_period.js), [`q4_per_period.cypher`](queries/neo4j/q4_per_period.cypher) |
| Q5 provenance (0 rows: phase 2) | 163.4 / 241.2 · 504,014 · 12 | 330.5 / 397.7 · 504,014 / 1 · 6 | 140.2 / 254.9 · 2,016,057 · 6 | [`q5_provenance.sql`](queries/postgres/q5_provenance.sql), [`q5_provenance.js`](queries/mongo/q5_provenance.js), [`q5_provenance.cypher`](queries/neo4j/q5_provenance.cypher) |
| Rename | 0.5 / 5.9 · 1 · 1 | 16.2 / 20.0 · 2,211 / 2,211 · 6 | 4.7 / 7.9 · 4 · 3 | [`q6_rename_party.sql`](queries/postgres/q6_rename_party.sql), [`q6_rename_party.js`](queries/mongo/q6_rename_party.js), [`q6_rename_party.cypher`](queries/neo4j/q6_rename_party.cypher) |
| Q1 from the JSONB read model (absorption) | 0.9 / 1.4 · 2 · 4 | | | [`q1_jsonb_read_model.sql`](queries/postgres/q1_jsonb_read_model.sql) |
| Rename with every JSONB copy, one transaction (absorption) | 47.6 / 69.7 · 2,212 · 10 | | | [`q6_rename_with_doc.sql`](queries/postgres/q6_rename_with_doc.sql) |
| Merge (keep the larger) | 1.8 / 2.8 · 7 · 3 | 16.5 / 29.6 · 2,213 / 2,215 · 9 | 7.4 / 11.2 · 24 · 10 | [`q6_rename_party.sql`](queries/postgres/q6_rename_party.sql), [`q6_rename_party.js`](queries/mongo/q6_rename_party.js), [`q6_rename_party.cypher`](queries/neo4j/q6_rename_party.cypher) |
| Merge (keep the smaller) | 10.7 / 15.7 · 2,214 · 2 (rolled back) | 26.4 / 33.1 · 2,211 / 2,211 · 7 (reverted) | not written | [`q6_rename_party.sql`](queries/postgres/q6_rename_party.sql), [`q6_rename_party.js`](queries/mongo/q6_rename_party.js) |

The machine: a Docker VM with 7.8 GiB and 10 CPUs. **One memory budget for every store:** a 3 GiB container limit and a 1 GiB database cache (Postgres `shared_buffers`, Mongo's WiredTiger cache, Neo4j's page cache; Neo4j's heap fixed at 1 GiB). Postgres also reads through the OS page cache inside its limit, a structural difference the budget bounds but can't remove. The decision these numbers support is [ADR-001](adr/ADR-001-data-model-selection.md): Postgres alone, with the graph added only on a measured trigger.

**Superseded:** three earlier versions of this table, kept in §6 of each design doc: commit 40feea3 timed each store with its own server-side instrument; commit 790f6b0's run used the uniform harness but each store's default cache and no Q4 indexes in Postgres; commit 79d8e82's run used the equal budget, before `core.artwork_doc` joined Postgres's cache. Between that run and this one, Neo4j's two-hop time moved from 20.3 to 51.1 ms with nothing changed in Neo4j: run-to-run variance on this machine is larger than some gaps in the table.

## The document model

The document store is a **derived projection of the relational one**: `make project-mongo` reads `core.*` in Postgres, not the CSV, so identity, anonymous flags, parsed parties and places are decided once, in one place, and Mongo is rebuilt from them. Keeping one model to write and deriving another to read is itself a CQRS-style decision (command query responsibility segregation).

One document per artwork in `artworks`, with constituents, acquisition parties, places (paths, leaf to root) and terms embedded, names copied next to their keys. `constituents` and `parties` hold one document per entity. Indexes on `artworks`:

| Index | For |
|---|---|
| `{source.id: 1, source.object_id: 1}`, unique | Finding an artwork by its source id (m1, the anchor of m2, m3) |
| `{constituents.key: 1}` | Works by a constituent (m3) |
| `{acquisition.party_key: 1}` | Works by a party (m2, m3, m6) |
| `{period: 1}` | Per period (m4) |
| `{date.begin: 1}` | Per century (m4) |

`constituents` and `parties` have only `_id`. In particular, `parties` has no unique index on `(name, party_kind)`, unlike `core.party`; see `reports/PROJECTION-mongo.md`, M6.

## The graph model

The graph is a projection of `core.*` too: `make project-neo4j` exports one CSV per label and relationship type and imports them with `neo4j-admin database import full`, then creates the constraints and indexes and checks every count against `core.*` ([`reports/PROJECTION-neo4j.md`](reports/PROJECTION-neo4j.md)). Nodes: `:Artwork`, `:Constituent` (with `:Anonymous` on 245), `:Party`, `:Place`, `:Term`. Relationships: `MADE_BY`, `ACQUIRED_FROM`, `LOCATED`, `TAGGED`, `WITHIN`.

| Constraint or index | For |
|---|---|
| unique `artwork_id`, `constituent_id`, `party_id`, `place_id`, `term_id` | Identity, the same keys as `core.*` |
| `:Artwork(source_id, source_object_id)` | Finding an artwork by its source id (every anchor) |
| `:Artwork(period)`, `:Artwork(begin_year)` | Per period and per century (c4) |
| `:Party(party_kind)` | The donor filter (c2, c3) |
| `:Party(name)` | Finding a party by name (c6); a fairness fix, see `docs/GRAPH-DESIGN.md` §6 |

## Raw landing

`raw.met_objects` is the schema-on-read zone: column names are the CSV header snake_cased (`Object ID` → `object_id`), every value is `text` exactly as in the file (empty fields stay `''`, not `NULL`), and the only key is `load_row`, the record's position in the file. `make ingest-met-raw` drops and reloads it.

## Lecture

- [Chapter 3: five concepts, measured](docs/lectures/ch3-five-concepts.html) ([PDF](docs/pdf/ch3-five-concepts.pdf)): data independence, schema ownership, absorption, a narrow query surface and the cost of evolution, each with a figure drawn from this lab's measurements.

GitHub shows the PDF, a static snapshot in the page's default state. It doesn't render the HTML: to use the interactive figures (toggles, budget sliders, the depth stepper), clone the repo and open the HTML file in a browser.

## References

- Martin Kleppmann and Chris Riccomini, *Designing Data-Intensive Applications*, 2nd ed., O'Reilly, Chapter 3.
- The Metropolitan Museum of Art, Open Access: <https://github.com/metmuseum/openaccess>
- Art Institute of Chicago, API data dump: <https://github.com/art-institute-of-chicago/api-data>; API docs: <https://api.artic.edu/docs>
- PostgreSQL `COPY` (`FORCE_NOT_NULL`): <https://www.postgresql.org/docs/current/sql-copy.html>
- MongoDB, `mongosh --file`: <https://www.mongodb.com/docs/mongodb-shell/write-scripts/>; indexes on arrays (multikey): <https://www.mongodb.com/docs/manual/core/indexes/index-types/index-multikey/>
- Martin Fowler, CQRS: <https://martinfowler.com/bliki/CQRS.html>
- Neo4j, `neo4j-admin database import`: <https://neo4j.com/docs/operations-manual/current/tools/neo4j-admin/neo4j-admin-import/>; `cypher-shell`: <https://neo4j.com/docs/operations-manual/current/tools/cypher-shell/>

## Changelog

- **2026-12-26**: Chapter 3 concepts lecture: `docs/lectures/ch3-five-concepts.html` and its PDF, `make lecture-pdf`.
- **2026-12-26**: ADR-002, schema evolution; `artwork_doc` rebuilt shadow-then-swap (ledger 7b).
- **2026-12-26**: Q1–Q6 rerun with both sources and a Chicago anchor; per-source expected counts; ledger summary.
- **2026-12-26**: Credit-line parser v1 (brief 05b, D3): `ingest/credit_line.py`, `make reparse-credit`.
- **2026-12-26**: Chicago into `core`: `make ingest-aic` (`ingest/aic_to_core.py`, `ingest/provenance.py`), finding `aic-ingest-decisions.md`.
- **2026-12-26**: Migration 004, the title split (brief 05b, D5).
- **2026-12-26**: Chicago profiled against the schema: `reports/PROFILE-aic.md`, finding `aic-profile-vs-schema.md`.
- **2026-12-26**: Chicago lands raw: `make ingest-aic-raw`, 11 `raw.aic_*` tables.
- **2026-12-26**: The ingest is scoped by source (`ingest/scoped.py`): `make ingest-met` replaces only the Met's rows. Expected counts move to `reports/expected-counts.json`, per source.
- **2026-12-25**: `core.artwork_doc`'s check compares with `core.*`, not Mongo (`make check-artwork_doc-vs-mongo` keeps the Mongo comparison).
- **2026-12-25**: One naming scheme (`docs/findings/lab-structure-audit.md`): `ingest/` (source → core), `projection/` (core → each projection), `reports/`, queries in `queries/postgres|mongo|neo4j/` with one stem per question, one `make query`, `make ingest` and `make project` umbrellas; findings renamed `<scope>-<topic>.md` and indexed.
- **2026-12-25**: Rerun with `core.artwork_doc` present; table refreshed, q1c and q6c added; ADR-001's final decision (Neo4j conditional).
- **2026-12-25**: ADR-001 revised after the absorption test (JSONB read model in Postgres; SQL/PGQ absent from Postgres 19).
- **2026-12-25**: ADR-001, data model selection, from the final run.
- **2026-12-25**: Fairness fixes and one rerun: migration `003_fairness_indexes.sql` (Q4), a 3 GiB / 1 GiB memory budget for every store, m6 (b′) timed in Mongo, m3b timed end to end. The results table and every design doc §5 regenerated; 790f6b0's numbers superseded.
- **2026-12-25**: SQL queries moved into `queries/sql/` (the Postgres side of m6 is now `queries/sql/q6_rename_party.sql`). The session 3 harness (`make results-postgres`, `make results-mongo`, `scripts/run-queries.sh`, `tools/lab/results_postgres.py`, `tools/lab/results_mongo.py`) retired: `make results-all` replaces it, and its two reports stay as archives. README brought up to date: the graph model, `make neo4j-load` and `make results-all` in Run it, Q5 in the results table. `docs/findings/cross-model-consistency.md` added. No result changed.
- **2026-12-25**: Measurement fix. Timing and profiling are separate runs; times come from one uninstrumented Python harness for all three stores (the Mongo scripts print their operations with `LAB_SPEC=1`). `:Party(name)` indexed in Neo4j as a fairness fix. The results table and every design doc §5 regenerated; the instrumented numbers are superseded.
- **2026-12-25**: Session 4. `make neo4j-load` (`ingest/core_to_neo4j.py`, `scripts/neo4j-load.sh`), `make cypher-query`, `queries/cypher/` (c1–c6, the depth sweep) and `queries/q3_depth_sweep.sql`, `GRAPH.md`. `make results-all` measures every query in all three stores under one protocol and writes `queries/RESULTS-all.md`; the README has the results across models. The Mongo scripts make 11 passes, explain first.
- **2026-12-25**: The relational design doc renamed `docs/RELATIONAL-DESIGN.md`; `docs/README.md` indexes the design docs, which share one skeleton.
- **2026-12-25**: Session 3. `make mongo-load` (`ingest/core_to_mongo.py`), `make mongo-query`, `make results-mongo`, `queries/mongo/` (m1–m4, m6 with its Postgres side), `queries/RESULTS-mongo.md`, `DOCUMENTS.md`. `make results-postgres` and `queries/RESULTS-postgres.md` closed the relational phase. The README now says the document store is a projection of `core.*` and lists its indexes.
- **2026-12-25**: `make query FILE=...` runs a SQL file with `psql` in the Postgres container, stopping at the first error.
- **2026-12-25**: Places in the 1,669 rows whose geography counts disagree are skipped, not chained (they stay in `raw.met_objects`). `INGEST.md` §4 counts `name_bio` constituents whose name equals a `ulan` constituent's. `make up` writes its output to `logs/up-<UTC time>.log` (git-ignored) and keeps its exit status.
- **2026-12-25**: Session 2. Migration `002_profile_corrections.sql` (constituent identity basis and anonymous flag, ULAN/Wikidata no longer unique, `artwork.source_constituent_ids_raw`, places `UNIQUE NULLS NOT DISTINCT`, term identity by label), `make migrate`, `make ingest`, `make spike`, `INGEST.md`, `docs/findings/constituent-id-spike.md`, `queries/`. `load_raw.py` exposes `load()` for the ingest.
- **2026-12-25**: Relational model v1 added (`postgres/migrations/001_core_schema.sql`, `docs/RELATIONAL-DESIGN.md`) and the session briefs (`docs/briefs/`). `PROFILE.md` generated: the Met CSV has 504,013 records and `raw.met_objects` 504,013 rows. `PROFILE.md` counts values of only spaces separately and reports that multi-artist rows join their `Constituent ID`s with no delimiter.
- **2026-12-23**: Setup session. Compose stack (Postgres 19.0, MongoDB 9.0.9, Neo4j 2026.11.0 Community, tools on Python 3.15.3 and uv 0.14.0), `make` targets, data fetch with provenance manifest, `raw.met_objects` landing, `PROFILE.md`.
