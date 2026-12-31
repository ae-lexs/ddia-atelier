# ADR-002: Schema evolution: schema-on-write in the core, schema-on-read at two edges, projections rebuilt shadow-then-swap, reader logic versioned

- **Status:** Accepted (lab decision, data-models-lab, DDIA Chapters 3 and 5). It appends to [ADR-001](ADR-001-data-model-selection.md) and doesn't revise it. ADR-001 chose where data lives; this ADR chooses how that data changes. The candidate decision was revised in one place, migrations with a backfill (§1, "Revised from the candidate").
- **Date:** 2026-12-26
- **Evidence:** [`reports/EVOLUTION-LEDGER.md`](../reports/EVOLUTION-LEDGER.md): seven changes plus the fix 7b, one row per change per store, each measured under a closed loop of Q1 reads every 100 ms. Also [`queries/RESULTS-all.md`](../reports/RESULTS-all.md): Q1–Q6 rerun with both sources, 62 of 62 count checks matching across the three stores. And the brief, [`BRIEF-05b-aic-decisions.md`](../docs/briefs/BRIEF-05b-aic-decisions.md).
- **Findings:** [`aic-profile-vs-schema.md`](../docs/findings/aic-profile-vs-schema.md), [`aic-ingest-decisions.md`](../docs/findings/aic-ingest-decisions.md); [`reports/REPARSE-credit.md`](../reports/REPARSE-credit.md) for the parser diff.
- **Environment:** as ADR-001. One laptop, Docker Compose, every store in a 3 GiB container with a 1 GiB database cache. The data is now 644,393 works: the Met's 504,013 and Chicago's 140,380. Host load varied from about 3 to 13 during the session; each number below says when it matters.

## 1. Decision

How the lab's schema changes, in every store:

1. **Schema-on-write in `core`, through explicit, numbered migrations** (`postgres/migrations/NNN_*.sql`, applied once each by `tools/lab/migrate.py`). The core is where meaning is declared and checked: column names, CHECKs on `identity_basis` and `match_basis`, keys, and foreign keys.
   - **Migrations are DDL-only steps; a backfill is a separate step outside the exclusive lock.** This is expand/contract: add the new shape, backfill it in its own transactions, switch the readers, then drop the old shape. On this lab's data a combined rename-and-backfill blocked every reader for 0.81 s (migration 004). The DDL-only migrations 006 and 007 took 39 ms and 6 ms and blocked none.
2. **Schema-on-read only at two bounded edges:**
   - **`raw.*`:** the landing tables, one `jsonb` document or `text` row per source record, as delivered.
   - **`artwork.extra jsonb`:** a source's fields that no question reads (79 keys for Chicago, about 2.1 kB per artwork). Postgres checks only that it is JSON. A field leaves `extra` for a column through a migration, the day a question reads it.
3. **Projections are rebuilt shadow-then-swap, never truncated in place.** Build the new copy beside the live one and check it against `core.*`. Swap names in one short transaction, then drop the old copy.
   - **For `artwork_doc`, measured (7b):** the slowest page read during a full rebuild fell from **96,626 ms to 34.1 ms**, with 0 failed and 0 empty reads. The swap transaction took about 7 ms.
   - **What it costs:** **1,341 MB** of extra disk at peak (the whole shadow beside the live table), and a longer rebuild (141.2 s wall against 108.3 s, at a host load of 4–7).
   - **Mongo and Neo4j: designed, not measured** (§6).
4. **Reader-side logic is versioned like a migration.** The credit-line parser carries `parser_version` on every row it produces. The provenance parser will too (residual risk 1).
   - **The rule:** a new version runs against every existing source as a diff report before it is applied: rows that change, parties lost, parties gained.
   - **What it must pass:** a new version loses nothing that v0 got right, except losses accepted by name, each with its cause. Four are accepted, all in Chicago ([`REPARSE-credit-v2.md`](../reports/REPARSE-credit-v2.md), section 3).
   - **Why:** parser v1, written for Chicago, lost a party in **8 artworks** that v0 had: 3 in the Met and 5 in Chicago. 6 of them lost every party. The diff was produced in the same step that applied it (`make reparse-credit`), and it listed the Met only, so Chicago's losses went unseen. From now on the diff comes first, over every source: `make reparse-credit` runs `make check-credit` and refuses to apply if it fails.
