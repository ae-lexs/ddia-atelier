# Document model v1: method, decisions, sources

Design of the MongoDB store (`artworks`, `constituents`, `parties`). It follows the shared skeleton described in `docs/README.md`, and is read alongside `RELATIONAL-DESIGN.md` and `GRAPH-DESIGN.md`.

## 1. Method: six moves, in order (0–5)

Relational design starts from **entities and dependencies**. The question it asks is what the facts are and what determines each one. Document design starts from **access patterns and aggregates**: what gets read together, what changes together, and what must stay consistent together.

**0. List the access patterns, with their frequency and shape.** Use the five questions, plus one write: renaming a party. For each, ask what is read, how often, and in what shape.

**1. Find the aggregate.** An aggregate is a cluster of data that is read and changed as a unit, and that is the boundary of a single atomic write. In MongoDB, a write to one document is atomic. Writes across documents are not, unless you use a transaction, which needs a replica set. Here the aggregate is **the artwork as a catalogue entry**: the page you first drew.

**2. For each relationship, decide whether to embed or reference.** Three questions decide it:
- **Cardinality on the "many" side.** One-to-few: embed. One-to-many: embed references. One-to-squillions: reference from the child to the parent.
- **Read together?** If the data is always read with the parent, embed.
- **Changes independently?** If it does and changes often, reference. If it rarely changes, copy it, and accept the cost of updating every copy.

**3. Choose the direction of each reference.** Put the array on the side whose cardinality is bounded. An artwork has a few constituents, so it stores their keys. A party has up to 2,210 works, so the party does **not** store them. An unbounded array is the classic anti-pattern: documents grow, writes rewrite them, and there's a 16 MB cap.

**4. Decide which fields to copy next to each reference (extended reference).** Copy what the read path needs and accept write amplification on rename. Keep the rule from the relational design: **copied fields describe the target entity, link fields describe the pair.** Here the copies are the constituent's name, nationality, born, died, identity_basis and is_anonymous. `role`, `qualifier` and `order` are attributes of the link, not copies. Every copied field widens the rename blast radius, so a change to any of them rewrites every copy. Always keep the key next to the copy, so the reference survives.

**5. Index for the access patterns, and state where the schema lives.** Index for multikey array queries. Then decide whether the database enforces structure (a `$jsonSchema` validator, unique indexes) or the readers do. That's Fowler's question about where the schema lives.

## 2. Diagram

```mermaid
classDiagram
    direction LR
    class artworks {
        string _id
        string source_id
        string source_object_id
        string source_accession_number
        string title_display
        string title_original
        string title_english
        List~string~ classification
        string object_name
        string department
        string medium
        string dimensions
        string date_display
        int date_begin
        int date_end
        string culture
        string period
        string dynasty
        string reign
        string credit_line
        int accession_year
        bool is_public_domain
    }
    class constituent_ref {
        string key
        string name
        string nationality
        int born
        int died
        string identity_basis
        bool is_anonymous
        string role
        string qualifier
        int order
    }
    class acquisition_ref {
        int seq
        string party_key
        string party
        string party_kind
        string mode
        int year
    }
    class place_entry {
        string relation
        List~string~ path
        List~string~ keys
    }
    class term_ref {
        string key
        string label
        string kind
        string aat
    }
    class provenance_entry {
        int seq
        string owner_text
        int start_year
        int end_year
        string party_key
    }
    class constituents {
        string _id
        string display_name
        string alpha_sort
        string nationality
        int birth_year
        int death_year
        string bio_display
        string gender
        string identity_basis
        bool is_anonymous
        string ulan_uri
        string wikidata_uri
    }
    class parties {
        string _id
        string name
        string party_kind
        string constituent_key
    }

    artworks *-- "0..n" constituent_ref : embedded
    artworks *-- "0..n" acquisition_ref : embedded
    artworks *-- "0..n" place_entry : embedded
    artworks *-- "0..n" term_ref : embedded
    artworks *-- "0..n" provenance_entry : embedded, ordered
    provenance_entry ..> parties : party_key when resolved
    constituent_ref ..> constituents : key plus copied fields
    acquisition_ref ..> parties : party_key plus copied fields
```

