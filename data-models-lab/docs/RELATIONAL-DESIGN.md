# Relational model v1: method, decisions, sources

Design of the Postgres `core` schema (`postgres/migrations/001_core_schema.sql`, amended by `002_profile_corrections.sql`). It follows the shared skeleton described in `docs/README.md`, and is read alongside `DOCUMENT-DESIGN.md` and `GRAPH-DESIGN.md`.

## 1. Method: eight moves, in order (0–7)

**0. Start from the questions, not from the data or the page.**
The website is a read view: one artwork, flattened for display. That's a document. The CSV is another flattening. Neither is the model. The workload decides the model. Here that means the five baseline questions: one artwork, same donor, two hops, group by period, provenance chain.

**1. Find the entities.** An entity has an identity that exists independently of any one artwork. Three tests:
- Does it repeat across records?
- Does it have attributes of its own?
- Can it change without the record changing?

If all three are yes, it gets a table. If all three are no, it's a column.

**2. Decide identity before attributes.** For each entity, ask what makes two rows the same thing.
- A surrogate key (`uuid`) is the internal identity.
- `(source_id, source_object_id)` is the provenance of the record.
- External authorities (Getty ULAN for people, Getty AAT for terms, Wikidata) give identity across museums.

With more than one source, identity is the hardest problem. Spelling never works as identity, as the two Van Gogh strings showed.

**3. Fix the cardinality of every relationship, asked in both directions.** For example: one artwork has how many people? One person has how many artworks?
- 1:1 means a column.
- 1:N means a foreign key on the N side.
- M:N means a link table, indexed on both foreign keys.
- Also record whether the relationship is optional (0..1, 0..N), and whether it is ordered (it needs a `seq` column).

**4. Place each attribute by what determines it (functional dependency).**
- If the artwork alone determines it, it goes on `artwork`. If the person alone determines it, it goes on `constituent`. If it needs both, it goes on the link table (`role`, "Possibly by").
- **1NF:** split packed strings, such as a bio inside a name, or several artists in one cell.
- **2NF:** an attribute depends on the whole key, so `role` goes on `(artwork, constituent)`.
- **3NF:** nothing but the key, so nationality goes on the person, never on the artwork.

**5. Denormalize on purpose, and say so.**
- Display strings stay as text (`medium_display`, `date_display`). They have a machine-readable twin only where you compute (`begin_year`, `end_year`).
- Low-cardinality labels with no attributes of their own stay as columns (`period`, `culture`).
- Raw source text is the system of record (`credit_line`). Parsed structure is derived data, versioned by `parser_version`, so you can delete it and re-derive it.

**6. Turn invariants into constraints.** `NOT NULL`, `UNIQUE (source_id, source_object_id)`, `CHECK (begin_year <= end_year)`, foreign keys. In schema-on-write, the constraints are the schema.

**7. Verify by writing the queries.** Write each baseline question in SQL against the model. If one needs `LIKE '%…%'` on free text, or a loop in application code, an entity is missing.

## 2. Diagram

Crow's foot notation: `||` means exactly one, `o|` means zero or one, `o{` means zero or many. Every many-to-many relationship appears as two one-to-many relationships through a link table.