5. **Identity across sources uses the strict rule, and the crosswalk is the single record of merges.** An agent merges into an existing constituent only on name, birth year and death year, with exactly one candidate.
   - **The crosswalk:** every source key has a `core.constituent_source_id` row with its `match_basis`. A merge is a crosswalk row and nothing else.
   - **The result:** 2,696 merges, 3 ambiguous agents kept apart, 14,351 new `source_key` constituents.
   - **Reloads:** a reload of either source leaves the other's crosswalk byte-identical (md5 of the ordered rows).

**Revised from the candidate.** The brief's candidate read "migrations are cheap: 6–39 ms, no blocked reads". The ledger supports that for migrations without data movement only. Migration 004 renamed a column and backfilled 9,579 rows in one transaction, and both Postgres readers waited about 0.81 s behind its `ACCESS EXCLUSIVE` lock. The decision now separates DDL from backfill (point 1). The rest of the candidate stands as written.

**Why this, in one line:** the ledger's cost of evolution sat in derived data and in reader logic, not in DDL. This decision puts its safeguards where the cost was.

## 2. Problem

A second source, the Art Institute of Chicago, arrived in a format the lab doesn't control: JSON with 100 artwork fields, 74 of them with no home in `core` (`PROFILE-aic.md` §8). Four kinds of change followed:

| Kind | Change | Brief |
|---|---|---|
| Structural | The title is two attributes (`title_display`, `title_original`); provenance as ordered ownership events | D5, D7 |
| Identity | Chicago's agents merged with the Met's constituents, or not, by a rule | D2 |
| Reader logic | Credit-line parser v1, with the stored rows reparsed | D3 |
| Absorbing fields we don't control | Chicago's 79 unread fields kept in `artwork.extra` | D6 |

Plus the data itself: 140,380 artworks loaded into `core` and re-projected into `artwork_doc`, Mongo and Neo4j.

The question: which model absorbs which change, at what cost, and who pays? ADR-001 measured reads of a fixed schema. It couldn't see this cost, because every store's schema was loaded once and never changed.

## 3. Theoretical grounding

**Schema-on-read against schema-on-write is dynamic against static typing** (DDIA ch. 3; Odersky, "The Trouble with Types", 2013).
- **Schema-on-write:** the database checks a record against a declared type when it is written. An error surfaces at the write, in one place.
- **Schema-on-read:** the store accepts any shape, and each reader interprets it. An error surfaces at the read, in every reader.

Odersky's framing of static typing fits: types cost effort up front and pay back by moving errors earlier and making change safer. Neither is free. The lab measured where each puts its cost.

**The schema always exists somewhere (Fowler, "Schemaless Data Structures", 2013).** A schemaless store has an implicit schema, scattered through the code that reads and writes it. The ledger makes this literal. Every row that reads "no store change" for Mongo or Neo4j was a code change:

| Change | Mongo: the store | Mongo: the code | Neo4j: the store | Neo4j: the code |
|---|---|---|---|---|
| D5 title split | nothing | projection +5/−8 | nothing | projection +1/−2 |
| D6 `extra` | nothing | +7/−3, plus a clash check written by hand | nothing | +16: a property per key, nested values as JSON strings, because a property can't hold a map |
| D7 provenance | nothing | +6/−2 | a uniqueness constraint on `event_id` | +19/−1 and 4 import files; `NEXT` order and one `OF` per event left to code |

In `core`, D5 and D6 were a 26-line and a 13-line migration that the database then enforces, and D7 needed none: `provenance_event`, with its keys, had been declared in 001. The document and graph stores didn't avoid the schema work. They moved it into the projection code, where nothing checks it again after it runs.

