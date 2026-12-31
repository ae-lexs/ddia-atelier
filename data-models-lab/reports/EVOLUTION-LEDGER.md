# EVOLUTION LEDGER: what each schema change cost, per store

Brief 05b ([`BRIEF-05b-aic-decisions.md`](../docs/briefs/BRIEF-05b-aic-decisions.md)). One section per change, in the order applied; one row per store. Each change is its own commit.

## Summary

Seven changes, seven commits. 140,380 Chicago artworks joined 504,013 from the Met in every store, and **all 62 result checks match across the three stores**, for both sources and both anchors.

| Change | Postgres core | `artwork_doc` | Mongo | Neo4j | Query files broken |
|---|---|---|---|---|---|
| 1 · D5 title split (004) | rename + add + backfill, 0.81 s slowest read | code | code | code | `q2_same_donor.sql` (column renamed) |
| 2 · D2 identity crosswalk (006) | DDL, 0.039 s | — | — | — | — |
| 3 · D6 `extra jsonb` (007) | DDL, 0.006 s | code | code; nothing to change in the store | code; nested values become JSON strings | — |
| 4 · D7 provenance | no DDL (table since 001) | code | code | code + 4 import files | `q5_provenance.cypher` (`OWNED_BY` placeholder) |
| 5 · Chicago ingest | 206.8 s at host load ≈11 (54.9 s quiet), slowest read 115 ms | — | — | — | — |
| 6 · D3 parser v1 + reparse | 17.8 s in one transaction, slowest read 20.8 ms | — | — | — | — |
| 7 · Re-projection | — | **readers blocked 96.6 s** (`TRUNCATE` lock); **7b shadow swap: slowest read 34.1 ms, +1,341 MB at peak** | **299 empty reads**, unindexed until rebuilt | **offline**; a 93.8 s read that failed (`BookmarkTimeout`) | the hardcoded Met totals in `core_to_neo4j.py` |
| The rerun (below) | — | — | — | — | `q6_rename_party.sql` (FK), `q3_two_hops.js` (hardcoded totals) |

What it shows:
- **A schema change costs little where the store has a schema.** Postgres's migrations applied in milliseconds without blocking reads, and the store checked their meaning (CHECKs, keys, foreign keys).
- **Rebuilding a projection costs a lot.** Each derived store is replaced wholesale, and each fails differently while it happens: one blocks, one reads empty, one goes offline.
- **Mongo and Neo4j accepted every new field with no change, and checked none.** Their schema is the projection code: the clash checks, the property naming, the `NEXT` order.
- **The one integrity surprise was caught by Postgres.** A Chicago provenance event cites the Met's `Mrs. H. O. Havemeyer`. The foreign key refused a merge that forgot it. Mongo would have left a dangling `party_key`.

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
| Postgres core | [`006_identity_crosswalk.sql`](../postgres/migrations/006_identity_crosswalk.sql): drop and re-add the CHECK (which revalidates 63,076 constituents), add `match_basis` with its own CHECK, add an index. [`scoped.py`](../ingest/scoped.py): a constituent is an orphan only if no crosswalk row references it either | migration +23; ingest +4/−2 | 0.039 s | `pg_doc`: 11 reads, slowest 4.3 ms; `pg_core`: 11 reads, slowest 19.2 ms. 0 over 1 s, 0 failed, 0 empty | **Store:** the closed list of bases, on both tables; one crosswalk row per (source, source id) through the primary key; the crosswalk's foreign key. **Code:** the merge rule (name, birth and death equal, a single candidate), and that a merged agent keeps the existing basis | None. One latent bug was found and fixed before it could fire: without the crosswalk clause, a Met reload would have deleted every Chicago constituent no artwork uses. It is tested in change 5 |
| `artwork_doc` | Nothing | 0 | — | — | **Store:** nothing. **Code:** `constituents[].identity_basis` takes the new values as they come | None |
| Mongo | Nothing. The crosswalk isn't projected; no question reads it | 0 | — | — | As `artwork_doc` | None |
| Neo4j | Nothing. `Constituent.identity_basis` is a free property; the crosswalk isn't projected | 0 | — | — | **Store:** nothing. **Code:** the values | None |