```mermaid
erDiagram
    source ||--o{ artwork : "publishes"
    source ||--o{ constituent_source_id : "identifies"

    artwork ||--o{ artwork_constituent : "made by"
    constituent ||--o{ artwork_constituent : "worked on"
    constituent ||--o{ constituent_source_id : "known as"

    artwork ||--o{ artwork_place : "located"
    place ||--o{ artwork_place : "locates"
    place |o--o{ place : "within"

    artwork ||--o{ artwork_acquisition : "acquired via"
    party ||--o{ artwork_acquisition : "gave / funded"
    constituent |o--o{ party : "may also be"

    artwork ||--o{ artwork_term : "tagged"
    term ||--o{ artwork_term : "tags"

    artwork ||--o{ provenance_event : "owned through"
    party |o--o{ provenance_event : "owned"

    source {
        text source_id PK
        text name
        text license
    }
    artwork {
        uuid artwork_id PK
        text source_id FK
        text source_object_id "UNIQUE with source_id"
        text title_display
        text title_original
        text classification
        text date_display
        int begin_year
        int end_year
        text culture
        text period
        text credit_line "system of record"
        text source_constituent_ids_raw "002, audit only"
    }
    constituent {
        uuid constituent_id PK
        text display_name
        text nationality
        int birth_year
        int death_year
        text identity_basis "002"
        bool is_anonymous "002"
        text ulan_uri
        text wikidata_uri
    }
    constituent_source_id {
        text source_id PK
        text source_constituent_id PK
        uuid constituent_id FK
    }
    artwork_constituent {
        uuid artwork_id PK
        uuid constituent_id PK
        text role PK
        text attribution_qualifier
        smallint display_order
    }
    place {
        uuid place_id PK
        text name
        text place_type
        uuid parent_place_id FK
    }
    artwork_place {
        uuid artwork_id PK
        uuid place_id PK
        text relation PK
    }
    party {
        uuid party_id PK
        text name
        text party_kind
        uuid constituent_id FK
    }
    artwork_acquisition {
        uuid artwork_id PK
        smallint seq PK
        uuid party_id FK
        text mode
        int year
        text parser_version
    }
    term {
        uuid term_id PK
        text label UK "002: identity by label"
        text aat_uri
    }
    artwork_term {
        uuid artwork_id PK
        uuid term_id PK
        text term_kind PK
    }
    provenance_event {
        uuid artwork_id PK
        smallint seq PK
        uuid party_id FK
        text owner_text
        int start_year
        int end_year
    }
```

Read the diagram through the five questions:

- **Q1 (one artwork)** fans out from `artwork` through every link table. That's the document, reassembled by joins.
- **Q2 (same donor)** goes `artwork → artwork_acquisition → party ← artwork_acquisition ← artwork`.
- **Q3 (two hops)** is the same pattern twice, through `party` or `constituent`. Count the joins.
- **Q4 (period)** stays on `artwork`, with no joins.
- **Q5 (provenance)** reads `provenance_event` ordered by `seq`.
- The `place → place` self-loop is the only cycle in the diagram, and it's where `WITH RECURSIVE` lives.

## 3. Decisions, by move

