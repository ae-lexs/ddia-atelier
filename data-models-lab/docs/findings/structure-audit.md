# Structure audit: data-models-lab, before Chicago

A read-only audit of the lab's files, folders, make targets and scripts. It lists the names in use, the names that disagree, the names Chicago would break, and a naming scheme that could fix them. Nothing was renamed or edited to produce it.

**Scope:** every tracked file under `data-models-lab/` except `data/raw/` and `logs/`, plus the repo's root `README.md`. Audited at commit 691fccb.

**How the reference counts were made:** a regular expression for each name, run over those files. Counts are occurrences, not distinct links, and are split three ways:

- **live:** code, the Makefile, the READMEs, the design docs and the reports;
- **findings:** `docs/findings/`;
- **historical:** briefs, ADRs and the two archived results files.

Three of the live files are generated (`INGEST.md`, `PROFILE.md` and `queries/RESULTS-all.md`). Their references change when they are regenerated, not by hand. A search of the vault folders "DDIA Atelier" and "Data-Intensive Systems Atelier" found no links to the renamed files.

## 1. Inventory, by role

### Source ingest (source → raw → core)

| Item | What it does |
|---|---|
| `tools/lab/fetch.py`; `make fetch-data` | Downloads `MetObjects.csv` (Git LFS, checked against the pointer) and `artic-api-data.tar.bz2` into `data/raw/` |
| `tools/lab/profile.py`; `make profile` → `PROFILE.md` (generated) | Profiles both raw files (§1 Met, §2 Chicago) |
| `tools/lab/load_raw.py`; `make load-raw` → `raw.met_objects` | Lands the Met CSV as text, schema on read. Met only |
| `ingest/met_to_core.py`; `make ingest` | `raw.met_objects` → `core.*`. It empties all of `core` first. It imports `load_raw` from `tools/lab/` and calls it if the raw table is missing |
| `ingest/report.py` → `INGEST.md` (generated) | Writes the ingest report. Called only by `met_to_core.py`; its title is "INGEST: the Met" |
| `tools/lab/spike_constituents.py`; `make spike` → `docs/findings/constituent-id-spike.md` (generated) | A one-off check of the CSV's Constituent ID against the Met API |

### Projection (core → another store or table)

| Item | Target | Report or log |
|---|---|---|
| `ingest/core_to_mongo.py`; `make mongo-load` | MongoDB `artworks`, `constituents`, `parties` | `logs/mongo-load.json`; `DOCUMENTS.md` (hand-written) |
| `ingest/core_to_neo4j.py` (export, finish) + `scripts/neo4j-load.sh`; `make neo4j-load` | Neo4j, through `data/neo4j-import/*.csv` and neo4j-admin | `logs/neo4j-load.json`, `logs/neo4j-import.log`; `GRAPH.md` (hand-written) |
| `postgres/derived/artwork_doc.sql`; `make doc-load` | `core.artwork_doc` (JSONB) | `logs/doc-load.log` |
| `tools/lab/check_artwork_doc.py` (run by `make doc-load`) | Compares `core.artwork_doc` with Mongo's `artworks` | stdout |

### Migrations

`postgres/migrations/001_core_schema.sql`, `002_profile_corrections.sql`, `003_fairness_indexes.sql` and `005_artwork_doc.sql` exist. `004` is reserved for the title split (`docs/findings/backlog.md`). The runner is `tools/lab/migrate.py` (`make migrate`), which records each file in `public.schema_migrations`.

### Queries, per store

| Folder | Files |
|---|---|
| `queries/sql/` (Postgres) | `q1_one_artwork`, `q1c_jsonb_read_model`, `q2_same_donor`, `q3_two_hops`, `q3_two_hops_local`, `q3_depth_sweep`, `q4_per_period`, `q5_provenance`, `q6_rename_party`, `q6c_rename_with_doc` (`.sql`) |
| `queries/mongo/` (MongoDB) | `m1_one_artwork`, `m2_same_donor`, `m3_two_hops` (variants a and b in one file), `m4_per_period`, `m5_provenance`, `m6_rename_party` (`.js`) |
| `queries/cypher/` (Neo4j) | `c1_one_artwork`, `c2_same_donor`, `c3_two_hops`, `c3_depth_sweep`, `c4_per_period`, `c5_provenance`, `c6_rename_party` (`.cypher`) |
| `queries/README.md` | The index of questions × stores |