## Change 3 · D6, migration 007: `artwork.extra jsonb`, a schema-on-read extension

The fields of a source that no question reads go in one `jsonb` object per artwork, and none is promoted to a column. This is the relational–document hybrid. Chicago fills it in change 5.

| Store | What changed | Lines, by kind | Apply time | Availability while applying | Enforced by the store / left to code | Broke, and the fix |
|---|---|---|---|---|---|---|
| Postgres core | [`007_artwork_extra.sql`](../postgres/migrations/007_artwork_extra.sql): `ADD COLUMN extra jsonb`, nullable, no default, so no rewrite | migration +13 | 0.006 s | `pg_doc`: 11 reads, slowest 5.1 ms; `pg_core`: 11 reads, slowest 3.7 ms. 0 over 1 s, 0 failed, 0 empty | **Store:** that each value is valid JSON. **Code:** everything else (which keys, their types, whether any is present). A misspelt key or a number written as a string goes in unchallenged | None |
| `artwork_doc` | [`core_to_artwork_doc.sql`](../projection/core_to_artwork_doc.sql): `doc || coalesce(extra, '{}')`, so extra keys are top-level fields | projection +1 | Code only | Code only | **Store:** nothing. **Code:** `||` lets the right side win, so a clash would silently replace a modelled field. The Mongo assembly refuses a clash, and the core-based check compares against it | None |
| Mongo | [`core_to_mongo.py`](../projection/core_to_mongo.py): extra keys merged as plain fields; a clash with a modelled field stops the projection | projection +7/−3 | Code only | Code only | **Store:** nothing had to change to accept the new fields; the collection takes any shape. **Unchecked:** names, types and presence, for every reader to cope with | None |
| Neo4j | [`core_to_neo4j.py`](../projection/core_to_neo4j.py) `with_extra`: one `Artwork` property per extra key, the header built from the keys present | projection +16 | Code only | Code only | **Store:** nothing had to change; properties are schemaless. **But:** a property holds only a scalar or a list of scalars, and the bulk importer's header must name every column. So the code exports every extra value as text, and a nested value as its JSON. **Unchecked:** the types (all strings) and the names. The code checks that the names are valid property names and don't clash | None |

## Change 4 · D7: provenance as ordered events

Each `;`-separated segment of a provenance text becomes one event. [`ingest/provenance.py`](../ingest/provenance.py) holds the rules: `seq`; `owner_text` always kept; years taken from outside parentheses and brackets; and a party only on an exact match of the segment's leading name with exactly one party. Chicago's texts are parsed in change 5; the Met has none.