**The central finding: the cost of evolution lives in derived data, not in DDL.**
- **The DDL was cheap.** The two DDL-only migrations (006, 007) took **39 ms and 6 ms**, and their readers' slowest reads were 19.2 ms and 5.1 ms. The 17.8 s reparse of 685,734 acquisition rows didn't slow a reader past 20.8 ms.
- **The rebuilds were not.** Rebuilding the three projections after the change (ledger, change 7):
  - **`artwork_doc`:** one read waited **96,626 ms**, the whole rebuild, behind `TRUNCATE`'s lock.
  - **Mongo:** **299 of 916** reads came back empty while the collection was dropped and refilled, and the median read went from 1.8 ms to 62.7 ms until the indexes were rebuilt.
  - **Neo4j:** offline for the import. Its driver retried through the outage as one read of **93,828 ms that ended in failure** (`BookmarkTimeout`), about 37 s after the database was back.
- **The same pattern at the reader.** Parser v1 cost 17.8 s to apply and **8 artworks that lost a party**, 3 in the Met and 5 in Chicago. v2 fixes 4 of them.

**Integrity is enforced only where it is declared.** A Chicago provenance event (aic 29401, "Mrs. H. O. Havemeyer (died 1929), New York, to 1930") resolved to the Met's party. When `q6_rename_party.sql`'s merge then deleted that party, the foreign key `provenance_event_party_id_fkey` refused it. No one had written a test for cross-source references; the constraint caught one anyway. Mongo's version of the same merge (m6b′) rewrites `acquisition[]`. It would have left `provenance[].party_key` pointing at a party that no longer exists, and nothing in Mongo would have noticed.

## 4. Genealogy

**Data independence (Codd 1970).** The relational model's first promise was that applications shouldn't break when storage changes: a schema change doesn't touch queries that don't use what changed. The lab shows where it holds and where it fails.
- **It holds for migrations that add structure.** 006 and 007 broke no query, and the ingest's column additions broke none.
- **It doesn't extend to renames, by design.** 004 renamed `title`, and the one query that named it failed at once (`q2_same_donor.sql`).
- **It doesn't extend to derived data at all.** A projection is a copy of `core` in another shape, so every structural change in `core` is a change to it. The projections broke on every structural change (D5, D6, D7), and rebuilding them was the outage.

**Expand/contract** ("ParallelChange", martinfowler.com bliki). Change an interface in three phases: expand to support old and new, migrate the users, contract away the old. Applied to a schema: add the new column, backfill, switch readers, drop the old. Migration 004 did all three at once, under one lock, and that is the 0.81 s the decision now avoids.

**gh-ost (GitHub, 2016) and pgroll (Xata, 2023): shadow, then cutover.**
- **gh-ost:** builds a "ghost" table beside the live MySQL table and applies the binary-log stream to it. It swaps names once the ghost has caught up.
- **pgroll:** keeps two schema versions live at once in Postgres, by expand/contract, and completes or rolls back the migration.

Both put a long-running build where readers can't see it, and keep the visible change to one short rename. Decision 3 is the same idea applied to a derived table. `artwork_doc` doesn't need gh-ost's change stream: it's rebuilt from `core`, which doesn't change during the build in this lab. In production it would, and the shadow would need the writer's changes too (residual risk 7).

**DDIA ch. 5, schema evolution with forward and backward compatibility.** New code must read old data (backward) and old code new data (forward), because a rolling deployment has both at once. A parser version is exactly this. v1 reads data v0 also read, and its output must keep everything v0 got right, except losses accepted by name (decision 4), or the readers of v0's rows silently change answer. The 8 losses are a backward-compatibility failure of the reader, not of the data. The diff report in decision 4 is the compatibility test.

**DDIA ch. 12, derived data and rebuilding views.** A derived view can always be rebuilt from the system of record, and the system of record is what makes that safe. The price is the rebuild. The ledger measured that price per store, and the decision keeps the derived-data architecture but changes how it is rebuilt.

**Awadallah (2009), schema-on-read against schema-on-write.** He named the distinction for Hadoop: load raw, interpret at read time, so each reader can apply its own interpretation. The lab keeps that freedom where it is cheap and bounded: `raw.*`, where a new source lands unchanged, and `extra`, where no reader yet depends on a field. It rejects it everywhere else, because the ledger shows each reader's interpretation costs a code change and is checked by nothing.

## 5. Trade-offs: who pays