Diagram notes. Mermaid class members can't contain braces, so sub-documents are written with prefixes: `source_*` stands for `source.{id, object_id, accession_number}`, `title_*` for `title.{display, original, english}`, and `date_*` for `date.{display, begin, end}`. In `constituent_ref`, the fields from `name` to `is_anonymous` are copies of the constituent, and `role`, `qualifier` and `order` belong to the link. `parties.constituent_key` is null in all 17,932 documents.

How to read the diagram: `*--` (filled diamond) means embedded, part of the same document and written atomically with it. `..>` (dashed arrow) means a reference by key to another collection, with a few fields copied next to the key.

**Indexes:** `{source.id, source.object_id}` (unique), `constituents.key`, `acquisition.party_key`, `period`, `date.begin`.

## 3. Decisions, by move

| Relationship | Cardinality | Decision | Move | Consequence measured |
|---|---|---|---|---|
| artwork → its own fields | 1:1 | fields | 1 | — |
| artwork → constituents | one-to-few | embed reference; copy name, nationality, born, died, identity_basis, is_anonymous; link fields role, qualifier, order | 2, 4 | Q1 in 1 ms; 6 copied fields can each trigger a mass rewrite |
| artwork → acquisition parties | one-to-few (per artwork) | embed reference; copy name and party_kind; link fields seq, mode, year | 2, 4 | m6: 2,210 documents per rename |
| party → artworks | one-to-squillions (2,210) | **no array on party**; reference from the artwork | 3 | Q2 goes through the multikey index on `acquisition.party_key` (m2: 4,498 keys examined, against 4,503 link rows read in Postgres) |
| artwork → places | one-to-few | embed the **precomputed path** (one element per level) plus the key of every ancestor | 2 | "within Japan" is an exact array match (253 docs); unindexed; a place rename rewrites every path |
| artwork → terms | one-to-few | embed | 2 | — |
| title | 1:2 (original, English) | split into a sub-document | 1 | fixed what Postgres packed (backlog item 1); Postgres caught up with migration 004 (2026-12-26), and the projection now reads the split from `core` |
| constituents, parties | entities | separate collections, for identity and the rename test | 5 | no unique index: a duplicate party would be accepted |

Choices Claude Code made where the brief left room: IDs are stored as strings. `terms` carries both subject and classification rows. `dynasty` and `reign` are included because Q1 reads them. m3a uses `$lookup` rather than `$graphLookup` (the reason is in the file header).

## 4. What the model makes easy, hard, and invisible

- **Easy to write:** Q1, because the aggregate *is* the question: 2 lines against 55 of SQL. Q3 as a single pipeline is easy too. Every artwork document carries its edge keys, so a document works as a **node with its adjacency list attached** (120.9 ms, against 1,914 ms for the declarative SQL edge view). But it is **not the fastest**: hand-planned SQL with indexes does the same two hops in 25.7 ms warm.
- **Hard:**
  - Q4: scanning one attribute reads whole documents, about 1.3 KB each on average (1,314 B after the title fix), against narrow columns in Postgres (row versus column storage, chapter 4).
  - Renames: write amplification proportional to fan-out.
  - Anything across aggregates is not atomic without a replica set.
- **Invisible:** the downward direction of the place tree. Each document knows its own ancestors (path plus keys), so "within Japan" works as an exact match. But there's no way to ask for a place's children, or for places that no artwork links to. Also invisible: duplicate entities, since nothing enforces uniqueness on `parties`, and dangling references, since `terms[].key` and `places[].keys` point to Postgres IDs that no Mongo collection holds.

## 5. Measured results

Protocol (the same for all three stores): restart the database container, then 1 cold run and 10 warm runs. Times are client wall time in one Python harness, with no instrumentation (plain SQL, plain find / aggregate / update, Cypher without PROFILE), around sending the query and reading every row; writes include their commit. Work comes from a separate profiling run. Every store runs in a 3 GiB container with a 1 GiB database cache. Cells are warm median / p95 ms. Full tables, cold and max included: [`reports/RESULTS-all.md`](../reports/RESULTS-all.md) (`make results-all`). Mongo's operations are the ones each `.js` file prints with `LAB_SPEC=1`, replayed with pymongo; m3b is timed end to end, the three finds plus the client work that derives the next keys.