The ad hoc runners are `make query` (Postgres), `make mongo-query` and `make cypher-query`. The shells are `make psql`, `make mongosh` and `make cypher-shell`.

### Measurement harness

| Item | What it does |
|---|---|
| `scripts/run-protocol.sh` | Restarts the store, then runs every query file through `protocol.py`; records the environment |
| `tools/lab/protocol.py` | One file, one store: 11 timing runs and 1 profiling run |
| `tools/lab/results_all.py` | Writes `queries/RESULTS-all.md` and runs the 49 count checks |
| `make results-all` | Runs both |

### Reports and results

| File | Kind |
|---|---|
| `PROFILE.md` | generated, raw profile |
| `INGEST.md` | generated, Met → core |
| `DOCUMENTS.md` | hand-written, the Mongo projection plus the session 3 measurements |
| `GRAPH.md` | hand-written, the Neo4j projection plus the session 4 observations |
| `queries/RESULTS-all.md` | generated, every measurement |
| `queries/RESULTS-postgres.md`, `queries/RESULTS-mongo.md` | archived, superseded |

### Design docs

`docs/RELATIONAL-DESIGN.md`, `docs/DOCUMENT-DESIGN.md`, `docs/GRAPH-DESIGN.md`, and `docs/README.md` (the shared skeleton and the comparison).

### ADRs

`adr/ADR-001-data-model-selection.md`.

### Briefs

`docs/briefs/BRIEF-01-setup.md`, `BRIEF-02-core-schema.md`, `BRIEF-03-mongo.md`, `BRIEF-04-neo4j.md`.

### Findings

`docs/findings/backlog.md`, `constituent-id-spike.md`, `cross-model-consistency.md`, `document-design-vs-implementation.md`, `sql-pgq-postgres19.md`, and this file.

### Environment and the rest

| Item | Notes |
|---|---|
| `docker-compose.yml`, `tools/Dockerfile`, `tools/pyproject.toml`, `tools/uv.lock` | the containers and their Python environment |
| `.env.example`, `.gitignore` | `.gitignore` ignores `data/raw/*`, `logs/*` and `data/neo4j-import/` |
| `Makefile`, `README.md` | |

**Every make target (22):** `help`, `up`, `down`, `reset`, `ps`, `psql`, `mongosh`, `cypher-shell`, `query`, `mongo-query`, `cypher-query`, `fetch-data`, `profile`, `load-raw`, `migrate`, `ingest`, `spike`, `mongo-load`, `neo4j-load`, `doc-load`, `results-all`, `lock`. There is also the file target `.env`.

**Every script:**
- Python in `ingest/`: `met_to_core.py`, `report.py`, `core_to_mongo.py`, `core_to_neo4j.py`.
- Python in `tools/lab/`: `fetch.py`, `profile.py`, `load_raw.py`, `migrate.py`, `spike_constituents.py`, `protocol.py`, `results_all.py`, `check_artwork_doc.py`.
- Shell in `scripts/`: `neo4j-load.sh`, `run-protocol.sh`.
- SQL outside the migrations: `postgres/derived/artwork_doc.sql`.

## 2. Naming as it is

### Source ingest

- **The file names follow the direction rule:** `met_to_core.py`.
- **`ingest/report.py` and `INGEST.md` don't name their source,** although both are Met-only.
- **The raw landing for the same source sits elsewhere.** `tools/lab/load_raw.py` lives in `tools/lab/`, not `ingest/`. `met_to_core.py` reaches into `tools/lab/` to import it, the only import across folders in the lab.
- **`fetch.py` and `profile.py` are source-side steps living in the harness folder.**
- **`make ingest` loads the raw table itself if it is missing,** so `load-raw` and `ingest` overlap.
- **One source has three names.**
  - "Chicago": 34 live occurrences (README, `PROFILE.md`, query headers).
  - `aic`: 14, as `core.source.source_id`, `fetch_aic` and `AIC_DUMP`.
  - `artic`: 16, the dump's file name.

### Projection