| Choice | Readers | Writers | Operators | The next source |
|---|---|---|---|---|
| **Schema-on-write in `core`, DDL-only migrations** | Pay nothing for DDL: slowest reads 5.1 ms (007) and 19.2 ms (006). A rename breaks a query at once (`q2_same_donor.sql`), loudly, in one place | Pay a migration per structural change: 13–26 lines, reviewed and numbered. A backfill is its own step | Run migrations in order; the CHECKs and foreign keys catch bad rows at write time, not in a report weeks later | Pays the mapping up front: 26 of 100 artwork fields mapped to columns and tables, the rest to `extra` |
| **A backfill inside the DDL's lock (004, the rejected path)** | **Wait about 0.81 s** on every read of `core.artwork`, the JSONB read included through its subquery | Write one file instead of two | — | — |
| **Schema-on-read at `raw.*` and `extra`** | No question reads `extra`. Reading it would mean coping with any key, type or absence: 79 keys, all strings once in Neo4j | Load any field without a migration | **~2.1 kB per Chicago artwork** stored in `core`, and again in every projection (`artwork_doc` averages 1,881 B per document stored) | Lands unchanged; promoting a field later costs a migration and a projection change |
| **Shadow-then-swap rebuilds** | **Read straight through a rebuild:** `artwork_doc` slowest **34.1 ms** against 96,626 ms; 0 failed, 0 empty | Nothing changes for writers in the lab. In production they'd have to reach the shadow too (residual risk 7) | Pay **1,341 MB** of extra disk at peak, about the table's full size, and a longer rebuild (141.2 s against 108.3 s, host load 4–7) | Pays nothing extra: every future projection change is a rebuild |
| **Truncate-and-reload (the measured path, rejected)** | **Pay the outage:** `artwork_doc` 96.6 s blocked; Mongo 299 of 916 reads empty; Neo4j offline, with a stale client failing **≈37 s after** the database was back | — | Need no extra disk | — |
| **A projection that outgrows its cache** | Mongo's Q4 went from **1,388 to 10,761 ms (7.75×) with identical work** (1,110,701 documents, 1,191,205 keys) once `artworks` grew from 631.6 MiB to **1,263 MiB**, past the 1 GiB cache. Postgres's Q4: 267.2 to 318.9 ms (1.19×) | — | Must size the cache to the projection, not to the data the query reads: Q4 reads only the Met's works | **Doubles the document collection:** Chicago's documents are larger (extra, terms, provenance) |
| **Versioned reader logic, diff before apply** | Readers of v0's rows don't silently change answer: **8 artworks** lost a party under v1 (3 Met, 5 Chicago), 6 of them every party | Pay one dry-run before each version. Chicago's parse rate rose from 84.54% to 92.50% under v1; the Met's stayed at 88.87% | Keep two parser versions runnable (`parse_v0` for the profiles) | Pays the diff on every existing source before its own patterns are added |
| **The provenance rules as written (D7)** | Get the chain and its text, and little more: **16.7%** of prior owners resolve to a party (13,536 of 80,814 events, excluding the museum). **13 events end after 2026**, years taken from notes. That is the reader fabricating data | — | — | Inherits the rules unless they are versioned and diffed |
| **Term identity by normalized label, case-sensitive** | Get one term per label, but **508** Chicago labels differ from a Met term only in case, so "abstraction" and "Abstraction" are two terms; a cross-source term query must fold case itself | — | — | Each source's capitalization creates its own vocabulary |
| **Strict identity, crosswalk as the record** | Cross-source queries see 2,696 merged artists; Q3's hop 1 grew 558 works through them (Hokusai: 985 neighbours) | A merge is a crosswalk row; nothing else changes | A reload of either source keeps the other's merges (checked, md5) | At most **2,150** merges are missed: the looser rules' candidates (name and birth year 3,551, name only 4,846), some of them false |

The decision puts the cost on **writers of migrations and parsers**: an extra backfill step, a dry-run diff per parser version. It also puts it on **operators' disk**: the shadow's 1,341 MB. Readers get migrations that don't block them, rebuilds they read straight through, and parser changes that can't silently change an answer. The next source pays a mapping up front, and keeps the option to land fields in `extra` unmapped.