| Table | Why it exists | Move |
|---|---|---|
| `artwork` | The aggregate root | 1 |
| `constituent` and `artwork_constituent` | M:N relationship (Degas plus Hébrard); role depends on the pair | 3, 4 |
| `constituent_source_id` | One real person has many source IDs; merges Met and Chicago | 2 |
| `place` (self-referencing) | A hierarchy that differs by country (Kleppmann's Figure 3-6) | 3 |
| `party` and `artwork_acquisition` | Answers "same donor"; derived from `credit_line` | 5, 7 |
| `term` | Identity by normalized label (migration 002; 001 used the AAT URI). The AAT URI is kept as an indexed, non-unique attribute, because the authority is coarser than the Met's vocabulary | 2, revised in §6 |
| `provenance_event` | Ordered one-to-many relationship; the original text is always kept | 3, 5 |
| `period`, `culture` as columns | No attributes of their own | 1, 5 |

## 4. What the model makes easy, hard, and invisible

**Easy:**
- Q2 (same donor) in 3.5 ms warm: narrow link rows behind an index.
- Q4 (aggregates) in 249 ms over 504k rows, because narrow columns are cheap to scan.
- **Integrity is enforced at write time.** The `UNIQUE (name, party_kind)` constraint caught that "Mrs. H. O. Havemeyer" and "Louisine W. Havemeyer" were two parties for one person, when the rename collided. Mongo would have accepted the duplicate.
- Attribute changes touch one row: the rename took 1.4 ms.

**Hard:**
- Q1 needs 55 lines of SQL: four aggregations plus a recursive walk, with a fan-out trap in between (the naive flat join returns 6 rows for one artwork).
- **Q3 is fast only when planned by hand.** The declarative edge view took 1,914 ms. The hand-planned frontier took 25.7 ms, but it needs one CTE per hop and one branch per entity type. That's navigation again.
- An identity merge costs the fan-out of whichever ID you retire: 0.8 ms keeping the larger party, 16.5 ms keeping the smaller one.

**Invisible:**
- **Free text inside a schema-on-write table is still schemaless.** `period` has 71 spellings of Edo, and no constraint saw them.
- **Uncertainty.** "probably Edo", "Edo or Meiji": the model has no place for doubt.
- **Work versus item (FRBR).** There are four *Great Wave* impressions as four unrelated rows. The schema has items only.

**Where it strains (hooks for the graph phase):**
These are the hooks for the next phases:

- **`place.parent_place_id` is an adjacency list, which is a graph stored in a table.** "Within" queries need `WITH RECURSIVE`. That's the 4-line Cypher versus 31-line SQL comparison from the chapter, on our own data.
- **Question 3 (two hops through shared artists or donors) is a self-join over two link tables.** Expressible, but it's where the graph model should win.
- **Chicago fields that the Met doesn't have have no home yet.** Phase 2 decides whether they go in new columns, a `jsonb` column, or stay only in `raw.*`. That's the schema-on-read versus schema-on-write test.
- **`provenance_event.seq` makes reordering mean renumbering.** In a document, the chain is just an array (DDIA references 16–18).

## 5. Measured results

Protocol (the same for all three stores): restart the database container, then 1 cold run and 10 warm runs. Times are client wall time in one Python harness, with no instrumentation (plain SQL, plain find / aggregate / update, Cypher without PROFILE), around sending the query and reading every row; writes include their commit. Work comes from a separate profiling run. Every store runs in a 3 GiB container with a 1 GiB database cache. Cells are warm median / p95 ms. Full tables, cold and max included: [`reports/RESULTS-all.md`](../reports/RESULTS-all.md) (`make results-all`).

| Question | Warm median / p95 ms | Cold ms | Rows examined | Lines of SQL |
|---|---|---|---|---|
| Q1, one artwork | 1.7 / 2.6 | 32.4 | 13 | 55 |
| Q2, same donor | 4.1 / 5.4 | 29.8 | 4,503 | 18 |
| Q3, declarative edge view | 2,065.0 / 2,163.7 | 1,948.1 | 1,615,978 | 36 |
| Q3, hand-planned frontier | 22.8 / 28.1 | 152.6 | 47,103 | 45 |
| Q3, depth k = 1..3 (`q3_depth_sweep.sql`; 154,197 new works at k = 3) | 250.2 / 364.3 | 1,493.9 | 435,851 | 62 |
| Q4, per period (4 statements) | 267.2 / 303.5 | 391.7 | 1,603,627 | 24 |
| Q5, provenance (0 Met works have any) | 163.4 / 241.2 | 233.9 | 504,014 | 12 |

| Write | Rows changed | Warm median / p95 ms |
|---|---|---|
| Rename a party | 1 | 0.5 / 5.9 |
| Merge, keeping the larger party's ID (BEGIN, 3 statements, COMMIT) | 3 | 1.8 / 2.8 |
| Merge, keeping the smaller party's ID (rolled back) | 2,211 | 10.7 / 15.7 |
| Rename, with every `core.artwork_doc` copy, one transaction (`q6_rename_with_doc.sql`) | 1 party + 2,210 documents | 47.6 / 69.7 |

The JSONB read model (migration 005, the absorption test of ADR-001): `q1_jsonb_read_model.sql` reads the anchor's document in 0.9 / 1.4 ms (cold 3.8), 2 rows examined, 4 lines; `core.artwork_doc` holds 504,013 documents, 753 MB, built in 58 s by `make project-artwork_doc`.

**Migration 003's indexes changed one plan.** Q4b (top 30 periods) now reads 91,589 rows through `artwork_period_idx` instead of scanning 504,014; Q4's total work falls from 2,016,052 rows to 1,603,627. Q4d (per century) still scans: the planner doesn't use `artwork_begin_year_idx` for a grouping over every dated work.

## 6. Revisions

**Migration 002 (profile versus schema).** Profiling the raw Met data against `001` found 14 contradictions before any row was loaded (`reports/INGEST-met.md` §7). The main decisions:
- **Constituent identity is a hierarchy of evidence:** ULAN, then Wikidata, then normalized name plus biography. The CSV's `Constituent ID` is unusable. The spike showed it is the API ID with the last digit dropped (`docs/findings/met-constituent-id-spike.md`). This added `constituent.identity_basis` and `is_anonymous`, and dropped `UNIQUE` on the URIs.
- **Anonymous attributions** ("Unknown" and similar) are flagged as super-nodes and excluded from traversals.
- **Places:** pipe-separated lists become parallel chains. A missing geography type becomes `'unspecified'`. Rows whose counts disagree get no chain, because an invented hierarchy would be a fabricated fact. Uniqueness uses `UNIQUE NULLS NOT DISTINCT`.
- **Term identity is the label**, because the Met's vocabulary is finer than AAT (Female Nudes and Male Nudes share one AAT URI).
- **Classification** moves to `artwork_term`, which fixes a 1NF violation in `001`.
- **Dates:** trim first, take the leading year, treat `9999` as a sentinel meaning NULL. Rows that violate a constraint get NULL years and are counted. The constraints themselves are never dropped.

**Migration 003 (fairness indexes).** `artwork(period)` and `artwork(begin_year)`, the indexes Mongo and Neo4j already had for Q4 (`docs/findings/cross-model-consistency.md`). The planner uses the first for Q4b and not the second.

**Backlog** (`docs/backlog.md`, not yet migrated):
- `artwork.extra jsonb` (migration 007, brief 05b, D6): a source's fields that no question reads, schema-on-read. Postgres checks only that it is JSON.
- Identity across sources (migration 006, brief 05b, D2): `identity_basis` adds `name_dates` and `source_key`. `constituent_source_id` is the crosswalk, one row per source agent with its `match_basis`. A Chicago agent merges into an existing constituent only on equal name, birth year and death year with a single candidate; otherwise it becomes a `source_key` constituent.
- `title` was multi-valued: an original-language title and an English one, joined by `|` in the Met's source. Migration 004 (brief 05b, D5) renamed it `title_display` and added `title_original` for every source. Each source's ingest applies its own reader rule: the Met splits at the first `|`; Chicago's title is `title_display` and `title_original` stays NULL. Parentheses are not parsed.
- `period` should become a table with year intervals and a certainty field.
- The CSV header itself is inconsistent (`AccessionYear`).

**Superseded: single-run numbers (session 3, `reports/archive/RESULTS-postgres.md`).** Before the graph phase, §5 reported one warm run per query, timed with psql. They are kept here and replaced above by the shared protocol:

| Question | ms (warm) | Rows examined | Lines of SQL |
|---|---|---|---|
| Q1, one artwork | 1.2 | 13 | 55 |
| Q2, same donor | 3.5 | 4,503 | 18 |
| Q3, declarative edge view | 1,914.3 | 1,615,978 | 36 |
| Q3, hand-planned frontier | 25.7 | 47,103 | 45 |
| Q4, per period (4 statements) | 249.2 | 2,016,052 | 24 |
| Q5, provenance | 0 rows (0 Met works have any) | — | — |

| Write | Rows changed | ms (warm) |
|---|---|---|
| Rename a party | 1 | 1.4 |
| Merge, keeping the larger party's ID | 3 | 0.8 |
| Merge, keeping the smaller party's ID (rolled back) | 2,211 | 16.5 |

The largest change is Q3's declarative edge view, 1,914 ms then against 2,829 ms now: EXPLAIN ANALYZE times every node of a plan that moves 1.6 million rows.

**Superseded: instrumented protocol (commit 40feea3).** The first run of the shared protocol timed each store with its own server-side instrument (EXPLAIN ANALYZE, explain executionTimeMillis, PROFILE), so timing and profiling were the same run and the instruments differed by store. Replaced by the uninstrumented client-side timing in §5:

| Question | Warm median / p95 ms | Cold ms | Rows examined | Lines of SQL |
|---|---|---|---|---|
| Q1, one artwork | 0.2 / 0.3 | 1.9 | 13 | 55 |
| Q2, same donor | 3.4 / 3.9 | 6.4 | 4,503 | 18 |
| Q3, declarative edge view | 2,829.1 / 3,020.6 | 2,969.2 | 1,615,978 | 36 |
| Q3, hand-planned frontier | 25.5 / 28.9 | 118.7 | 47,103 | 45 |
| Q3, depth k = 1..3 (`q3_depth_sweep.sql`) | 342.7 / 406.2 | 793.4 | 435,851 | 62 |
| Q4, per period (4 statements) | 302.0 / 343.1 | 423.7 | 2,016,052 | 24 |
| Q5, provenance (0 Met works have any) | 184.1 / 221.6 | 203.6 | 504,014 | 12 |

| Write | Rows changed | Warm median / p95 ms |
|---|---|---|
| Rename a party | 1 | 0.1 / 0.2 |
| Merge, keeping the larger party's ID (3 statements, one transaction) | 3 | 1.6 / 1.8 |
| Merge, keeping the smaller party's ID (rolled back) | 2,211 | 11.2 (median of the two statements' sums) |