- **Projection code sits in `ingest/`.** Both `core_to_*.py` files say "Project core.* …" in their own docstrings. The folder name contradicts the role.
- **The projection to Neo4j is split across two folders:** `ingest/core_to_neo4j.py` and `scripts/neo4j-load.sh`.
- **The projection to `core.artwork_doc` is in a third place:** `postgres/derived/artwork_doc.sql`. Its check is in a fourth, `tools/lab/check_artwork_doc.py`.
- **The make targets use the verb "load":** `mongo-load`, `neo4j-load`, `doc-load`. The ingest target uses "ingest", and the raw landing also "load" (`load-raw`). "Load" therefore means both raw → table and core → store.
- **`doc-load` names neither its store nor its table.** It writes `core.artwork_doc`, and "doc" could just as well mean the Mongo documents.
- **Log names follow the targets:** `mongo-load.json`, `neo4j-load.json`, `doc-load.log`. The suffixes differ (`.json` against `.log`).

### Migrations

`NNN_<what>.sql` is consistent. The gap at 004 is deliberate, but it is recorded only in the backlog and in migration 005's header.

### Queries

- **The query folders mix languages and stores.** `sql/` and `cypher/` are languages; `mongo/` is a store.
- **The runners mix them too.** `make query` is unqualified but runs Postgres only; `mongo-query` is named for its store and `cypher-query` for its language. `protocol.py` and `run-protocol.sh` use store names (`postgres`, `mongo`, `neo4j`).
- **The shells are named for their tools** (`psql`, `mongosh`, `cypher-shell`), which is consistent.
- **The prefixes `q`/`m`/`c` and the question numbers are consistent across stores.**
- **The variants use two styles.** Most are word suffixes (`q3_two_hops_local`, `q3_depth_sweep`). The two newest use a letter: `q1c_jsonb_read_model`, `q6c_rename_with_doc`.
  - The letter collides with the unit labels inside files (Q1a, Q1b, Q4c, Q6b), so "Q1c" reads as the third statement of Q1.
  - It also collides with the `c` prefix of Cypher files, so `q1c` reads like "Q1 in Cypher".
- **Mongo keeps its two Q3 variants in one file, as (a) and (b).** SQL splits them into two files. That is a different convention for the same thing.
- **`q3_depth_sweep` / `c3_depth_sweep` drop the question's name** (`two_hops`). Other variants keep it (`q3_two_hops_local`).

### Measurement harness

- `run-protocol.sh` (shell, `scripts/`) and `protocol.py` (Python, `tools/lab/`) are one tool in two folders.
- The `-all` in `results-all` and `RESULTS-all.md` only means something against the archived per-store files.

### Reports and results

- **The three per-store reports have unrelated names.**
  - `INGEST.md` names a step (source → core).
  - `DOCUMENTS.md` names a model, in the plural.
  - `GRAPH.md` names a model, in the singular.
- **The relational model has no report of its own.** `INGEST.md` plays that part.
- **Their design docs follow one pattern** (`DOCUMENT-DESIGN.md`, `GRAPH-DESIGN.md`, `RELATIONAL-DESIGN.md`). The reports don't follow it: `DOCUMENTS.md` against `DOCUMENT-DESIGN.md`.
- **Generated reports (`PROFILE.md`, `INGEST.md`) and hand-written ones (`DOCUMENTS.md`, `GRAPH.md`) look the same** at the lab root. Nothing in the name says which can be regenerated.
- **`DOCUMENTS.md` and `GRAPH.md` each hold two roles:** the projection's load report, and the session's measurements. The measurements are now repeated in `RESULTS-all.md` and in each design doc's §5.

### Design docs, ADRs, briefs

Consistent: `<MODEL>-DESIGN.md`, `ADR-NNN-<slug>.md`, `BRIEF-NN-<slug>.md`. ADRs live at the lab root (`adr/`) while briefs and findings live under `docs/`. That mirrors `metastable-lab/`, which also keeps `adr/` at its root.

### Findings

- Topic slugs, consistent.
- **`backlog.md` is not a finding:** it is a list of planned changes.
- **`constituent-id-spike.md` is specific to the Met** but doesn't say so.

### Dead, duplicated or coupled