## 6. Alternatives considered

| Alternative | What the ledger says | Verdict |
|---|---|---|
| **Schema-on-read everywhere: Mongo or Neo4j as the store of record** | Both accepted every change with no store change, and checked none. Unchecked: the 79 `extra` keys and their types; `title.display`'s changed meaning for 9,579 documents; provenance order (`NEXT` in Neo4j, array order in Mongo); and the dangling `party_key` the merge would leave. Their schema is the projection code: +54/−16 lines across D5–D7 in Mongo and Neo4j | Rejected. The cross-source foreign key is the evidence: the one integrity error of the phase was caught only where integrity was declared |
| **Promote all 74 Chicago fields to columns** | 71 remain homeless after D4; no question reads any of them. Each would cost a migration, a mapping in each of three projections, and a column the Met fills with NULL | Rejected. A field moves from `extra` to a column when a question reads it, through the normal migration path |
| **Loose identity: name only** | 4,846 merges, **132 ambiguous**; name and birth year: 3,551, 5 ambiguous. Chicago agents have 1 ULAN id in 17,047, so no identifier can confirm a name match | Rejected. A false merge silently joins two people's works in every query, and the crosswalk would have to be unpicked to undo it. A missed merge is a weaker answer that a later rule can fix |
| **Truncate-and-reload projections** | Measured in change 7: 96.6 s blocked, 299 empty reads, offline plus ≈37 s of a stale client failing | Rejected for `artwork_doc` (measured fix in 7b). For Mongo and Neo4j, the designs below replace it, unmeasured |
| **In-place reparse without diffing** | Change 6 applied v1 to 685,734 rows in 17.8 s. The 3 Met losses were found only because the reparse also wrote a diff. The 5 in Chicago, which that diff didn't list, sat in `core` and every projection unremarked until 2026-12-31 | Rejected; decision 4 |
| **Mongo shadow: load `artworks_new`, then `renameCollection` with `dropTarget`** | Designed, not measured. The projection is Python inserting into Mongo, so `$out` applies only when the source is already a Mongo collection; the shadow is filled by the same `insert_many`, indexed, then renamed over `artworks`. MongoDB's docs say the rename takes an exclusive lock on both collections for its duration; I found no official statement that it is atomic | The design for Mongo. To be measured as 7b was |
| **Neo4j shadow: a second database and an alias switch** | Designed, not measured, and **not possible on this lab's edition**: the lab runs Neo4j Community (`neo4j:2026.11.0-community`), which can have exactly one standard database; multiple databases are an Enterprise feature. On Community the equivalent is a second Neo4j instance and a client-side switch of connection | The design for Neo4j Enterprise. On Community, a second container and a connection switch, also unmeasured |

## Evidence

**The evolution ledger, summarized.** Full rows, methods and raw reader logs: [`reports/EVOLUTION-LEDGER.md`](../reports/EVOLUTION-LEDGER.md), `logs/ledger/`.

| Change | Postgres core | `artwork_doc` | Mongo | Neo4j |
|---|---|---|---|---|
| 1 · D5 title split (004) | rename + backfill in one lock: **slowest read 0.81 s** | code | code | code |
| 2 · D2 crosswalk (006) | **39 ms**, slowest read 19.2 ms | — | — | — |
| 3 · D6 `extra` (007) | **6 ms**, slowest read 5.1 ms | code | code | code (map values as JSON text) |
| 4 · D7 provenance | no DDL (table since 001) | code | code | code + 4 import files |
| 5 · Chicago ingest | 206.8 s at host load ≈11 (54.9 s quiet); slowest read 115 ms | — | — | — |
| 6 · D3 parser v1 + reparse | 17.8 s, one transaction; slowest read 20.8 ms | — | — | — |
| 7 · re-projection | — | **96,626 ms** blocked read | **299 of 916** reads empty | **offline**; one 93,828 ms read failed |
| 7b · shadow swap | — | **34.1 ms** slowest read; +1,341 MB at peak | not measured | not measured |

**The query files that broke, and why: where each model's schema actually lives.**