**Superseded: uniform harness, unequal memory (commit 790f6b0's run).** Timed as in §5, but with each store's default cache (Postgres `shared_buffers` 128 MB, Mongo 3.4 GiB, Neo4j 512 MiB, no container limits), without the Q4 indexes in Postgres, and with m3b timed as round trips only. Replaced by the equal memory budget in §5:

| Question | Warm median / p95 ms | Cold ms | Rows examined | Lines of SQL |
|---|---|---|---|---|
| Q1, one artwork | 1.2 / 1.5 | 11.9 | 13 | 55 |
| Q2, same donor | 3.4 / 3.5 | 21.1 | 4,503 | 18 |
| Q3, declarative edge view | 2,308.5 / 2,506.3 | 2,251.1 | 1,615,978 | 36 |
| Q3, hand-planned frontier | 24.8 / 32.6 | 166.2 | 47,103 | 45 |
| Q3, depth k = 1..3 (`q3_depth_sweep.sql`; 154,197 new works at k = 3) | 313.9 / 412.6 | 1,042.6 | 435,851 | 62 |
| Q4, per period (4 statements) | 297.6 / 384.7 | 495.4 | 2,016,052 | 24 |
| Q5, provenance (0 Met works have any) | 142.3 / 183.4 | 256.8 | 504,014 | 12 |

| Write | Rows changed | Warm median / p95 ms |
|---|---|---|
| Rename a party | 1 | 1.2 / 4.2 |
| Merge, keeping the larger party's ID (BEGIN, 3 statements, COMMIT: five round trips) | 3 | 7.0 / 10.7 |
| Merge, keeping the smaller party's ID (rolled back) | 2,211 | 16.0 / 27.5 |

**Superseded: equal budget, before the JSONB read model (commit 79d8e82's run).** Timed as in §5, under the same budget, but before migration 005 put `core.artwork_doc` (753 MB) in Postgres's 1 GiB cache. The stores the table didn't touch moved too between the two runs (Neo4j's two-hop pattern 20.3 → 51.1 ms), so the difference between the two runs is mostly run-to-run variance on this machine, not the table; the cause is not isolated.

| Question | Warm median / p95 ms | Cold ms | Rows examined | Lines of SQL |
|---|---|---|---|---|
| Q1, one artwork | 3.1 / 5.2 | 47.2 | 13 | 55 |
| Q2, same donor | 3.5 / 5.0 | 45.0 | 4,503 | 18 |
| Q3, declarative edge view | 1,912.9 / 2,296.2 | 2,049.3 | 1,615,978 | 36 |
| Q3, hand-planned frontier | 19.4 / 21.3 | 155.4 | 47,103 | 45 |
| Q3, depth k = 1..3 (`q3_depth_sweep.sql`; 154,197 new works at k = 3) | 239.0 / 401.6 | 1,794.2 | 435,851 | 62 |
| Q4, per period (4 statements) | 273.5 / 307.3 | 440.4 | 1,603,627 | 24 |
| Q5, provenance (0 Met works have any) | 163.3 / 183.2 | 352.1 | 504,014 | 12 |

| Write | Rows changed | Warm median / p95 ms |
|---|---|---|
| Rename a party | 1 | 0.7 / 11.1 |
| Merge, keeping the larger party's ID (BEGIN, 3 statements, COMMIT) | 3 | 1.1 / 1.8 |
| Merge, keeping the smaller party's ID (rolled back) | 2,211 | 12.1 / 18.7 |

## 7. Sources, by move

**Moves 0 and 1: modeling the world, and entities**
- William Kent, *Data and Reality* (North-Holland, 1978; 3rd ed. 2012). The classic text on how the real world gets abstracted into records: what an entity is, what identity means, why categories leak. This is the book behind the question about how the real world gets depicted.
- Peter P. Chen, "The Entity-Relationship Model—Toward a Unified View of Data," *ACM Transactions on Database Systems* 1(1), 1976. Origin of entities, relationships and cardinality as a design notation.

**Move 2: identity**
- Getty Research Institute, ULAN (Union List of Artist Names) and AAT (Art & Architecture Thesaurus). These are the authority files the Met already links to. In this domain, they are where identity is defined.

**Moves 3 and 4: cardinality and normalization**
- E. F. Codd, "A Relational Model of Data for Large Shared Data Banks," *CACM* 13(6), 1970. Normalization as eliminating nonsimple domains, which corresponds to 1NF.
- E. F. Codd, "Further Normalization of the Data Base Relational Model," IBM Research Report RJ909, 1971 (also in Rustin, ed., *Data Base Systems*, Prentice-Hall, 1972). Where 2NF and 3NF are defined, via functional dependencies.
- William Kent, "A Simple Guide to Five Normal Forms in Relational Database Theory," *CACM* 26(2), 1983. The clearest short explanation of the normal forms. Read this one first.
- Kleppmann and Riccomini, DDIA 2nd ed., ch. 3: "Normalization, Denormalization, and Joins" and "Many-to-One and Many-to-Many Relationships."

**Move 5: derived data and deliberate denormalization**
- DDIA ch. 1, "Systems of Record and Derived Data," and ch. 3, on denormalization as derived data.
- Martin Fowler, "Schemaless Data Structures" (2013). The implicit schema always exists somewhere.

**Hierarchies and anti-patterns in SQL**
- Bill Karwin, *SQL Antipatterns* (Pragmatic Bookshelf, 2010; 2nd ed. 2022). Its "Jaywalking" chapter covers multiple values in one cell, which is the Met CSV's pipe-separated artist columns. "Naive Trees" compares adjacency list, path enumeration, nested sets and closure tables for `place`. "Entity-Attribute-Value" is the trap to avoid in phase 2.
- Joe Celko, *Trees and Hierarchies in SQL for Smarties* (Morgan Kaufmann, 2nd ed. 2012). The deep reference on hierarchies.
- PostgreSQL docs, "WITH Queries (Common Table Expressions)," including the SEARCH and CYCLE clauses (DDIA ref 42).

**Ordered lists**
- Joe Nelson, "User-defined Order in SQL" (begriffs.com, 2018), DDIA ref 16.

## Changelog

- **2026-12-26**: Section added; results links now point to `reports/`.