| Store | What changed | Lines, by kind | Apply time | Availability while applying | Enforced by the store / left to code | Broke, and the fix |
|---|---|---|---|---|---|---|
| Postgres core | No DDL: `provenance_event` (seq, owner_text, start_year, end_year, nullable party_id) has been in the schema since 001, designed ahead for this. The parser module is new | ingest +42 | — (filled in change 5) | — | **Store:** order unique per artwork (primary key `artwork_id, seq`); `owner_text` NOT NULL; `party_id` must exist. **Code:** what a segment is, which year counts, what "the owner" is, and that a resolved name is unambiguous | None: `q5_provenance.sql` was written against this table |
| `artwork_doc` | `provenance[]`, embedded and ordered by `seq` | projection +5/−1 | Code only | Code only | **Store:** nothing. **Code:** the order (the array's), and that `party_key` points at a party | None |
| Mongo | `provenance[]`, as `artwork_doc` | projection +6/−2 | Code only | Code only | **Store:** nothing. **Code:** as `artwork_doc` | None: `q5_provenance.js` was written for `provenance[]` |
| Neo4j | `:OwnershipEvent` nodes with `OF`, `BY` (when resolved) and `NEXT`; a uniqueness constraint on `event_id`; four new import files; counts checked against `core` | projection +19/−1 | Code only | Code only | **Store:** `event_id` unique. **Code:** that `NEXT` follows `seq` with no gaps or forks, and that each event has exactly one `OF`. Nothing in the store stops two `NEXT`s leaving one event | **`queries/neo4j/q5_provenance.cypher`:** it read `OWNED_BY`, a placeholder type that never existed. Fix: both statements now read `(a)<-[:OF]-(e:OwnershipEvent)`, with `OPTIONAL MATCH (e)-[:BY]->(p)` for the owner. The header comment was updated |

## Change 5 · The Chicago ingest: `raw.aic_*` → `core.*`

[`ingest/aic_to_core.py`](../ingest/aic_to_core.py) (`make ingest-aic`, now part of `make ingest`) applies D1, D2, D4, D6 and D7 and uses the shared v0 credit-line parser. It writes [`reports/INGEST-aic.md`](INGEST-aic.md), and the numbers are read in the finding [`aic-ingest-decisions.md`](../docs/findings/aic-ingest-decisions.md). The run loaded 140,380 artworks, 17,047 crosswalk rows (2,696 merged, 14,351 `source_key`), 122,233 artist links, 135,955 place links, 909,316 term links, 114,283 acquisitions and 108,609 provenance events.

| Store | What changed | Lines, by kind | Apply time | Availability while applying | Enforced by the store / left to code | Broke, and the fix |
|---|---|---|---|---|---|---|
| Postgres core | Ingest only, no DDL. The Makefile has the target, and the `ingest` umbrella now runs Met then Chicago | ingest +327; harness +5/−2; report +159/−5 (`INGEST-aic.md` new, `INGEST-met.md` timings); docs +44/−2 | **206.8 s** (231.6 s wall, container start included) with the committed code, at a host load average of ≈11. A first run at low load took 54.9 s (69.9 s wall). It differed only in normalizing whitespace inside stored text, which was reverted (finding, item 6) | Committed code: `pg_doc` 2,266 reads, slowest 115.2 ms; `pg_core` 2,263 reads, slowest 114.8 ms. First run: 690 reads each, slowest 51.3 and 78.6 ms. Both runs: 0 over 1 s, 0 failed, 0 empty. Met reads ran throughout: the load is COPY in short transactions, and no lock outlived a batch | **Store:** `identity_basis` and `match_basis` within their six values (006); one crosswalk row per source key; every link, event and crosswalk row points at a row that exists; `seq` unique per artwork. **Code:** the merge rule itself (name and both years, exactly one candidate), what counts as ambiguous, the kind of a label, which fields go to `extra` and that none clashes, and the provenance rules | None. The query files anchor on the Met's work, so Chicago only adds rows to the sweeps (Q2–Q4, Q6); their counts change in the rerun |
| `artwork_doc` | Nothing yet: it still holds the Met. Rebuilt in change 7 | — | — | — | — | — |
| Mongo | Nothing yet: change 7 | — | — | — | — | — |
| Neo4j | Nothing yet: change 7 | — | — | — | — | — |

**Reload independence, checked:** a Met reload (`make ingest-met`, 106.9 s under the same host load) left Chicago's crosswalk, artist links and provenance parties byte-identical (md5 of the ordered rows). This is what migration 006's crosswalk guard in `scoped.py` exists for. A second Chicago ingest reproduced them after its scoped delete removed every Chicago row (provenance 108,609; terms 909,316; and 14,351 `source_key` constituents, 7,595 parties, 5,944 terms and 1,643 places left orphaned).

## Change 6 · D3: credit-line parser v1, and the stored data reparsed

The parser is a reader-side schema: it decides what a credit line means. v1 adds Chicago's patterns: `… Endowment` as a fund; `purchased with funds provided by X` with X as the party; and no split at a comma before `Inc.` or `Jr.`. It lives in [`ingest/credit_line.py`](../ingest/credit_line.py), shared by both ingests, with v0 kept for the profiles. The stored acquisitions follow it in place: [`ingest/reparse_credit.py`](../ingest/reparse_credit.py) (`make reparse-credit`). Results: [`reports/REPARSE-credit.md`](REPARSE-credit.md); every changed Met artwork: [`REPARSE-credit-met-changes.csv`](REPARSE-credit-met-changes.csv).

| Store | What changed | Lines, by kind | Apply time | Availability while applying | Enforced by the store / left to code | Broke, and the fix |
|---|---|---|---|---|---|---|
| Postgres core | No DDL. Both sources' acquisitions replaced in one transaction: 665,591 rows → 685,734, `parser_version` `v0-regex` → `v1`; 1,622 parties added and 268 dropped; provenance owners re-resolved (41,331 → 41,197) | ingest +202/−36 (parser module +64, reparse +128, the rest moved out of `met_to_core.py`); harness +4/−1; report +811/−21 (the 731-row CSV included) | **17.8 s** transaction + 4.3 s VACUUM ANALYZE (24.1 s wall), at load ≈8 | `pg_doc` 238 reads, slowest 19.3 ms; `pg_core` 238 reads, slowest 20.8 ms. 0 over 1 s, 0 failed, 0 empty. The delete and re-insert of the anchor's own acquisitions was invisible to its readers until commit (MVCC) | **Store:** `parser_version` NOT NULL, and every acquisition points at a party. **Code:** everything the version means. The column records which rule produced a row, but nothing stops rows of two versions coexisting; the reparse keeps them from doing so | None. The anchors' parties are unchanged: the Havemeyer party counts are identical before and after |
| `artwork_doc`, Mongo, Neo4j | Nothing yet: they copy acquisitions at projection (change 7) | — | — | — | — | — |

What v1 did, by source:

- **Met: 88.87% parsed under both versions, and 731 artworks changed parties.** The total is the same because two lines gained their first party (436607 and 438780, `The Alfred N. Punnett Endowment`) and two lost their only one (482551 and 489009). The changes are names made whole: 448 `…, Jr.` and 279 `…, Inc.`, plus 4 `Endowment` lines.
- **Losses:** 8 artworks lost a v0 party, 6 of them every party.
  - **3 in the Met** (11969, 482551, 489009) **and 1 in Chicago** (5567). The cause is the `Inc.` rule as specified: when text follows `, Inc.` before the next comma, the segment runs on and matches nothing. For example, object 11969 loses `The J. M. Kaplan Fund` to `The J. M. Kaplan Fund, Inc. and Mrs. Frederick A. Stoughton Gifts`. This was reported, not patched: the rule is D3's. Parser v2 fixed these 4 on 2026-12-31 ([`REPARSE-credit-v2.md`](REPARSE-credit-v2.md)).
  - **4 more in Chicago,** never checked at the time and still lost: 90730, 90731 and 90732 (a line break before the year), and 120173 (`Collection, Inc.`).
- **Chicago: 84.54% → 92.50%.** 19,162 artworks changed. Most names under `purchased with funds provided by` are now the provider, typed `person` even when it is a fund (`Jack A. Jaffe/JRJ Fund`): the rule types X as a person.
- **Provenance:** resolution fell by 134 events. Names such as `X, Inc.` replaced `X` as parties, so an owner written `X` no longer matches exactly.

**Checked:** the reparse equals a fresh ingest with v1. After `make ingest-met` and `make ingest-aic`, acquisitions (685,734), parties (26,828) and provenance owners (41,197) were byte-identical (md5 of the ordered rows).

## Change 7 · Re-projection: `artwork_doc`, Mongo and Neo4j rebuilt from `core.*` with both sources

Each projection was rebuilt the way it always is, with no new mechanism, under readers of the Met anchor's Q1 in that store. It carries changes 1–6: the title split, `extra`, `provenance[]` and `:OwnershipEvent`, Chicago's rows, and v1's parties.

| Store | What changed | Lines, by kind | Apply time | Availability while applying | Enforced by the store / left to code | Broke, and the fix |
|---|---|---|---|---|---|---|
| Postgres core | Nothing: the source of every projection | — | — | `pg_core` during the `artwork_doc` rebuild: 1,071 reads, slowest 23.2 ms | — | — |
| `artwork_doc` | Rebuilt: 644,393 documents (504,013 Met + 140,380 Chicago); the core-based check compared 6,837 with `core.*`, 0 differ | — | **96.6 s** INSERT in the rebuild's one transaction, + 1.8 s commit and 4.9 s ANALYZE (108.3 s wall) | **`pg_doc`: 1 read blocked 96,626 ms**, the whole rebuild: `TRUNCATE` takes an ACCESS EXCLUSIVE lock held to commit. 117 reads, 0 failed, 0 empty. **The page's read model is unavailable for the length of a rebuild**; `pg_core` was not affected | **Store:** the table's primary key and `jsonb` validity. **Code:** the shape, now with `provenance[]` and the extra fields; the check compares a sample with `core.*` | None |
| Mongo | Rebuilt: 644,393 artworks, 77,427 constituents, 26,828 parties; Mongo matches `artwork_doc` (6,849 compared, 0 differ; count 644,393) | — | **96.5 s** load + 7.0 s indexes (105.8 s wall) | **`mongo`: 299 of 916 reads empty**, because the collections are dropped first and the anchor is absent until reloaded. The median read rose from 1.8 ms to 62.7 ms (the lookup runs unindexed until the indexes are rebuilt); slowest 1,031 ms; 0 failed | **Store:** the unique `(source.id, source.object_id)` index, only once rebuilt. **Code:** everything else; the projection refuses an extra field that clashes | None |
| Neo4j | Rebuilt by offline import: 874,245 nodes, 3,570,878 relationships; every count equals `core.*`, including the new `:OwnershipEvent` (108,609), `OF` (108,609), `BY` (41,197) and `NEXT` (72,455) | projection +4/−5: the Met-only expected totals of brief 04, hardcoded in `core_to_neo4j.py`, removed. Every count is now checked against `core.*` | **19.6 s** import (nodes 10.6 s, relationships 5.1 s) + export 12.7 s (56.8 s wall, stop and start included) | **`neo4j`: offline.** The driver's built-in retry turned the outage into one read of **93,828 ms that ended in failure** (`BookmarkTimeout`: its bookmark named version 66 of the replaced database, which restarted at version 19), so it outlived the command by ≈37 s. No read landed in the 5 s after. A probe with a new driver read normally at once (median 7.5 ms after a 1.3 s first read). **A long-lived client across an offline import fails even after the database is back** | **Store:** the five uniqueness constraints plus `event_id`, created after import. **Code:** that `NEXT` follows `seq`, one `OF` per event, the property types (extras all strings) | Expected totals: the hardcoded brief-04 numbers would have failed the check (two sources, and v1 changed one Met acquisition count). Fix above |

The Chicago anchor's chain, as each store holds it (aic 111442, *The Child's Bath*, Mary Cassatt):
- **The chain:** 9 events. `artwork_doc` and Mongo hold `provenance[]` of length 9; Neo4j has `NEXT` 1→9, with `BY` on events 8 (Durand-Ruel) and 9 (the Art Institute).
- **Rule artifact, kept as specified:** the `;` split cuts its bracketed notes. Events 4 and 7 are note fragments (`copy in curatorial object file]`), and event 6 takes `end_year` 2026 from a note dated "Mar. 23, 2026". Across Chicago, 5,513 events end in 2020 or later and 13 after 2026.