| File | Broke on | What it shows |
|---|---|---|
| `queries/postgres/q2_same_donor.sql` | D5's rename of `title` to `title_display` | The relational schema is declared, so a reader of a renamed column fails at once, with an error that names it (`column a2.title does not exist`). Fixed by one line |
| `queries/neo4j/q5_provenance.cypher` | D7: it read `OWNED_BY`, a placeholder relationship type that never existed | The graph's schema is the query: Neo4j ran the old query and returned 0 rows, with only a warning. It was "working" against a type that didn't exist |
| `queries/postgres/q6_rename_party.sql` | The merge deleted a party now cited by a Chicago provenance event: `ForeignKeyViolation` | A constraint declared in phase 1, for a table then empty, caught a cross-source reference in phase 2. Fixed by repointing `provenance_event` inside the rolled-back merge |
| `queries/mongo/q3_two_hops.js` | Its self-check hardcoded the Met-only answer (2,689 / 18,739) | The document model's integrity checks live in scripts. This one checked the wrong total as soon as the data grew. Fixed with the two-source totals |

Each fix is listed with its diff in the ledger; none touched a PREDICTIONS block.

**Before and after Chicago** (warm medians, ms; the full table is in [`queries/RESULTS-all.md`](../reports/RESULTS-all.md)). **Noise caveat:** the host's load average was about 5 during the rerun, and the earlier run's load wasn't recorded. A before/after change is cited here only if it is large, has an explanation, and is beyond run-to-run noise.

| Question | Store | Before (Met) | After (Met + Chicago) | Cited? |
|---|---|---|---|---|
| Q4 per period | Mongo | 1,388.4 | 10,761.4 (7.75×) | **Yes.** Identical work, the collection past the cache: 631.6 to 1,263 MiB against a 1 GiB WiredTiger cache |
| Q4 per period | Postgres | 267.2 | 318.9 (1.19×) | As the contrast to Mongo only |
| Q5 provenance | Postgres / Mongo / Neo4j | 163.4 / 330.5 / 140.2 | 245.9 / 882.0 / 289.7 | The direction only: Q5b scans 644,393 works instead of 504,013 |
| Q3 declarative | Neo4j | 51.1 | 28.1 (0.55×) | **No.** Faster with more db hits (109,220 to 150,992), unexplained |
| Q1 one artwork | Postgres / Mongo | 1.7 / 0.1 | 1.3 / 0.2 | **No.** 0.4 ms and 0.1 ms apart, within noise at this scale |

## 7. Residual risk

1. **Parser defects found** (not fixed, except where it says so; recorded in [`docs/backlog.md`](../docs/backlog.md)):
   - **The `, Inc.` run-on:** v1 doesn't split before `Inc.`, so when text follows it before the next comma, the segment runs on and matches nothing. 3 Met artworks and 1 in Chicago lost a fund. **Fixed by v2, 2026-12-31** ([`REPARSE-credit-v2.md`](../reports/REPARSE-credit-v2.md)).
   - **Two other v1 losses, open for a v3:** a line break before the year (3 Chicago artworks) and `Collection, Inc.` (1).
   - **Funds typed as persons:** `purchased with funds provided by X` types X as `person`, even when it is a fund (`Jack A. Jaffe/JRJ Fund`).
   - **Bracketed notes split by `;`:** 12,919 provenance segments have unbalanced brackets.
   - **Years taken from notes:** 13 events end after 2026, and 5,513 in 2020 or later. Some are source-note dates, not ownership (aic 111442's event 6: 1894–2026).
   - **The provenance parser has no version column yet**, so decision 4 applies to it only once one is added.
2. **Case-sensitive term identity.** 508 Chicago labels differ from a Met term only in case and are separate terms. Folding case would merge them, and also merge any pair whose case carries meaning. That needs its own diff before it is applied.
3. **Cross-source place identity is unresolved (D1).** 649 Chicago origin names equal a Met place name, carried by 127,418 Chicago artworks, but they are flat `origin_text` rows outside the Met's hierarchy. "Made in Japan" across both museums takes two predicates.
4. **Provenance owners mostly unresolved.** 16.7% of prior owners resolve to a party. Q5 returns the chain as text; as a graph of owners it is mostly disconnected.
5. **Noisy before/after.** Host load was about 5 during the rerun and wasn't recorded for the run before, and Neo4j's declarative Q3 ran in 0.55 of its earlier time with more db hits, unexplained. Only Mongo's Q4 meets the bar for citation.
6. **Mongo and Neo4j rebuild patterns designed but unmeasured.** Neo4j's alias design needs Enterprise; the lab runs Community.
7. **The shadow build assumes `core` is still.** In the lab nothing writes during a rebuild. In production a write landing after the shadow's snapshot and before the swap would be lost from the projection, unless the writer also maintains the shadow, or the swap replays the changes made since the snapshot (gh-ost's binlog stream, or CDC).
8. **Still one machine.** Every timing is this laptop's. Availability on a replicated or distributed deployment, where a rename must reach replicas and a stale client is the norm, wasn't measured.

