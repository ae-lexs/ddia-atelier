# data-models-lab

**Goal:** model one domain, museum collections, three times (relational in Postgres, document in MongoDB, property graph in Neo4j), ask the same questions of each model, and observe what each makes easy, painful or impossible to express; later, measure what a schema change costs in each. Companion to *Designing Data-Intensive Applications* (2nd ed.), Chapter 3 (Data Models and Query Languages).

**Where it stands:** session 1 built the environment, the raw data, a schema-on-read landing of the Met CSV in Postgres, and [`PROFILE.md`](PROFILE.md). Session 2 loaded the Met into the relational model v1 (`postgres/migrations/`, [`docs/SCHEMA-DESIGN.md`](docs/SCHEMA-DESIGN.md)); [`INGEST.md`](INGEST.md) reports the load, and [`docs/findings/constituent-id-spike.md`](docs/findings/constituent-id-spike.md) the check of the CSV's Constituent ID against the Met API. MongoDB and Neo4j are up but empty.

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
| `queries/` | The five experiment queries, written by hand (`q1_one_artwork.sql` … `q5_provenance.sql`); run with `make query` |
| `data/raw/` | The downloaded files; git-ignored |
| `postgres/migrations/` | The relational model: `001_core_schema.sql` as designed, `002_profile_corrections.sql` from the profile |
| `docs/SCHEMA-DESIGN.md` | Method, decisions and sources behind the relational model, with its ER diagram |
| `docs/briefs/` | The brief for each session |
| `docs/findings/` | Findings that changed a decision |
| `.env.example` | Local credentials; `make up` copies it to `.env` (git-ignored) when missing |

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

## Raw landing

`raw.met_objects` is the schema-on-read zone: column names are the CSV header snake_cased (`Object ID` → `object_id`), every value is `text` exactly as in the file (empty fields stay `''`, not `NULL`), and the only key is `load_row`, the record's position in the file. `make load-raw` drops and reloads it.

## References

- Martin Kleppmann and Chris Riccomini, *Designing Data-Intensive Applications*, 2nd ed., O'Reilly, Chapter 3.
- The Metropolitan Museum of Art, Open Access: <https://github.com/metmuseum/openaccess>
- Art Institute of Chicago, API data dump: <https://github.com/art-institute-of-chicago/api-data>; API docs: <https://api.artic.edu/docs>
- PostgreSQL `COPY` (`FORCE_NOT_NULL`): <https://www.postgresql.org/docs/current/sql-copy.html>

## Changelog

- **2026-12-25**: `make query FILE=...` runs a SQL file with `psql` in the Postgres container, stopping at the first error.
- **2026-12-25**: Places in the 1,669 rows whose geography counts disagree are skipped, not chained (they stay in `raw.met_objects`). `INGEST.md` §4 counts `name_bio` constituents whose name equals a `ulan` constituent's. `make up` writes its output to `logs/up-<UTC time>.log` (git-ignored) and keeps its exit status.
- **2026-12-25**: Session 2. Migration `002_profile_corrections.sql` (constituent identity basis and anonymous flag, ULAN/Wikidata no longer unique, `artwork.source_constituent_ids_raw`, places `UNIQUE NULLS NOT DISTINCT`, term identity by label), `make migrate`, `make ingest`, `make spike`, `INGEST.md`, `docs/findings/constituent-id-spike.md`, `queries/`. `load_raw.py` exposes `load()` for the ingest.
- **2026-12-25**: Relational model v1 added (`postgres/migrations/001_core_schema.sql`, `docs/SCHEMA-DESIGN.md`) and the session briefs (`docs/briefs/`). `PROFILE.md` generated: the Met CSV has 504,013 records and `raw.met_objects` 504,013 rows. `PROFILE.md` counts values of only spaces separately and reports that multi-artist rows join their `Constituent ID`s with no delimiter.
- **2026-12-23**: Setup session. Compose stack (Postgres 19.0, MongoDB 9.0.9, Neo4j 2026.11.0 Community, tools on Python 3.15.3 and uv 0.14.0), `make` targets, data fetch with provenance manifest, `raw.met_objects` landing, `PROFILE.md`.
