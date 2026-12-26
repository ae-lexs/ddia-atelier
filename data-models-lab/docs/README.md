# Design documents: one problem, three models

Each data model in this lab is designed **by its own method**, for the same five questions over the same cleaned facts (`core.*`).

| Model | Store | Design doc | Method starts from |
|---|---|---|---|
| Relational | PostgreSQL | `RELATIONAL-DESIGN.md` | entities and functional dependencies |
| Document | MongoDB | `DOCUMENT-DESIGN.md` | access patterns and aggregates |
| Graph | Neo4j | `GRAPH-DESIGN.md` | the questions as paths (to come) |

## Shared skeleton

Every design doc has the same seven sections, in the same order, so the three can be read side by side:

1. **Method:** the moves, in order.
2. **Diagram** (Mermaid; rendered by GitHub).
3. **Decisions, by move:** every structural choice, the move that produced it, and its measured consequence.
4. **What the model makes easy, hard, and invisible.**
5. **Measured results** (warm; from the graph phase on, median and p95 of 10 runs).
6. **Revisions:** what reality forced after the first design (profiling, audits).
7. **Sources, by move.**

## Fairness rule for the comparison

- Each store is designed with its own method.
- No store gets precomputed answers. No materialized counts, no cached hop sets. Postgres has no materialized views, so Mongo gets no computed-pattern fields either.
- All stores load the same cleaned facts (`core.*`), so the identity work is identical, and only the model differs.

## The three models compared

| | Relational | Document | Graph |
|---|---|---|---|
| Design starts from | entities and functional dependencies | access patterns and aggregates | entities and the paths between them |
| Unit of consistency | the transaction, across any rows | the document (multi-document needs a transaction and a replica set) | the transaction, across any nodes and relationships |
| Redundancy | eliminated (normal forms) | chosen deliberately (extended reference) | none: a relationship is stored once, readable from both ends |
| Cost of a rename | 1 row, 1.2 ms warm | 1 party + 2,210 documents, 21.5 ms warm, not atomic across documents | 1 node, 5.2 ms warm, 4 db hits |
| Cost of an identity merge | depends on which ID survives: 7.0 ms (keep the larger) vs 16.0 ms (keep the smaller) | keep the larger: 2,211 documents, 21.1 ms; the other direction would rewrite 2,210 by count (not timed) | 1 node removed, 1 renamed, 1 relationship recreated (a relationship can't be repointed), 6.3 ms, one statement |
| Cost of reading the page | 13 rows, 55 lines of SQL, 1.2 ms warm | 1 document, 2 lines, 0.2 ms warm | 65 db hits, 25 lines of Cypher, 4.2 ms warm |
| Cost of two hops (Q3) | 2,309 ms declarative, 24.8 ms hand-planned (45 lines) | 146.4 ms in one pipeline, 48.1 ms app-side | 36.0 ms, one pattern (15 lines) |
| Where the schema lives | the database (DDL plus constraints) | the loader and readers, unless a validator is added | the loader, plus constraints and indexes; no property is required |

Note: the Met CSV's pipe-packed columns are what you get when you force a document into a flat row. A one-to-few relationship has nowhere to go in a single row, so it gets packed with pipes. Your first single-table sketch was a document squashed into a row.

Numbers are warm medians under the shared protocol: client wall time, no instrumentation (lab README, "Results across models"; `queries/RESULTS-all.md`).
