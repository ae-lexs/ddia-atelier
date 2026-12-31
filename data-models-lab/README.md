# data-models-lab

**Question:** for one domain, museum collections, what does each data model (relational in Postgres, document in MongoDB, property graph in Neo4j) make easy, painful or impossible to express, and what does a schema change cost in each? Companion to *Designing Data-Intensive Applications* (2nd ed.), chapters 3 and 5.

**Primary source:** Michael Stonebraker and Andrew Pavlo, "What Goes Around Comes Around... And Around...", *SIGMOD Record* 53(2), 2024.

## Start here

**In short:** one museum artwork, stored as tables, as a document and as a graph. You'll read it, follow its links, rename its donor and change its schema, and see who pays each time.

| I want to… | Go to | Needs |
|---|---|---|
| Understand it by doing | **[Walkthrough](docs/WALKTHROUGH.md)** | about 40 minutes, after 10 to 15 minutes of loading |
| See the idea in pictures | [Chapter 3 lecture](docs/pdf/ch3-five-concepts.pdf) and [making outside data ours](docs/pdf/ch3-making-outside-data-ours.pdf), PDF snapshots | nothing |
| Know what was decided, and why | [ADR-001](adr/ADR-001-data-model-selection.md), which model; [ADR-002](adr/ADR-002-schema-evolution.md), how it changes; [ADR-003](adr/ADR-003-one-meaning-for-external-data.md) how outside data gets one meaning | nothing |
| Check the numbers | [`RESULTS-all.md`](reports/RESULTS-all.md), [`EVOLUTION-LEDGER.md`](reports/EVOLUTION-LEDGER.md) | nothing |
| Run the experiments | [Run it](#run-it) | Docker with about 8 GB of memory; 465 MB download |

## Status

Phase 2 is done: the Art Institute of Chicago joined the Met in every store, by seven measured schema changes. [ADR-001](adr/ADR-001-data-model-selection.md) (data model selection), [ADR-002](adr/ADR-002-schema-evolution.md) (schema evolution) and [ADR-003](adr/ADR-003-one-meaning-for-external-data.md) (one meaning for outside data) are accepted.

The credit-line defect left open in chapter 3 was fixed with chapter 5's practice, comparing old and new on every record: [`REPARSE-credit-v2.md`](reports/REPARSE-credit-v2.md), [evolution-lab](../evolution-lab/README.md#what-transfers).

## Concepts and readings

The [chapter 3 lecture](docs/pdf/ch3-five-concepts.pdf) covers data independence, schema ownership, absorption, a narrow query surface and the cost of evolution. A [second, shorter one](docs/pdf/ch3-making-outside-data-ours.pdf) covers how outside data gets one meaning: the parser, its hidden losses, and the way back. Each design doc's §7 lists the sources behind each design move. The papers are under [Readings](#readings).

## Method

Each model is designed by its own method for the same questions over the same cleaned facts (`core.*`). The document store and the graph are projections of `core.*`, rebuilt from it. The method and the fairness rule are in [`docs/README.md`](docs/README.md). Every query is measured under [protocol v1](../docs/measurement-protocol.md), profile A. **Deviation:** the generator prints a p95 of 10 warm runs, which v1 doesn't count as a tail.

## Environment and baseline

| Resource | Value | How measured |
|---|---|---|
| CPUs | 10 | `docker info`, recorded by the harness in `environment.txt` |
| VM memory | 8,321,712,128 bytes (≈7.75 GiB) | as above |
| Container limits | 3 GiB memory each for Postgres, MongoDB and Neo4j; no CPU limits | `compose.yaml` |
| Engine memory | Postgres `shared_buffers` 1 GB; WiredTiger cache 1 GiB; Neo4j page cache 1 GiB, heap 1 GiB | `compose.yaml`, read back by the harness |
| Measured | 2026-12-26, with the run behind `reports/RESULTS-all.md` | [`runs/protocol-20261226/environment.txt`](runs/protocol-20261226/environment.txt) |

Postgres also reads through the OS page cache inside its limit. The budget bounds that structural difference but can't remove it.

| Piece | Version |
|---|---|
| Postgres | 19.0 |
| MongoDB | 9.0.9 |
| Neo4j | 2026.11.0 Community |
| Tools image | Python 3.15.3, uv 0.14.0; `psycopg`, `pymongo`, `neo4j`, `polars`, locked in `tools/uv.lock` |

**Host dependencies:** none beyond Docker and `make`. Only Neo4j's ports (7474, 7687) are published, on 127.0.0.1.

## Run it

From an empty checkout, run the first six commands in order.

| Command | What it does |
|---|---|
| `make up` | Start Postgres, MongoDB and Neo4j, wait until healthy, build the tools image; output in `logs/` |
| `make fetch-data` | Download the Met (~340 MB) and Chicago (~125 MB) into `data/raw/`; `FORCE=1` downloads again |
| `make migrate` | Apply `postgres/migrations/*.sql`, each once |
| `make ingest` | Load every source into `core.*`: the Met, then Chicago; lands the raw tables first if they are missing |
| `make project` | Rebuild MongoDB, Neo4j and `core.artwork_doc` from `core.*` |
| `make results-all` | Run every query in all three stores into `reports/RESULTS-all.md` (about 25 min) |
| `make down` / `make reset` | Stop, keeping the volumes / stop and delete them |
| `make ps`, `make logs` | Services and their health; the three databases' logs |
| `make query FILE=queries/<store>/<file>` | Run one query file in its store, chosen by extension |
| `make psql`, `make mongosh`, `make cypher-shell` | A shell in each database; Neo4j browser at <http://127.0.0.1:7474> |
| `make profile`, `make profile-aic` | Profile the raw files; profile Chicago against `core.*` |
| `make check-credit CANDIDATE=v2` | Check a credit-line parser version before applying it; changes no data |
| `make rollback-credit TO=v1` | Go back to an earlier parser version: prints what it loses and applies it; then `make project` |
| `make ingest-met`, `make ingest-aic`, `make ingest-met-raw`, `make ingest-aic-raw`, `make reparse-credit` | The parts of `make ingest` |
| `make project-mongo`, `make project-neo4j`, `make project-artwork_doc`, `make check-artwork_doc-vs-mongo` | The parts of `make project` |
| `make ledger-event EVENT=… READERS=… CMD="…"` | One measured schema change: Q1 readers every 100 ms while `CMD` runs |
| `make spike-met` | Re-run the Met constituent ID spike from its cache |
| `make lock` | Re-resolve `tools/uv.lock` |

## Working agreement

| Artifact | Written by |
|---|---|
| Briefs (`docs/briefs/`), including phase 2's decisions D1–D7 | Alexis |
| Relational model v1 (`001_core_schema.sql`, `docs/RELATIONAL-DESIGN.md`) | Alexis (BRIEF-02) |
| Document and graph designs (`docs/DOCUMENT-DESIGN.md`, `docs/GRAPH-DESIGN.md`) | given to Claude to implement as written (BRIEF-03, BRIEF-04); who drafted them is not recorded |
| The queries (`queries/`) | Claude |
| Predictions | 2 partly filled blocks (`q1_one_artwork.sql`, `q2_same_donor.sql`), pending Alexis's confirmation; the rest were never written |
| Ingest, projections, migrations 002–007, harness, reports, findings | Claude |
| ADR-001, ADR-002 | not recorded |
| ADR-003 | drafted by Claude from Alexis's outline; accepted by Alexis on 2026-12-31, with edits |
| The chapter 3 lecture | not recorded |
| The second chapter 3 lecture, on outside data | Claude, in the chat |
| The walkthrough | Claude |

## Data

| Dataset | Source | License | Status |
|---|---|---|---|
| The Met, `MetObjects.csv` | [metmuseum/openaccess](https://github.com/metmuseum/openaccess), from the Git LFS media URL, checked against the pointer's sha256 | CC0 | landed in `raw.met_objects`, loaded into `core.*` ([INGEST-met](reports/INGEST-met.md)) |
| Art Institute of Chicago, `artic-api-data.tar.bz2` | the bulk dump linked from [art-institute-of-chicago/api-data](https://github.com/art-institute-of-chicago/api-data) | CC0, except `description` (CC BY 4.0) and the `places` endpoint (CC BY 4.0, Getty data under ODC-By) | landed in `raw.aic_*`, loaded into `core.*` ([INGEST-aic](reports/INGEST-aic.md)); `description` and `places` are never loaded |

`raw.*` is the schema-on-read zone. The Met CSV lands as text, one column per header field, keyed by its position in the file (`load_row`). Chicago lands as one `jsonb` document per record. `data/raw/MANIFEST.json` records each file's URL, date, size and sha256.

## Layout

```
.
├── compose.yaml, Makefile, .env.example   # three databases and a tools container
├── tools/                # the tools image (uv) and the harness: protocol, migrate, results, reader loop
├── ingest/               # source → raw → core.*, one module per source and step
├── projection/           # core.* → MongoDB, Neo4j, core.artwork_doc
├── postgres/migrations/  # the relational model, 001–007
├── queries/              # one folder per store, one stem per question
├── scripts/              # the protocol run, the ledger event runner
├── reports/              # every result: PROFILE, INGEST, PROJECTION, REPARSE, EVOLUTION-LEDGER, RESULTS-all; archive/
├── runs/                 # the raw runs the reports cite
├── adr/                  # ADR-001 to ADR-003
├── docs/                 # WALKTHROUGH.md, design docs and their index, briefs/, findings/, backlog, pdf/
└── data/raw/, logs/      # downloads and scratch output (git-ignored)
```

## Results

- Q1–Q6 run in all three stores under one protocol, with both sources, and every count check matches across the stores: [`reports/RESULTS-all.md`](reports/RESULTS-all.md), raw run in [`runs/protocol-20261226/`](runs/protocol-20261226/).
- The three models side by side, without numbers: [`docs/README.md`](docs/README.md#the-three-models-compared).
- Seven schema changes, each measured per store. The expensive change was rebuilding the derived copies, and shadow-then-swap removed the readers' wait: [`reports/EVOLUTION-LEDGER.md`](reports/EVOLUTION-LEDGER.md), raw events in [`runs/ledger-20261226/`](runs/ledger-20261226/).
- Each load and projection, with its count checks: [`reports/`](reports/) (`INGEST-*`, `PROJECTION-*`, `PROFILE*`, `REPARSE-credit`).
- Session 3's per-store results, superseded: [`reports/archive/`](reports/archive/).

## Decisions

- [ADR-001](adr/ADR-001-data-model-selection.md): Postgres alone, a normalized core plus a JSONB read model; a graph projection only on a measured trigger.
- [ADR-002](adr/ADR-002-schema-evolution.md): schema-on-write in the core, schema-on-read at two edges, projections rebuilt shadow-then-swap, reader logic versioned.
- [ADR-003](adr/ADR-003-one-meaning-for-external-data.md): other organizations' data gets its meaning in one parser, and what the parser can't read is marked. The marks are decided, not built; the way back to an earlier version is built and rehearsed.

## Findings

[`docs/findings/README.md`](docs/findings/README.md). Planned schema changes are in [`docs/backlog.md`](docs/backlog.md).

## Lectures

- [Chapter 3: five concepts, measured](docs/pdf/ch3-five-concepts.pdf). The PDF is a snapshot of an interactive page, in its default state.
- [Chapter 3: making other people's data ours](docs/pdf/ch3-making-outside-data-ours.pdf). A snapshot too.

## If I came back

- `make down` keeps the three volumes, so `make up` brings the loaded data back. After `make reset`, rebuild with `make migrate ingest project` (`data/raw/` is kept).
- `data/raw/` is git-ignored; `make fetch-data` downloads it again (about 465 MB).
- A protocol run writes to the git-ignored `logs/protocol/`. Copy it to `runs/<run-id>/` when a report cites it.
- Still open: marking what the parser can't understand ([ADR-003](adr/ADR-003-one-meaning-for-external-data.md), decision 4, not built); a credit-line parser v3, funds typed as persons, provenance notes and a version column for them, the title rule written twice, and case-sensitive terms ([backlog](docs/backlog.md)); the unmeasured Mongo and Neo4j shadow rebuilds (ADR-002 §7).
- Neo4j's alias-based swap needs Enterprise; the lab runs Community.

## References

### Readings

- E. F. Codd. "A Relational Model of Data for Large Shared Data Banks." *Communications of the ACM*, 1970. <https://doi.org/10.1145/362384.362685>
- Martin Fowler. "Schemaless Data Structures." 2013. <https://martinfowler.com/articles/schemaless/>
- Michael Stonebraker, Andrew Pavlo. "What Goes Around Comes Around... And Around..." *SIGMOD Record*, June 2024. <https://db.cs.cmu.edu/papers/2024/whatgoesaround-sigmodrec2024.pdf>
- Nathan Bronson et al. "TAO: Facebook's Distributed Data Store for the Social Graph." *USENIX ATC '13*. <https://www.usenix.org/conference/atc13/technical-sessions/presentation/bronson>
- Shlomi Noach. "gh-ost: GitHub's online schema migration tool for MySQL." GitHub blog, 2016. <https://github.blog/news-insights/company-news/gh-ost-github-s-online-migration-tool-for-mysql/>

### Other sources

- Martin Kleppmann and Chris Riccomini, *Designing Data-Intensive Applications*, 2nd ed., O'Reilly, chapters 3 and 5.
- The Metropolitan Museum of Art, Open Access: <https://github.com/metmuseum/openaccess>
- Art Institute of Chicago, API data dump: <https://github.com/art-institute-of-chicago/api-data>; API docs: <https://api.artic.edu/docs>
- PostgreSQL `COPY` (`FORCE_NOT_NULL`): <https://www.postgresql.org/docs/current/sql-copy.html>
- MongoDB, `mongosh --file`: <https://www.mongodb.com/docs/mongodb-shell/write-scripts/>; multikey indexes: <https://www.mongodb.com/docs/manual/core/indexes/index-types/index-multikey/>
- Martin Fowler, CQRS: <https://martinfowler.com/bliki/CQRS.html>
- Neo4j, `neo4j-admin database import`: <https://neo4j.com/docs/operations-manual/current/tools/neo4j-admin/neo4j-admin-import/>; `cypher-shell`: <https://neo4j.com/docs/operations-manual/current/tools/cypher-shell/>

## Changelog

- **2026-12-31**: Second chapter 3 lecture updated: going back to an earlier version.
- **2026-12-31**: `make rollback-credit`, rehearsed to v1 and forward to v2 ([`runs/rollback-20261231/`](runs/rollback-20261231/)).
- **2026-12-31**: ADR-003 accepted; ADR-001 and ADR-002 clarified; `make check-credit` prints parties gained; second chapter 3 lecture.
- **2026-12-31**: ADR-003 proposed; the walkthrough gets an optional step for `make check-credit`; Status and open work updated.
- **2026-12-31**: Credit-line parser v2, checked before it was applied (`make check-credit`); v1's losses corrected to 8 artworks, 4 of them fixed.
- **2026-12-29**: The HTML pages are removed; the lectures are PDF snapshots.
- **2026-12-29**: `make lecture-pdf` removed; the committed PDFs stay.
- **2026-12-29**: Primary source named.
- **2026-12-29**: "Start here" at the top; working agreement below "Run it"; `make logs`.
- **2026-12-29**: `make ingest` lands Chicago's raw tables if they are missing, so it works from an empty checkout.
- **2026-12-29**: `docs/WALKTHROUGH.md`.
- **2026-12-29**: Readings for chapter 3 added, separated from other sources; "Run it" as one table.
- **2026-12-26**: README to the lab template; results in `reports/`, raw runs in `runs/`, `compose.yaml`, `make ledger-event`; empty PREDICTIONS and RESULT blocks removed.
- **2026-12-26**: Chapter 3 concepts lecture, HTML and PDF; `make lecture-pdf` (2febcf5).
- **2026-12-26**: ADR-002, schema evolution (2d6f379); `artwork_doc` rebuilt shadow-then-swap (5bc9a7e).
- **2026-12-26**: Q1–Q6 rerun with both sources and a Chicago anchor (99bb7b9).
- **2026-12-26**: Re-projection of `artwork_doc`, Mongo and Neo4j from both sources (0695042).
- **2026-12-26**: Credit-line parser v1, Met and Chicago reparsed in place (5d75414).
- **2026-12-26**: Chicago into `core.*` (bbae955); provenance events (006549f); `artwork.extra` (8c444bc); identity crosswalk (469bb3d).
- **2026-12-26**: Migration 004, the title split (06e0fdf).
- **2026-12-26**: Ledger reader loop and event runner (5fe9552).
- **2026-12-26**: Chicago profiled against the schema (70890a9); landed raw (22be938).
- **2026-12-26**: Ingest scoped by source; expected counts per source (d7600f8).
- **2026-12-25**: `artwork_doc` checked against `core.*`, not Mongo (e53efe6).
- **2026-12-25**: One naming scheme: ingest, projection, queries by store (ba4290a).
- **2026-12-25**: ADR-001 final: Neo4j conditional (691fccb); absorption test (72caf88); first draft (a0687a5).
- **2026-12-25**: Fairness fixes: equal memory budget, Q4 indexes, full m3b and m6 b′ timing (79d8e82).
- **2026-12-25**: One harness for all three stores; session 3 harness retired (790f6b0).
- **2026-12-25**: Timing uninstrumented, profiling separate; `:Party(name)` index (a9f6d2e).
- **2026-12-25**: Session 4: Neo4j load, Cypher queries, the depth sweep, one protocol (40feea3).
- **2026-12-25**: Design docs share one skeleton; `RELATIONAL-DESIGN.md` (235b0b1).
- **2026-12-25**: Session 3: the Mongo projection and its queries (a41cbd0); relational phase closed (b408971).
- **2026-12-25**: `make query` and the five baseline queries (9579773).
- **2026-12-25**: Places of disagreeing rows skipped; `make up` logged (d15f26d).
- **2026-12-25**: Session 2: migration 002, Met ingest, constituent ID spike (058294c).
- **2026-12-23**: Setup, raw Met landing, `PROFILE.md`, relational model v1 (98e1549).
