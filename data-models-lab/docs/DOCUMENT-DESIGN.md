# Document model v1: method, decisions, sources

Companion to `SCHEMA-DESIGN.md` (relational) and, later, a graph design doc. This file documents the MongoDB design with the same rigor as the relational one. Each model is designed **by its own method, for the same five questions**. Copying one model's shape into another store wouldn't be a fair comparison.

## Fairness rule for the comparison

- Each store is designed with its own method.
- No store gets precomputed answers. No materialized counts, no cached hop sets. Postgres has no materialized views, so Mongo gets no computed-pattern fields either.
- All stores load the same cleaned facts (`core.*`), so the identity work is identical, and only the model differs.

## The method: six moves

Relational design starts from **entities and dependencies**. The question it asks is what the facts are and what determines each one. Document design starts from **access patterns and aggregates**: what gets read together, what changes together, and what must stay consistent together.

**0. List the access patterns, with their frequency and shape.** Use the five questions, plus one write: renaming a party. For each, ask what is read, how often, and in what shape.

**1. Find the aggregate.** An aggregate is a cluster of data that is read and changed as a unit, and that is the boundary of a single atomic write. In MongoDB, a write to one document is atomic. Writes across documents are not, unless you use a transaction, which needs a replica set. Here the aggregate is **the artwork as a catalogue entry**: the page you first drew.

**2. For each relationship, decide whether to embed or reference.** Three questions decide it:
- **Cardinality on the "many" side.** One-to-few: embed. One-to-many: embed references. One-to-squillions: reference from the child to the parent.
- **Read together?** If the data is always read with the parent, embed.
- **Changes independently?** If it does and changes often, reference. If it rarely changes, copy it, and accept the cost of updating every copy.

**3. Choose the direction of each reference.** Put the array on the side whose cardinality is bounded. An artwork has a few constituents, so it stores their keys. A party has up to 2,210 works, so the party does **not** store them. An unbounded array is the classic anti-pattern: documents grow, writes rewrite them, and there's a 16 MB cap.

**4. Decide which fields to copy next to each reference (extended reference).** Copy what the read path needs, here the name and role, and accept write amplification on rename. Always keep the key next to the copy, so the reference survives.

**5. Index for the access patterns, and state where the schema lives.** Index for multikey array queries. Then decide whether the database enforces structure (a `$jsonSchema` validator, unique indexes) or the readers do. That's Fowler's question about where the schema lives.

## The design as built

```mermaid
classDiagram
    direction LR
    class artworks {
        _id : string  (artwork_id)
        source : {id, object_id, accession_number}
        title : {display, original, english}
        classification : string[]
        object_name, department, medium, dimensions
        date : {display, begin, end}
        culture, period, dynasty, reign
        credit_line, accession_year, is_public_domain
    }
    class constituent_ref {
        key : string  →constituents._id
        name, role, qualifier, nationality
        born, died, identity_basis, is_anonymous, order
    }
    class acquisition_ref {
        seq
        party_key : string  →parties._id
        party, party_kind, mode, year
    }
    class place_entry {
        relation
        path : string[]
        keys : string[]
    }
    class term_ref {
        key : string
        label, kind, aat
    }
    class constituents {
        _id, display_name, nationality, birth_year, death_year, ulan_uri, wikidata_uri
    }
    class parties {
        _id, name, party_kind
    }

    artworks *-- "0..n" constituent_ref : embedded
    artworks *-- "0..n" acquisition_ref : embedded
    artworks *-- "0..n" place_entry : embedded
    artworks *-- "0..n" term_ref : embedded
    constituent_ref ..> constituents : key (copied fields)
    acquisition_ref ..> parties : key (copied fields)
```

How to read the diagram: `*--` (filled diamond) means embedded, part of the same document and written atomically with it. `..>` (dashed arrow) means a reference by key to another collection, with a few fields copied next to the key.

**Indexes:** `{source.id, source.object_id}` (unique), `constituents.key`, `acquisition.party_key`, `period`, `date.begin`.

## Decisions, by move

