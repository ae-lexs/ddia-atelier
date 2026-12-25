# Brief — DDIA Chapter 3 lab: setup and raw data profiling

## Context

This is the setup session for the chapter 3 experiment (Data Models and Query Languages) of my DDIA laboratory. The experiment models one domain, museum collections, three times (relational in Postgres, document in MongoDB, property graph in Neo4j) and asks the same questions of each model. The goal is to observe what each model makes easy, painful, or impossible to express, and later to measure what a schema change costs in each.

**This session does not design any data model.** I am drawing the Postgres schema myself on paper. Your job is the environment, the raw data, and a profiling report that tells me what the data actually looks like.

## Where

- Repo: `ddia-atelier`, new folder `data-models-lab/` (same conventions as `metastable-lab/`).
- Docker only. Nothing installed on the host beyond Docker. Python tooling runs in a container.

## Scope

### 1. Environment
- `docker-compose.yml` with three services, each pinned to a specific current stable version (check the latest stable tag, then pin it, don't use `latest`):
  - **PostgreSQL** (with a named volume)
  - **MongoDB** (with a named volume)
  - **Neo4j Community** (with a named volume, browser UI exposed)
- A `tools` service (Python, with `psycopg`, `pymongo`, `neo4j`, `polars` or `pandas`) used for loading and profiling.
- A `Makefile` with: `up`, `down`, `reset` (drops volumes), `psql`, `mongosh`, `cypher-shell`, `fetch-data`, `profile`.
- Health checks on all three databases.
- `.env.example` for credentials. No secrets committed.

### 2. Data acquisition
- **The Met:** download `MetObjects.csv` from github.com/metmuseum/openaccess. It is stored in Git LFS, so either `git lfs` inside a container or the LFS media URL. Record the download date and file checksum.
- **Art Institute of Chicago:** download the bulk dump described in github.com/art-institute-of-chicago/api-data. Do not use the REST API (rate-limited). Only download and inventory it in this session; do not load it.
- Put raw files under `data/raw/` and add that folder to `.gitignore`.
- **License note:** both datasets are CC0, except Chicago's `description` field, which is CC BY 4.0. Exclude Chicago `description` from anything we load or publish.

### 3. Raw landing (no modeling)
- Load the Met CSV into Postgres as-is: schema `raw`, table `raw.met_objects`, **every column `text`**, column names as in the CSV header (snake_cased). No types, no keys beyond a load row number, no cleaning. This is the schema-on-read landing zone.
- Do not load anything into MongoDB or Neo4j yet.

### 4. Profiling report → `data-models-lab/PROFILE.md`
For the Met CSV:
- Exact header, row count, file size.
- Per column: fill rate (% non-empty), distinct count, 3–5 sample values.
- **Multi-valued fields:** which columns contain the `|` delimiter, in what % of rows, and the max number of values per cell. Check whether the artist columns are parallel lists (same count of `|` across artist columns in a row) and report any rows where they disagree.
- `Object ID`: confirm uniqueness. `Object Number` / accession number: report duplicates.
- `Credit Line`: top 30 most frequent values, plus counts of rows matching the patterns `Gift of`, `Bequest of`, `Purchase`, `Fund`, and a 4-digit year at the end.
- `Constituent ID`: number of distinct constituents and the distribution of works per constituent (top 20 plus percentiles).
- Date fields: range of `Object Begin Date` / `Object End Date` (expect negatives for BCE), and rows where begin > end.
- Geography columns: fill rate of each, and how many rows have more than one level filled.
- `Tags`: distinct tags, and whether the AAT/Wikidata URL columns are parallel lists too.

For the Chicago dump:
- What files and entity types it contains (artworks, agents, places, exhibitions…), record counts per type, and the field list for artworks and agents.
- Which artwork fields hold provenance, credit line, and artist references, with 3 sample values each.

Keep the report factual: numbers and samples, no modeling recommendations.

## Done when
- `make up` brings all three databases up healthy from a clean clone.
- `make fetch-data && make profile` reproduces `PROFILE.md`.
- `raw.met_objects` row count matches the CSV row count.
- A short `README.md` in `data-models-lab/` says what's there and how to run it.
- Everything committed on a branch and pushed.

## Out of scope for this session
- Any normalized Postgres schema, any MongoDB document design, any graph model.
- The five experiment queries.
- Loading Chicago data.