## Change 7b · `artwork_doc` shadow swap: the fix change 7 points to

Change 7's `TRUNCATE` held an ACCESS EXCLUSIVE lock for the whole 96.6 s build. Now [`core_to_artwork_doc.sql`](../projection/core_to_artwork_doc.sql) builds `core.artwork_doc_new` beside the live table (no indexes during the load, then the primary key and GIN index), and [`check_artwork_doc.py`](../projection/check_artwork_doc.py) `artwork_doc_new` checks it against `core.*`: the row count, plus a 1 % sample and three anchors. [`artwork_doc_swap.sql`](../projection/artwork_doc_swap.sql) then checks that the shadow's index definitions equal the live table's, and renames both tables and both indexes in one transaction (`lock_timeout` 2 s). Last, it drops the old table. This is the gh-ost / pgroll pattern: build aside, then swap names. Same reader loop, same 100 ms rate, same `make project-artwork_doc`.

| Store | What changed | Lines, by kind | Apply time | Availability while applying | Enforced by the store / left to code | Broke, and the fix |
|---|---|---|---|---|---|---|
| `artwork_doc` | **7b · artwork_doc shadow swap.** Build `artwork_doc_new` → check it → rename swap → drop the old table. 644,393 documents; the check compared 5,992 with `core.*`, 0 differ | projection +68/−15 (the build file, the swap file and the check's table argument); harness +3/−2 (the Make target) | **141.2 s** wall: INSERT 121.4 s, indexes 3.2 + 0.3 s, ANALYZE 3.5 s; the rest is the check and three container starts (not timed separately). **The swap transaction itself: ≈7 ms** (six renames and the commit); the drop 44 ms. Host load 4–7 | **`pg_doc`: 1,392 reads, slowest 34.1 ms** (it was 96,626 ms), **0 over 1 s, 0 failed, 0 empty.** `pg_core` slowest 108.0 ms. **Peak extra disk: 1,341 MB**, the whole shadow (765 MB heap, the rest TOAST, 30 MB indexes) beside the live table, released at the drop | **Store:** the swap is atomic: readers see the old table or the new, never neither. **Code:** that the shadow matches the live table's definition (the swap checks index definitions; columns come from `LIKE`), and that it is complete before the swap | None |

The fix moves the cost from readers to disk and to time. The rebuild takes longer and needs twice the table's space for its duration. The page reads straight through it.

## The rerun: Q1–Q6 with both sources

`make results-all`: the one protocol (1 cold and 10 warm runs per file, the container restarted before each), now also over the Chicago anchor. Results are in [`reports/RESULTS-all.md`](RESULTS-all.md), with a before/after-Chicago median column; the before medians are fixed in [`medians-before-aic.json`](medians-before-aic.json). The host's load average was about 5 during the run, against an unrecorded load for the run before.

**Expected counts** ([`expected-counts.json`](expected-counts.json)) are now per source. The Met's own values were measured again under v1, by running the unchanged Q2–Q5 files over the Met alone: Chicago's rows were deleted in a transaction that was rolled back. They are unchanged (Q3 2,689 / 18,739). So Chicago's are the totals minus the Met's:
- **Q3:** hop 1 +558, hop 2 +13,240, through constituents merged by D2 (Hokusai: 985 neighbours).
- **Q5:** 36,154 works with provenance.
- **Q2 and Q4:** 0. **Q4 asks only about the Met** (its `WHERE source_id = 'met'`), so Chicago's styles never reach it.

**The Chicago anchor** is aic 111442, *The Child's Bath* by Mary Cassatt: 9 provenance events, 2 resolved, and an artist merged with the Met's Cassatt (136 Met works). It is a harness substitution: [`scripts/run-protocol.sh`](../scripts/run-protocol.sh) copies the Q1 and Q5 files with `met`/`45434` replaced by `aic`/`111442` on the anchor lines only. Q1 gives 17 naive rows (1 constituent, 17 terms, 1 place, 1 acquisition), and Q5 gives the 9 events in order with 2 owners resolved, in all three stores. Q5 is live.

Query files the rerun broke, and the minimal fixes:

| File | Broke | Fix (diff) |
|---|---|---|
| `queries/postgres/q6_rename_party.sql` | The (b′) merge deletes `Mrs. H. O. Havemeyer`, and a Chicago provenance event (aic 29401, "Mrs. H. O. Havemeyer (died 1929), New York, to 1930") now cites it. The foreign key refused the delete: `ForeignKeyViolation` | `+UPDATE provenance_event SET party_id = (SELECT party_id FROM m6_small) WHERE party_id = (SELECT party_id FROM m6_big);` before the delete, with a two-line comment (rolled back like the rest of (b′)). `results_all.py`'s unit indexes moved by one |
| `queries/mongo/q3_two_hops.js` | Its self-check hardcodes the Met-only Postgres answer and quits on a mismatch; the pipeline correctly found 3,247 / 31,979 | `-const EXPECTED = { hop1_works: 2689, hop2_new_works: 18739 };` `+const EXPECTED = { hop1_works: 3247, hop2_new_works: 31979 };`, plus a comment naming the old values |

Not broken, but not checked either:
- **Mongo's merge:** m6b′ would leave `provenance[].party_key` pointing at the removed party. The file doesn't touch `provenance[]`, and nothing in Mongo notices.
- **Neo4j's merge:** c6 removes the smaller party, which has no `BY` relationship. A plain `DELETE` would refuse one that had.

The largest before/after changes in warm medians:
- **Mongo Q4: 1,388 → 10,761 ms (7.75×), with the same work** (1,110,701 documents / 1,191,205 keys). Q4 reads only the Met's works, but `artworks` grew from 631.6 MiB to 1,263 MiB of uncompressed BSON, past the 1 GiB WiredTiger cache, so the same scan now reads from disk. Postgres's Q4 rose only 1.19×.
- **Mongo Q3:** 3.3× (pipeline) and 6.0× (hand-planned), against 1.65× more documents examined (44,465 vs 26,876).
- **Q5, both anchors:** 1.5× in Postgres, 2.7× in Mongo and 2.1× in Neo4j, from the full scan over 644,393 works.
- **Faster:** Neo4j Q3 (0.55×), with more db hits. The effect isn't explained here.

## References

- Martin Kleppmann and Chris Riccomini, *Designing Data-Intensive Applications*, 2nd ed., ch. 2 (schema-on-read against schema-on-write) and ch. 5 (encoding and evolution).
- PostgreSQL 19 documentation, `ALTER TABLE` (lock levels of `RENAME COLUMN`, `ADD COLUMN`, `ADD CONSTRAINT`). <https://www.postgresql.org/docs/19/sql-altertable.html>
- PostgreSQL 19 documentation, "Explicit Locking" (`ACCESS EXCLUSIVE`). <https://www.postgresql.org/docs/19/explicit-locking.html>
- GitHub, gh-ost: triggerless online schema migrations. <https://github.com/github/gh-ost>

## Changelog

- **2026-12-31**: Change 6, corrected: two Met lines did go from no party to some, 436607 and 438780, found in `REPARSE-credit-met-changes.csv`.
- **2026-12-31**: Change 6, v1's losses corrected from 12 Met artworks to 8 artworks, 3 in the Met and 5 in Chicago: recounted with `make check-credit CANDIDATE=v1`, over every stored credit line of both sources. A party is lost if its old name isn't part of any new name, and no new name is part of it. 9 of the 12 were repairs. The measured times are unchanged.
- **2026-12-26**: Change 7b, the `artwork_doc` shadow swap.
- **2026-12-26**: The rerun, the two query-file fixes, and the summary.
- **2026-12-26**: Change 7 (the re-projection).
- **2026-12-26**: Change 6 (D3, parser v1 and the reparse).
- **2026-12-26**: Change 5 (the Chicago ingest).
- **2026-12-26**: Change 4 (D7, provenance).
- **2026-12-26**: Change 3 (D6, migration 007).
- **2026-12-26**: Change 2 (D2, migration 006).
- **2026-12-26**: Change 1 (D5, migration 004).