- **The archived `RESULTS-postgres.md` and `RESULTS-mongo.md` name things that no longer exist:** `make results-postgres`, `make results-mongo`, `scripts/run-queries.sh`, `tools/lab/results_postgres.py`, `results_mongo.py`, `logs/queries/`. They are historical records, so the names stay, but none of them resolves.
- **`make ingest` duplicates `make load-raw`** when `raw.met_objects` is missing (see Source ingest).
- **`make doc-load` depends on MongoDB.** `check_artwork_doc.py` compares against Mongo's `artworks`, so building the Postgres read model fails unless the store that ADR-001 removed has been loaded. It is a coupling, not dead code, but it runs against the decision.
- **`ingest/report.py` has one caller.**
- **No target, script or file was found to be unused.**

## 3. What Chicago will add

| Role | New member | What collides or becomes ambiguous |
|---|---|---|
| Source ingest, fetch and profile | Nothing: both already cover Chicago | None |
| Source ingest, raw landing | A landing for the dump: JSON in a tarball, so not `load_raw.py`'s CSV path | `load_raw.py`, `make load-raw` and `raw.met_objects` are Met-only but unqualified, except for the table |
| Source ingest, raw → core | `aic_to_core.py` (or `chicago_to_core.py`) | **Name:** which token? Chicago, `aic` or `artic`. **Behaviour:** `met_to_core.py` empties all of `core` before loading, so the second source would wipe the first. That has to change before Chicago, whatever the names |
| Source ingest, make target | an ingest target for Chicago | `make ingest` stops meaning one thing |
| Source ingest, report | Chicago's ingest report | `INGEST.md` and `ingest/report.py` become ambiguous. The report's title is already "INGEST: the Met" |
| Findings | Chicago's findings (identity, provenance) | `constituent-id-spike.md`, `make spike` and `spike_constituents.py` don't name the Met. A Chicago identity check would have to be named `aic-…` beside an unqualified Met one |
| Migrations | Chicago's schema changes, and the title split as 004 | None in names: take the next number when written. 004 stays reserved |
| Projection | None new; every projection is rebuilt from a core that holds two sources | `DOCUMENTS.md` and `GRAPH.md` are session reports with Met-only counts; their counts become stale, their names don't collide |
| Queries | Q5 gains real rows; any Chicago-only question takes the next number (Q7) | None. The anchor (Met object 45434) stays |
| Harness | Nothing new | Not a naming issue: `results_all.py` checks against Met-only expected counts, so all 49 checks will fail once Chicago is in `core` |
| Briefs, ADRs | BRIEF-05; ADR-002 (schema evolution) | None |

## 4. Proposed scheme

**Two rules hold throughout:**

1. **A name says role and direction.** Source → core is *ingest*; core → X is *projection*.
2. **Historical records keep their names and their text.** That covers briefs, ADR text, archived results and commit messages. Only their clickable link targets are updated, which is the rule the lab already applied to briefs.

**Tokens:**

- **Source:** `core.source.source_id` is the source token: `met`, `aic`. It is already the key in the data, and `fetch.py` already uses it (`fetch_aic`).
- **Store:** the token is `protocol.py`'s: `postgres`, `mongo`, `neo4j`.
- **In-database projection:** the token is the table's name, `artwork_doc`.

| Role | Rule |
|---|---|
| Source ingest | `ingest/<source>_to_raw.py`, `ingest/<source>_to_core.py`; shared steps in `ingest/` without a source (`fetch.py`, `profile.py`, `ingest_report.py`); targets `load-raw-<source>`, `ingest-<source>`; report `INGEST-<source>.md` |
| Projection | `projection/core_to_<target>.<ext>` (Python, shell or SQL), and `projection/check_<target>.py` where there is a check; targets `project-<target>`; logs `logs/project-<target>.<ext>`; report `PROJECTION-<target>.md` |
| Migrations | unchanged: `postgres/migrations/NNN_<what>.sql` |
| Queries | unchanged folders and prefixes. Variants always as a word suffix after the question's name: `<prefix><N>_<question>[_<variant>].<ext>`. Runners named for their store: `postgres-query`, `mongo-query`, `neo4j-query` |
| Harness | `tools/lab/` holds the harness and lab utilities only: `protocol.py`, `results_all.py`, `migrate.py`, `spike_constituents.py`; `scripts/run-protocol.sh` stays |
| Reports | generated and hand-written reports keep CAPS at the lab root, named `<ROLE>-<token>.md` |
| Design docs, ADRs, briefs | unchanged |
| Findings | `docs/findings/[<source>-]<topic>.md`: a source prefix when the finding is about one source; `backlog.md` moves to `docs/backlog.md` |