| Question | Postgres ms | Mongo ms | Examined (PG rows / Mongo docs) | Lines (SQL / JS) |
|---|---|---|---|---|
| Q1, one artwork | 1.7 / 2.6 | 0.1 / 0.3 | 13 / 1 | 55 / 2 |
| Q2, same donor | 4.1 / 5.4 | 8.0 / 8.8 | 4,503 / 2,304 | 18 / 13 |
| Q3, declarative (edge view / one pipeline) | 2,065.0 / 2,163.7 | 123.8 / 166.7 | 1,615,978 / 26,876 | 36 / 29 |
| Q3, hand-planned (local frontier / app-side, end to end) | 22.8 / 28.1 | 48.0 / 86.4 | 47,103 / 24,120 | 45 / 20 |
| Q3, app-side round trips only (keys precomputed) | | 51.5 / 68.2 | / 24,120 | |
| Q4, per period | 267.2 / 303.5 | 1,388.4 / 1,997.2 | 1,603,627 / 1,110,701 | 24 / 17 |
| Q5, provenance | 163.4 / 241.2 | 330.5 / 397.7 | 504,014 / 504,014 | 12 / 6 |
| Rename a party | 0.5 / 5.9 | 16.2 / 20.0 | 1 / 2,211 | 1 / 6 |
| Merge, keeping the larger party | 1.8 / 2.8 | 16.5 / 29.6 | 7 / 2,213 | 3 / 9 |
| Merge, keeping the smaller party (PG rolled back, Mongo reverted by hand) | 10.7 / 15.7 | 26.4 / 33.1 | 2,214 / 2,211 | 2 / 7 |

**Reading the table:**

- **The point read is the document model's question.** m1 reads 1 document in 0.1 ms; Q1 reads 13 rows in 1.7 ms, with 55 lines of SQL against 2. The same document as a JSONB row in Postgres (q1c) reads in 0.9 ms, which is why ADR-001 keeps the document shape and drops the document store.
- **Every other question goes to Postgres or Neo4j.** Q2 is 2.0 times slower than in Postgres, Q4 5.2 times.
- **The write costs have the shape the model predicts.** A rename rewrites 2,210 documents (16.2 ms) against 1 row (0.5 ms), and the direction of a merge matters less in Mongo (16.5 against 26.4 ms) than in Postgres (1.8 against 10.7) because the larger side's copies are rewritten either way.
- **The client work in m3b is not resolved by this run:** end to end took 48.0 ms and round trips only 51.5, so the client work is inside the run-to-run noise (the previous run measured 37.8 against 33.6).

## 6. Revisions

An audit of the built collections against this document found 14 differences (`docs/findings/mongo-design-vs-implementation.md`). The corrections above fix the claims in this document. These are the decisions on what remains:

- **Dangling references** (`terms[].key`, `places[].keys`): kept. They make the absence of foreign keys in the document model visible. A key is just a string, and nothing checks that its target exists.
- **Classification stored twice** (`classification[]` and as terms entries): kept for v1, and noted as accidental redundancy. It's a copy with no reader that needs it, so it's write amplification bought for nothing.
- **Missing values stored as null, not omitted:** kept, so that every document has the same shape and query predicates are the same as in SQL. Omitting the fields would save bytes and turn `$exists` into the test. That's a real document-model choice, and this design takes the uniform side on purpose.
- **`title.english` = display when there's no pipe: a semantic bug, fixed in the loader.** It labeled every unpiped title as English, whatever its language. Now `english` is set only when the source supplies a pipe-separated English part, and is null otherwise. `display` is always the source title.
- **No m5:** added. `q5_provenance.js` returns nothing for the Met, matching Q5.
- **Both merge directions are timed.** m6 (b′) keeps the smaller party's key, rewriting the 2,210 artworks that cite the larger one, and is reverted by hand; and m3b is timed end to end, its client work included, beside its round trips alone.
- **Provenance: an embedded, ordered `provenance[]` (brief 05b, D7).** One-to-few and ordered, read whole with its artwork: the document model's strength (DDIA's reorderable list: the order is the array's, and reordering rewrites one document). `party_key` is set only when the owner resolved to a party. This supersedes the next bullet.
- **A source's extra fields are plain top-level fields (brief 05b, D6).** Chicago's fields that no question reads (`artwork.extra` in Postgres) are merged into the document as they are. Mongo needed no change to accept them; nothing checks their names or types, and the projection refuses only a clash with a modelled field.
- **Provenance is undesigned in the document model.** The diagram has no provenance; `provenance` in `q5_provenance.js` is a placeholder array for phase 2, absent from every document, as `OWNED_BY` is in the graph (`GRAPH-DESIGN.md` §6). Only the relational model designs it (`provenance_event`).

