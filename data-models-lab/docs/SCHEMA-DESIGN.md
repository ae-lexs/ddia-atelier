# Relational model v1: method, decisions, sources

Companion to `schema.sql`. This file spells out the method that produced the schema, so it can be reused on other domains.

## Entity-relationship diagram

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
        text title
        text classification
        text date_display
        int begin_year
        int end_year
        text culture
        text period
        text credit_line "system of record"
    }
    constituent {
        uuid constituent_id PK
        text display_name
        text nationality
        int birth_year
        int death_year
        text ulan_uri UK
        text wikidata_uri UK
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
        text label
        text aat_uri UK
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

## The method: seven moves, in order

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

## Decisions this produced

| Table | Why it exists | Move |
|---|---|---|
| `artwork` | The aggregate root | 1 |
| `constituent` and `artwork_constituent` | M:N relationship (Degas plus Hébrard); role depends on the pair | 3, 4 |
| `constituent_source_id` | One real person has many source IDs; merges Met and Chicago | 2 |
| `place` (self-referencing) | A hierarchy that differs by country (Kleppmann's Figure 3-6) | 3 |
| `party` and `artwork_acquisition` | Answers "same donor"; derived from `credit_line` | 5, 7 |
| `term` | Identity by AAT URI, not by label | 2 |
| `provenance_event` | Ordered one-to-many relationship; the original text is always kept | 3, 5 |
| `period`, `culture` as columns | No attributes of their own | 1, 5 |

## Where the relational model strains

These are the hooks for the next phases:

- **`place.parent_place_id` is an adjacency list, which is a graph stored in a table.** "Within" queries need `WITH RECURSIVE`. That's the 4-line Cypher versus 31-line SQL comparison from the chapter, on our own data.
- **Question 3 (two hops through shared artists or donors) is a self-join over two link tables.** Expressible, but it's where the graph model should win.
- **Chicago fields that the Met doesn't have have no home yet.** Phase 2 decides whether they go in new columns, a `jsonb` column, or stay only in `raw.*`. That's the schema-on-read versus schema-on-write test.
- **`provenance_event.seq` makes reordering mean renumbering.** In a document, the chain is just an array (DDIA references 16–18).

## Sources, by move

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