### Old → new, with the references each rename touches

The live count is what would be edited, or regenerated where the file is generated. The findings count is links in findings. The historical count is mentions in briefs, ADRs and archived results: only their link targets would change.

| Old | New | Live | Findings | Historical |
|---|---|---|---|---|
| `tools/lab/load_raw.py` | `ingest/met_to_raw.py` | 5 in 3 (incl. the `import load_raw` in `met_to_core.py`) | 0 | 0 |
| `tools/lab/fetch.py` | `ingest/fetch.py` | 2 in 2 | 0 | 0 |
| `tools/lab/profile.py` | `ingest/profile.py` | 5 in 4 (`PROFILE.md` regenerated) | 0 | 0 |
| `ingest/met_to_core.py` | unchanged | 4 in 4 | 0 | 1 in 1 |
| `ingest/report.py` | `ingest/ingest_report.py` | 1 in 1 (plus the `import report`) | 0 | 0 |
| `INGEST.md` | `INGEST-met.md` | 16 in 7 | 0 | 5 in 2 |
| `make ingest` | `make ingest-met` | 4 in 3 | 0 | 1 in 1 |
| `make load-raw` | `make load-raw-met` | 4 in 2 | 0 | 0 |
| `ingest/core_to_mongo.py` | `projection/core_to_mongo.py` | 6 in 4 | 2 in 1 | 0 |
| `ingest/core_to_neo4j.py` | `projection/core_to_neo4j.py` | 5 in 3 | 0 | 0 |
| `scripts/neo4j-load.sh` | `projection/core_to_neo4j.sh` | 5 in 4 | 0 | 0 |
| `postgres/derived/artwork_doc.sql` | `projection/core_to_artwork_doc.sql` | 2 in 2 | 0 | 1 in 1 |
| `tools/lab/check_artwork_doc.py` | `projection/check_artwork_doc.py` | 1 in 1 | 0 | 1 in 1 |
| `make mongo-load` | `make project-mongo` | 9 in 4 | 0 | 3 in 2 |
| `make neo4j-load` | `make project-neo4j` | 9 in 3 | 1 in 1 | 3 in 2 |
| `make doc-load` | `make project-artwork-doc` | 8 in 7 | 0 | 3 in 1 |
| `logs/mongo-load.json` | `logs/project-mongo.json` | 1 in 1 | 0 | 0 |
| `logs/neo4j-load.json` | `logs/project-neo4j.json` | 3 in 2 | 0 | 0 |
| `logs/doc-load.log` | `logs/project-artwork-doc.log` | 2 in 1 | 0 | 0 |
| `DOCUMENTS.md` | `PROJECTION-mongo.md` | 15 in 10 (incl. 6 query headers in `queries/mongo/`) | 8 in 2 | 5 in 2 |
| `GRAPH.md` | `PROJECTION-neo4j.md` | 13 in 3 | 0 | 4 in 2 |
| `queries/sql/q1c_jsonb_read_model.sql` | `queries/sql/q1_one_artwork_jsonb.sql` | 18 in 7 (`RESULTS-all.md` regenerated) | 0 | 4 in 1 |
| `queries/sql/q6c_rename_with_doc.sql` | `queries/sql/q6_rename_party_jsonb.sql` | 27 in 6 (`RESULTS-all.md` regenerated) | 0 | 4 in 1 |
| `make query` | `make postgres-query` | 9 in 3 | 0 | 1 in 1 |
| `make cypher-query` | `make neo4j-query` | 10 in 3 | 0 | 1 in 1 |
| `docs/findings/constituent-id-spike.md` | `docs/findings/met-constituent-id-spike.md` | 10 in 6 (incl. `OUT` in `spike_constituents.py`; `INGEST.md` regenerated) | 0 | 1 in 1 |
| `docs/findings/backlog.md` | `docs/backlog.md` | 3 in 2 | 1 in 1 | 0 |
| folders `postgres/derived/`, `scripts/` (minus `neo4j-load.sh`) | `postgres/derived/` removed; `scripts/` keeps `run-protocol.sh` | (counted above) | | |

