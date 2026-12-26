# EVOLUTION LEDGER: what each schema change cost, per store

Brief 05b ([`BRIEF-05b-aic-decisions.md`](../docs/briefs/BRIEF-05b-aic-decisions.md)). One section per change, in the order applied; one row per store. Each change is its own commit.

## How it is measured

- **Availability:** [`scripts/ledger-event.sh`](../scripts/ledger-event.sh) runs the change between 5 s of baseline and 5 s after, while [`tools/lab/reader_loop.py`](../tools/lab/reader_loop.py) issues each store's own Q1 for the Met anchor (object 45434) every 100 ms.
  - The readers are `pg_doc` (the JSONB read, which also reads `core.artwork` to find the id), `pg_core` (Q1b, assembled from `core.*`), `mongo` (m1) and `neo4j` (c1).
  - The loop is closed: a read that blocks delays the next, so its latency is the block.
  - The table gives the reads during the change: how many, the slowest, and the counts over 1 s, failed and empty.
  - The raw summaries are in `logs/ledger/<event>.json`.
- **Apply time:** the migration's own time (`tools/lab/migrate.py` prints it from 006 on), the ingest or backfill's phases, or the rebuild's wall time.
- **Lines changed, by kind:** `git diff --numstat` of the change's commit, grouped as migration, ingest, projection, query, harness and docs.
- **Projections:** the projections' code changes with each change, but `artwork_doc`, Mongo and Neo4j are rebuilt once, in the last step (re-projection). Their rows say "code only" until then.

**Clarifications agreed before starting (2026-12-26):**
- D5 renames `title` to `title_display`, so every reader breaks loudly.
- D2 records the match basis in a new `core.constituent_source_id.match_basis`. Constituents keep their own basis.
- Query files are changed only where a change breaks them, and every such edit is listed here. The Chicago anchor is a harness substitution, not a new file.

## Change 1 · D5, migration 004: the title is two attributes

`artwork.title` becomes `title_display`, and `title_original` is added for every source. The Met's reader rule splits at the first `|`. Chicago (loaded later) keeps its title as `title_display`.

| Store | What changed | Lines, by kind | Apply time | Availability while applying | Enforced by the store / left to code | Broke, and the fix |
|---|---|---|---|---|---|---|
| Postgres core | [`004_title_split.sql`](../postgres/migrations/004_title_split.sql): `RENAME COLUMN`, `ADD COLUMN`, one `UPDATE` of 9,579 Met rows, all in one transaction. `met_to_core.py`: the same rule (`title_parts`) for future loads | migration +26; ingest +10/−2 | The exclusive lock held about 0.81 s, as seen by the readers. The migration had no timer yet; the runner's 2.06 s includes starting the container | `pg_doc`: 14 reads, slowest 807.7 ms; `pg_core`: 14 reads, slowest 812.9 ms. 0 over 1 s, 0 failed, 0 empty. The rename's `ACCESS EXCLUSIVE` lock made the JSONB read wait too, through its subquery on `core.artwork` | **Store:** the column names; a reader of `title` fails at once. **Code:** which part of a packed cell is "original". The rule lives in the migration and in the ingest, and nothing ties them together. Checked here: a Met re-ingest gives the same 9,579 originals with the same md5 as the backfill | **`queries/postgres/q2_same_donor.sql`:** `ERROR: column a2.title does not exist`. Fix (2 lines): `english_title_if_packed` reads `title_display` when `title_original` is set, and `title` is `title_display AS title`. **Also broken, fixed in the same commit:** the three projections, below |
| `artwork_doc` | [`core_to_artwork_doc.sql`](../projection/core_to_artwork_doc.sql) reads `title_display` and `title_original` and no longer splits `|` | projection +3/−3 | Code only. A verification rebuild ran: 504,013 documents, the check against `core.*` 0 of 4,733 different | Code only | **Store:** nothing; `doc` is unchecked `jsonb`. **Code:** the shape `title {display, original, english}`. `title.display` loses the packed original for 9,579 documents at the next rebuild | `title` → `title_display` in the SQL |
| Mongo | [`core_to_mongo.py`](../projection/core_to_mongo.py) reads both columns. It no longer splits; `english` is the display when an original exists | projection +5/−8; check +1/−1 | Code only | Code only | **Store:** nothing changes, and the collection takes any shape. **Code:** the same document shape as before. `title.display` changes value for 9,579 documents | The `a.title` column in the projection's query |
| Neo4j | [`core_to_neo4j.py`](../projection/core_to_neo4j.py): the export reads `title_display` and `title_original`, which were already its property names | projection +1/−2 | Code only | Code only | **Store:** nothing; properties are schemaless. **Code:** the property names | The `title` column in the export query |

## Change 2 · D2, migration 006: identity across sources

`identity_basis` gains `name_dates` and `source_key`. `core.constituent_source_id`, unused since 001, becomes the crosswalk: one row per source agent, with `match_basis`. The merge itself runs in the Chicago ingest (change 5).

| Store | What changed | Lines, by kind | Apply time | Availability while applying | Enforced by the store / left to code | Broke, and the fix |
|---|---|---|---|---|---|---|
| Postgres core | [`006_identity_crosswalk.sql`](../postgres/migrations/006_identity_crosswalk.sql): drop and re-add the CHECK (which revalidates 63,076 constituents), add `match_basis` with its own CHECK, add an index. [`scoped.py`](../ingest/scoped.py): a constituent is an orphan only if no crosswalk row references it either | migration +23; ingest +3/−1 | 0.039 s | `pg_doc`: 11 reads, slowest 4.3 ms; `pg_core`: 11 reads, slowest 19.2 ms. 0 over 1 s, 0 failed, 0 empty | **Store:** the closed list of bases, on both tables; one crosswalk row per (source, source id) through the primary key; the crosswalk's foreign key. **Code:** the merge rule (name, birth and death equal, a single candidate), and that a merged agent keeps the existing basis | None. One latent bug was found and fixed before it could fire: without the crosswalk clause, a Met reload would have deleted every Chicago constituent no artwork uses. It is tested in change 5 |
| `artwork_doc` | Nothing | 0 | — | — | **Store:** nothing. **Code:** `constituents[].identity_basis` takes the new values as they come | None |
| Mongo | Nothing. The crosswalk isn't projected; no question reads it | 0 | — | — | As `artwork_doc` | None |
| Neo4j | Nothing. `Constituent.identity_basis` is a free property; the crosswalk isn't projected | 0 | — | — | **Store:** nothing. **Code:** the values | None |

## References

- Martin Kleppmann and Chris Riccomini, *Designing Data-Intensive Applications*, 2nd ed., ch. 2 (schema-on-read against schema-on-write) and ch. 5 (encoding and evolution).
- PostgreSQL 19 documentation, `ALTER TABLE` (lock levels of `RENAME COLUMN`, `ADD COLUMN`, `ADD CONSTRAINT`). <https://www.postgresql.org/docs/19/sql-altertable.html>
- PostgreSQL 19 documentation, "Explicit Locking" (`ACCESS EXCLUSIVE`). <https://www.postgresql.org/docs/19/explicit-locking.html>
- GitHub, gh-ost: triggerless online schema migrations. <https://github.com/github/gh-ost>

## Changelog

- **2026-12-26**: Change 2 (D2, migration 006).
- **2026-12-26**: Change 1 (D5, migration 004).