**Superseded: single-run numbers (session 3, `reports/archive/RESULTS-mongo.md`).** Before the graph phase, §5 reported one warm run per query. They are kept here and replaced above by the shared protocol:

| Question | Postgres ms | Mongo ms | Examined (PG rows / Mongo docs) | Lines (SQL / JS) |
|---|---|---|---|---|
| Q1, one artwork | 1.2 | 1.0 | 13 / 1 | 55 / 2 |
| Q2, same donor | 3.5 | 9.4 | 4,503 / 2,304 | 18 / 13 |
| Q3, declarative (edge view / one pipeline) | 1,914.3 | 120.9 | 1,615,978 / 26,876 | 36 / 29 |
| Q3, hand-planned (local frontier / app-side) | 25.7 | 91.4 | 47,103 / 24,120 | 45 / 20 |
| Q4, per period | 249.2 | 1,482.1 | 2,016,052 / 1,110,701 | 24 / 17 |

The variance caveat they carried: cold Mongo m3a measured 1,894, 551 and 734 ms over three runs.

**Superseded: instrumented protocol (commit 40feea3).** The first run of the shared protocol timed each store with its own server-side instrument (EXPLAIN ANALYZE, explain executionTimeMillis, PROFILE), so timing and profiling were the same run and the instruments differed by store. Replaced by the uninstrumented client-side timing in §5:

| Question | Postgres ms | Mongo ms | Examined (PG rows / Mongo docs) | Lines (SQL / JS) |
|---|---|---|---|---|
| Q1, one artwork | 0.2 / 0.3 | 0 / 0 (under 1 ms) | 13 / 1 | 55 / 2 |
| Q2, same donor | 3.4 / 3.9 | 8.0 / 8.0 | 4,503 / 2,304 | 18 / 13 |
| Q3, declarative (edge view / one pipeline) | 2,829.1 / 3,020.6 | 112.5 / 160.6 | 1,615,978 / 26,876 | 36 / 29 |
| Q3, hand-planned (local frontier / app-side) | 25.5 / 28.9 | 69.2 / 106.3 (client wall, 3 round trips) | 47,103 / 24,120 | 45 / 20 |
| Q4, per period | 302.0 / 343.1 | 1,479.0 / 2,480.3 | 2,016,052 / 1,110,701 | 24 / 17 |
| Q5, provenance | 184.1 / 221.6 | 415.0 / 639.6 | 504,014 / 504,014 | 12 / 6 |
| Rename a party | 0.1 / 0.2 | 16.4 / 19.9 (client wall) | 1 / 2,210 | 1 / 6 |
| Merge, keeping the larger party | 1.6 / 1.8 | 17.7 / 21.4 (client wall) | 7 / 2,211 | 3 / 9 |