**Unchanged on purpose:**

- `queries/RESULTS-all.md` and `make results-all` (27 + 20 live references);
- `PROFILE.md` (it covers both sources);
- the query folders, prefixes and other file names;
- `make mongo-query` (already named for its store);
- every brief, the ADR, and the archived results files.

**Totals for the full scheme:** 26 renames.

| References | Count | Spread |
|---|---|---|
| Live | 193 | about 30 distinct files |
| Findings | 12 | |
| Historical, link targets only | 37 | |

The generated reports rewrite themselves once their generators are updated.

## 5. Options and a recommendation

| Question | Options | Evidence | Recommendation | What changes if yes |
|---|---|---|---|---|
| How much to rename before Chicago? | **(A)** the full scheme in §4 · **(B)** only what Chicago collides with: `INGEST.md`, `make ingest`, `load_raw.py`, `make load-raw`, `report.py`, `constituent-id-spike.md` (40 live references) · **(C)** nothing; give the Chicago files source-qualified names next to the unqualified Met ones | §3: six names become ambiguous with a second source. The projection names are inconsistent but collide with nothing | **(B) now, plus the projection move (A's `projection/` rows) as its own change.** (B) is forced by Chicago. The projection move fixes the one place where a folder contradicts the role (`ingest/core_to_*`). (C) leaves `INGEST.md` beside `INGEST-aic.md` forever | Chicago's brief starts from unambiguous names; the projection move is 51 live references in one commit (79 with the two report renames) |
| Source token | `aic` (core's `source_id`) · `chicago` (the prose name) · `artic` (the dump's file name) | `aic` is the key in `core.source` and in `fetch.py`; "Chicago" dominates the prose (34 live) | **`aic` in file names, targets and tables; "Chicago" in prose** | One token per kind of text; no data change |
| Projection verb | `project-<target>` · keep `<store>-load` · `build-<target>` | "load" today means both raw → table and core → store (§2) | **`project-<target>`**: it is the role's name in the lab's own docstrings and ADR | Three targets, three log names |
| Per-store reports | rename to `PROJECTION-<target>.md` · keep `DOCUMENTS.md` and `GRAPH.md` · split each into a projection report and a session record | Both files hold two roles; their measurements are already in `RESULTS-all.md` and in each design doc's §5 | **Rename, don't split.** The measurement sections are the session's record and can stay inside, marked as such | 28 live references plus 8 in findings; 6 Mongo query headers |
| Query folders by store or language | keep `sql/`, `mongo/`, `cypher/` · rename to `postgres/`, `mongo/`, `neo4j/` | The folders were reorganized days ago (75 live references to `sql/q…` and `cypher/c…`) | **Keep the folders; rename only the two runners** that break the store rule (`query`, `cypher-query`) | 19 live references, no file moves |
| Variant suffix for q1c, q6c | `_jsonb` word suffix · keep the letters | The letters collide with unit labels (Q4c) and with the Cypher prefix | **`_jsonb`**, matching `q3_two_hops_local` | 45 live references, mostly regenerated |
| Raw-landing location | move `fetch.py`, `profile.py`, `load_raw.py` to `ingest/` · leave them in `tools/lab/` | `met_to_core.py` already imports `load_raw` across folders | **Move `load_raw.py` (as `met_to_raw.py`) with (B).** Move `fetch.py` and `profile.py` with the projection change, or leave them: they don't collide | Removes the lab's only import across folders |
| Behaviour change in `met_to_core.py` (empties all of `core`) | delete only `source_id = 'met'` rows before loading · keep, and load Chicago second | Not a naming issue, but Chicago can't be added without it (§3) | **Fix it in Chicago's brief, not as part of a rename** | Deletes scoped by source; the ingest becomes rerunnable per source |

## References

- PostgreSQL documentation, "CREATE TABLE" (`core.source`'s key is the source token proposed here). <https://www.postgresql.org/docs/19/sql-createtable.html>
- GNU Make manual, "Phony Targets". <https://www.gnu.org/software/make/manual/html_node/Phony-Targets.html>
- Art Institute of Chicago, API data dump (the `artic-api-data` file name). <https://github.com/art-institute-of-chicago/api-data>

## Changelog

- **2026-12-25**: Created at commit 691fccb. Read-only: no file, target or link was changed.
