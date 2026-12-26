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

| | Relational | Document |
|---|---|---|
| Design starts from | entities and functional dependencies | access patterns and aggregates |
| Unit of consistency | the transaction, across any rows | the document (multi-document needs a transaction and a replica set) |
| Redundancy | eliminated (normal forms) | chosen deliberately (extended reference) |
| Cost of a rename | 1 row, 1.4 ms warm | 1 party + 2,210 documents, 18.6 ms warm, not atomic across documents |
| Cost of an identity merge | depends on which ID survives: 0.8 ms (keep the larger) vs 16.5 ms (keep the smaller) | keep the larger: 2,211 documents, 18.5 ms; the other direction would rewrite 2,210 by count (not timed) |
| Cost of reading the page | 13 rows, 55 lines of SQL, 1.2 ms warm | 1 document, 2 lines, 1.0 ms warm |
| Where the schema lives | the database (DDL plus constraints) | the loader and readers, unless a validator is added |

Note: the Met CSV's pipe-packed columns are what you get when you force a document into a flat row. A one-to-few relationship has nowhere to go in a single row, so it gets packed with pipes. Your first single-table sketch was a document squashed into a row.

The graph column is added with `GRAPH-DESIGN.md`.