**Superseded: uniform harness, unequal memory (commit 790f6b0's run).** Timed as in §5, but with each store's default cache (Postgres `shared_buffers` 128 MB, Mongo 3.4 GiB, Neo4j 512 MiB, no container limits), without the Q4 indexes in Postgres, and with m3b timed as round trips only. Replaced by the equal memory budget in §5:

| Question | Postgres ms | Mongo ms | Examined (PG rows / Mongo docs) | Lines (SQL / JS) |
|---|---|---|---|---|
| Q1, one artwork | 1.2 / 1.5 | 0.2 / 2.1 | 13 / 1 | 55 / 2 |
| Q2, same donor | 3.4 / 3.5 | 10.3 / 11.5 | 4,503 / 2,304 | 18 / 13 |
| Q3, declarative (edge view / one pipeline) | 2,308.5 / 2,506.3 | 146.4 / 220.0 | 1,615,978 / 26,876 | 36 / 29 |
| Q3, hand-planned (local frontier / app-side, 3 round trips) | 24.8 / 32.6 | 48.1 / 67.8 | 47,103 / 24,120 | 45 / 20 |
| Q4, per period | 297.6 / 384.7 | 1,319.4 / 1,597.4 | 2,016,052 / 1,110,701 | 24 / 17 |
| Q5, provenance | 142.3 / 183.4 | 350.7 / 399.0 | 504,014 / 504,014 | 12 / 6 |
| Rename a party | 1.2 / 4.2 | 21.5 / 26.6 | 1 / 2,211 | 1 / 6 |
| Merge, keeping the larger party | 7.0 / 10.7 | 21.1 / 26.8 | 7 / 2,213 | 3 / 9 |

**Superseded: equal budget, before the JSONB read model (commit 79d8e82's run).** Timed as in §5, under the same budget, but before migration 005 put `core.artwork_doc` (753 MB) in Postgres's 1 GiB cache. The stores the table didn't touch moved too between the two runs (Neo4j's two-hop pattern 20.3 → 51.1 ms), so the difference between the two runs is mostly run-to-run variance on this machine, not the table; the cause is not isolated.

| Question | Postgres ms | Mongo ms | Examined (PG rows / Mongo docs) | Lines (SQL / JS) |
|---|---|---|---|---|
| Q1, one artwork | 3.1 / 5.2 | 0.4 / 0.5 | 13 / 1 | 55 / 2 |
| Q2, same donor | 3.5 / 5.0 | 5.6 / 7.7 | 4,503 / 2,304 | 18 / 13 |
| Q3, declarative (edge view / one pipeline) | 1,912.9 / 2,296.2 | 115.3 / 132.3 | 1,615,978 / 26,876 | 36 / 29 |
| Q3, hand-planned (local frontier / app-side, end to end) | 19.4 / 21.3 | 37.8 / 48.5 | 47,103 / 24,120 | 45 / 20 |
| Q3, app-side round trips only (keys precomputed) | | 33.6 / 43.5 | / 24,120 | |
| Q4, per period | 273.5 / 307.3 | 1,356.8 / 1,637.0 | 1,603,627 / 1,110,701 | 24 / 17 |
| Q5, provenance | 163.3 / 183.2 | 294.1 / 364.8 | 504,014 / 504,014 | 12 / 6 |
| Rename a party | 0.7 / 11.1 | 17.2 / 19.5 | 1 / 2,211 | 1 / 6 |
| Merge, keeping the larger party | 1.1 / 1.8 | 19.2 / 24.9 | 7 / 2,213 | 3 / 9 |
| Merge, keeping the smaller party (PG rolled back, Mongo reverted by hand) | 12.1 / 18.7 | 26.6 / 32.8 | 2,214 / 2,211 | 2 / 7 |

## 7. Sources, by move

**Moves 0 and 1: aggregates and access patterns**
- Pramod Sadalage and Martin Fowler, *NoSQL Distilled* (Addison-Wesley, 2012), ch. 2, "Aggregate Data Models." The aggregate-oriented view of document stores.
- Martin Fowler, "Aggregate Oriented Database" (martinfowler.com, 2012).
- Eric Evans, *Domain-Driven Design* (Addison-Wesley, 2003), ch. 6, "Aggregates." The origin of the aggregate as a consistency boundary.
- Vaughn Vernon, "Effective Aggregate Design," parts I–III (dddcommunity.org, 2011). Small aggregates, and references by identity.
- Alex DeBrie, *The DynamoDB Book* (2020), and Rick Houlihan's AWS re:Invent talks on advanced DynamoDB design (2018–2019). The strongest statement of "list the access patterns first."

**Moves 2 and 3: embed versus reference, and the direction of references**
- William Zola, "6 Rules of Thumb for MongoDB Schema Design" (mongodb.com, 2014). DDIA ref 11: one-to-few, one-to-many, one-to-squillions.
- Sidney Andrews and Christopher McClister, "Data Modeling in Azure Cosmos DB" (Microsoft Learn, 2023). DDIA ref 12: when to embed, when to reference.
- DDIA 2nd ed., ch. 3: "The document data model for one-to-many relationships," "Data locality for reads and writes," and the one-to-few note.

**Move 4: extended reference and patterns**
- Daniel Coupal and Ken Alger, "Building with Patterns" series (mongodb.com blog, 2019): the Extended Reference, Subset, Outlier, Computed, Bucket, Attribute and Polymorphic patterns. Extended Reference is the one used here. Computed is deliberately not used, per the fairness rule.

**Move 5: where the schema lives**
- Martin Fowler, "Schemaless Data Structures" (2013). DDIA ref 19.
- MongoDB manual, "Schema Validation" (`$jsonSchema`). The mechanism for moving the schema from the readers into the database, if phase 2 chooses to.

## Changelog

- **2026-12-26**: Section added; results links now point to `reports/`.