| Relationship | Cardinality | Decision | Move | Consequence measured |
|---|---|---|---|---|
| artwork → its own fields | 1:1 | fields | 1 | — |
| artwork → constituents | one-to-few | embed reference plus copied name and role | 2, 4 | Q1 in 1 ms; rename cost |
| artwork → acquisition parties | one-to-few (per artwork) | embed reference plus copied name | 2, 4 | m6: 2,210 documents per rename |
| party → artworks | one-to-squillions (2,210) | **no array on party**; reference from the artwork | 3 | Q2 goes through a multikey index |
| artwork → places | one-to-few | embed the **precomputed path**, not the hierarchy | 2 | no recursion at read time, but a place rename rewrites every path |
| artwork → terms | one-to-few | embed | 2 | — |
| title | 1:2 (original, English) | split into a sub-document | 1 | the problem Postgres still has (migration 003) is fixed here |
| constituents, parties | entities | separate collections, for identity and the rename test | 5 | no unique index: a duplicate party would be accepted |

Choices Claude Code made where the brief left room: IDs are stored as strings. `terms` carries both subject and classification rows. `dynasty` and `reign` are included because Q1 reads them. m3a uses `$lookup` rather than `$graphLookup` (the reason is in the file header).

## What the design makes easy, hard, and invisible

- **Easy to write:** Q1, because the aggregate *is* the question: 2 lines against 55 of SQL. Q3 as a single pipeline is easy too. Every artwork document carries its edge keys, so a document works as a **node with its adjacency list attached** (120.9 ms, against 1,914 ms for the declarative SQL edge view). But it is **not the fastest**: hand-planned SQL with indexes does the same two hops in 25.7 ms warm.
- **Hard:**
  - Q4: scanning one attribute reads about 2 KB documents (row versus column storage, chapter 4).
  - Renames: write amplification proportional to fan-out.
  - Anything across aggregates is not atomic without a replica set.
- **Invisible:** the place hierarchy. Embedding the path turns the tree into strings, so "every work made anywhere within Japan" works only if the path happens to contain "Japan". Duplicate entities are also invisible, since nothing enforces uniqueness on `parties`.

## Measured results (warm, single runs; see the variance caveat)

| Question | Postgres ms | Mongo ms | Examined (PG rows / Mongo docs) | Lines (SQL / JS) |
|---|---|---|---|---|
| Q1, one artwork | 1.2 | 1.0 | 13 / 1 | 55 / 2 |
| Q2, same donor | 3.5 | 9.4 | 4,503 / 2,304 | 18 / 13 |
| Q3, declarative (edge view / one pipeline) | 1,914.3 | 120.9 | 1,615,978 / 26,876 | 36 / 29 |
| Q3, hand-planned (local frontier / app-side) | 25.7 | 91.4 | 47,103 / 24,120 | 45 / 20 |
| Q4, per period | 249.2 | 1,482.1 | 2,016,052 / 1,110,701 | 24 / 17 |

**Reading the table:**

- **At this scale everything is warm in memory, so point reads reach parity.** The locality advantage shows in what each store examines, 13 rows against 1 document, more than in milliseconds.
- **The differences that matter are in lines of code, in the shape of write costs, and in scans.**
- **Variance caveat:** single runs. Cold Mongo m3a measured 1,894, 551 and 734 ms over three runs. From the graph phase on, report the median and p95 over 10 warm runs.

**Sizes:** Mongo holds 652 MiB of data (278 MiB on disk, compressed). Documents average 1,356 B, and the largest is 33 KB (object 385517, with 149 constituents; this is where the Outlier pattern applies). Postgres `core` is 325 MiB of tables plus 217 MiB of indexes.

## Where this differs from the relational design, conceptually

| | Relational | Document |
|---|---|---|
| Design starts from | entities and functional dependencies | access patterns and aggregates |
| Unit of consistency | the transaction, across any rows | the document (multi-document needs a transaction and a replica set) |
| Redundancy | eliminated (normal forms) | chosen deliberately (extended reference) |
| Cost of a rename | 1 row, 1.4 ms warm | 1 party + 2,210 documents, 18.6 ms warm, not atomic across documents |
| Cost of an identity merge | depends on which ID survives: 0.8 ms (keep the larger) vs 16.5 ms (keep the smaller) | 2,211 documents, about 18.5 ms, either way |
| Cost of reading the page | 13 rows, 55 lines of SQL, 1.2 ms warm | 1 document, 2 lines, 1.0 ms warm |
| Where the schema lives | the database (DDL plus constraints) | the loader and readers, unless a validator is added |

Note: the Met CSV's pipe-packed columns are what you get when you force a document into a flat row. A one-to-few relationship has nowhere to go in a single row, so it gets packed with pipes. Your first single-table sketch was a document squashed into a row.

## Sources, by move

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
