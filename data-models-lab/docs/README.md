# Design documents: one problem, three models

Each data model in this lab is designed **by its own method**, for the same questions over the same cleaned facts (`core.*`), then measured under one protocol.

| Model | Store | Design doc | Report | Method starts from |
|---|---|---|---|---|
| Relational | PostgreSQL 19.0 | [`RELATIONAL-DESIGN.md`](RELATIONAL-DESIGN.md) | [`reports/INGEST-met.md`](../reports/INGEST-met.md) | entities and functional dependencies |
| Document | MongoDB 9.0.9 | [`DOCUMENT-DESIGN.md`](DOCUMENT-DESIGN.md) | [`reports/PROJECTION-mongo.md`](../reports/PROJECTION-mongo.md) | access patterns and aggregates |
| Graph | Neo4j 2026.11.0 Community | [`GRAPH-DESIGN.md`](GRAPH-DESIGN.md) | [`reports/PROJECTION-neo4j.md`](../reports/PROJECTION-neo4j.md) | entities and the paths between them (the questions as paths) |

The document store and the graph are **derived projections** of `core.*`: their loaders read the relational tables, not the CSV, so identity and parsing are decided once.

## Shared skeleton

Every design doc has the same seven sections, in the same order, so the three can be read side by side:

1. **Method:** the moves, in order.
2. **Diagram** (Mermaid; rendered by GitHub).
3. **Decisions, by move:** every structural choice, the move that produced it, and its measured consequence.
4. **What the model makes easy, hard, and invisible.**
5. **Measured results:** the shared protocol, warm median and p95 of 10 runs (below).
6. **Revisions:** what reality forced after the first design (profiling, audits, fairness fixes), and superseded numbers.
7. **Sources, by move.**

## The measurement protocol

Every query file in all three stores is measured by `make results-all` under [protocol v1](../../docs/measurement-protocol.md), profile A: a container restart, 1 cold run and 10 warm runs, one Python harness, and a separate profiling run. Every store runs in a 3 GiB container with a 1 GiB database cache. The output is [`reports/RESULTS-all.md`](../reports/RESULTS-all.md). **Deviation from v1:** the generator still prints a p95 of the 10 warm runs, which v1 no longer counts as a tail; read it as a near-maximum.

## Fairness rule for the comparison

- Each store is designed with its own method.
- No store gets precomputed answers. No materialized counts, no cached hop sets. Postgres has no materialized views, so Mongo gets no computed-pattern fields either.
- All stores load the same cleaned facts (`core.*`), so the identity work is identical, and only the model differs.
- A lookup one store gets from an index, the others get too: Neo4j's `:Party(name)` index matches Postgres's `UNIQUE (name, party_kind)` (`GRAPH-DESIGN.md` §6). So do Postgres's Q4 indexes on `period` and `begin_year` (migration 003). The review of what differs between the setups is [`findings/cross-model-consistency.md`](findings/cross-model-consistency.md). Every finding, with its scope and status, is indexed in [`findings/README.md`](findings/README.md).

## The three models compared

| | Relational | Document | Graph |
|---|---|---|---|
| Design starts from | entities and functional dependencies | access patterns and aggregates | entities and the paths between them |
| Unit of consistency | the transaction, across any rows | the document (multi-document needs a transaction and a replica set) | the transaction, across any nodes and relationships |
| Redundancy | eliminated (normal forms) | chosen deliberately (extended reference) | none: a relationship is stored once, readable from both ends |
| Reading the page (Q1) | a join across the link tables, or one row of the JSONB read model (`core.artwork_doc`) | one document | one pattern from the artwork node |
| Two hops (Q3) | declarative over an edge view, or hand-planned hop by hop | one pipeline, or application-side round trips | one pattern |
| A rename | one row; every JSONB copy too when the read model stays atomic with it | the party and every document that copies its name, not atomic across documents | one node |
| An identity merge | the cost depends on which ID survives | every citing document, either way | a relationship can't be repointed: delete and recreate it |
| Provenance (Q5, phase 2) | `provenance_event` rows, ordered by `seq` | an embedded `provenance[]`, ordered | `:OwnershipEvent` nodes chained by `NEXT` |
| Where the schema lives | the database (DDL plus constraints) | the loader and readers, unless a validator is added | the loader, plus constraints and indexes; no property is required |

Every number behind these rows is in [`reports/RESULTS-all.md`](../reports/RESULTS-all.md). The decision drawn from them is [ADR-001](../adr/ADR-001-data-model-selection.md). How the schema then changes, with a second source, is [ADR-002](../adr/ADR-002-schema-evolution.md), from [`reports/EVOLUTION-LEDGER.md`](../reports/EVOLUTION-LEDGER.md).

The Met CSV's pipe-packed columns are a document forced into a flat row: a one-to-few relationship has nowhere to go in a single row, so it gets packed with pipes.

## References

- Martin Kleppmann and Chris Riccomini, *Designing Data-Intensive Applications*, 2nd ed., O'Reilly, Chapter 3.
- PostgreSQL, `EXPLAIN`: <https://www.postgresql.org/docs/current/sql-explain.html>
- MongoDB, `explain`: <https://www.mongodb.com/docs/manual/reference/command/explain/>
- Neo4j Cypher Manual, `PROFILE` and db hits: <https://neo4j.com/docs/cypher-manual/current/planning-and-tuning/>
- Martin Fowler, CQRS: <https://martinfowler.com/bliki/CQRS.html>

## Changelog

- **2026-12-26**: Protocol cited from the repo's protocol v1; comparison table without copied numbers, provenance row from phase 2.
- **2026-12-26**: Link to ADR-002.
- **2026-12-25**: One naming scheme (`docs/findings/lab-structure-audit.md`): `ingest/` (source → core), `projection/` (core → each projection), `reports/`, queries in `queries/postgres|mongo|neo4j/` with one stem per question, one `make query`, `make ingest` and `make project` umbrellas; findings renamed `<scope>-<topic>.md` and indexed.
- **2026-12-25**: Comparison table from the rerun with `core.artwork_doc`; ADR-001's final decision.
- **2026-12-25**: ADR-001 revised after the absorption test (JSONB read model in Postgres; SQL/PGQ absent from Postgres 19).
- **2026-12-25**: Link to ADR-001.
- **2026-12-25**: Numbers from the equal memory budget; three-hop row; both merge directions in Mongo.
- **2026-12-25**: Brought up to date with the graph phase: the graph row, the stores' versions and reports, the measurement protocol, the `:Party(name)` fairness fix, the provenance row, links to each doc.
- **2026-12-25**: Graph column added to the comparison; numbers from the shared protocol.
- **2026-12-25**: First version: the shared skeleton, the fairness rule, relational against document.