## References

- E. F. Codd, "A Relational Model of Data for Large Shared Data Banks", *Communications of the ACM* 13(6), 1970, §1.2 (data independence). <https://doi.org/10.1145/362384.362685>
- Martin Kleppmann and Chris Riccomini, *Designing Data-Intensive Applications*, 2nd ed., O'Reilly: ch. 3 (schema-on-read and schema-on-write), ch. 5 (schema evolution, forward and backward compatibility), ch. 12 (derived data, rebuilding views).
- Martin Odersky, "The Trouble with Types", Strange Loop, 2013. <https://www.infoq.com/presentations/data-types-issues>
- Martin Fowler, "Schemaless Data Structures", 2013 (the implicit schema). <https://martinfowler.com/articles/schemaless/>
- "Parallel Change" (expand, migrate, contract), martinfowler.com bliki. <https://martinfowler.com/bliki/ParallelChange.html>
- GitHub, "gh-ost: GitHub's online schema migration tool for MySQL", 2016-08-01. <https://github.blog/2016-08-01-gh-ost-github-s-online-migration-tool-for-mysql>; repository <https://github.com/github/gh-ost>
- Xata, "Introducing pgroll: zero-downtime, reversible, schema migrations for Postgres", 2023. <https://xata.io/blog/pgroll-schema-migrations-postgres>; repository <https://github.com/xataio/pgroll>
- Amr Awadallah, "Schema-on-Read vs Schema-on-Write", Berkeley EECS RAD Lab retreat, 2009-05-28. <https://www.slideshare.net/awadallah/schemaonread-vs-schemaonwrite>
- MongoDB manual, `renameCollection` (the `dropTarget` option and its locking). <https://www.mongodb.com/docs/manual/reference/command/renameCollection/>
- Neo4j Operations Manual, "Database administration" (Community: exactly one standard database) and "Managing database aliases for standard databases". <https://neo4j.com/docs/operations-manual/current/database-administration/>, <https://neo4j.com/docs/operations-manual/current/database-administration/aliases/manage-aliases-standard-databases/>
- PostgreSQL 19 documentation, "Explicit Locking" (`ACCESS EXCLUSIVE` for `TRUNCATE` and `ALTER TABLE … RENAME`) and "ALTER TABLE". <https://www.postgresql.org/docs/19/explicit-locking.html>, <https://www.postgresql.org/docs/19/sql-altertable.html>

## Changelog

- **2026-12-31**: Decision 4 and §4: a new version loses nothing v0 got right, except losses accepted by name with their cause. Before, §4 asked for a superset, and v2 has four accepted losses.
- **2026-12-31**: v1's losses corrected from 12 Met artworks to 8 artworks, 3 in the Met and 5 in Chicago: recounted with `make check-credit CANDIDATE=v1`, over every stored credit line of both sources. A party is lost if its old name isn't part of any new name, and no new name is part of it. 9 of the 12 were repairs, where the old name is part of the fuller new one. Chicago had never been checked. Parser v2 fixes 4 of the 8.
- **2026-12-26**: Accepted. Written from the evolution ledger (brief 05b) and the shadow-swap measurement (7b). The candidate decision was revised for migrations that backfill (§1).
