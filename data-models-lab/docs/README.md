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

One protocol for every query file in all three stores (`make results-all`, [`queries/RESULTS-all.md`](../queries/RESULTS-all.md)):

- **Runs:** restart the database container, then 1 cold run and 10 warm runs; report the cold time and the warm median, p95 and max.
- **Time:** client wall time from one Python harness (`tools/lab/protocol.py`), around sending the query through the store's driver and reading every row. No instrumentation: plain SQL, plain find / aggregate / update, Cypher without PROFILE. Writes include their commit.
- **Work:** a separate profiling run: rows read (Postgres `EXPLAIN (ANALYZE, BUFFERS)`), documents and keys examined (Mongo explain), db hits (Neo4j `PROFILE`).
- **Memory:** every store in a 3 GiB container with a 1 GiB database cache; Postgres also uses the OS page cache inside its limit.
- **Lines:** non-comment lines of query code.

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
| Cost of reading the page (Q1) | 13 rows, 55 lines of SQL, 1.7 ms warm; as a JSONB row (`q1_jsonb_read_model.sql`), 2 rows, 4 lines, 0.9 ms | 1 document, 2 lines, 0.1 ms warm | 65 db hits, 25 lines of Cypher, 3.4 ms warm |
| Cost of two hops (Q3) | 2,065 ms declarative, 22.8 ms hand-planned (45 lines) | 123.8 ms in one pipeline, 48.0 ms app-side end to end | 51.1 ms, one pattern (15 lines) |
| Cost of three hops | 250.2 ms, p95 364.3 (62 lines) | not written | 118.0 ms, p95 161.4 (24 lines) |
| Cost of a rename | 1 row, 0.5 ms warm; 47.6 ms with every JSONB copy, atomic | 1 party + 2,210 documents, 16.2 ms warm, not atomic across documents | 1 node, 4.7 ms warm, 4 db hits |
| Cost of an identity merge | depends on which ID survives: 1.8 ms (keep the larger) vs 10.7 ms (keep the smaller) | 2,211 documents either way: 16.5 ms (keep the larger) vs 26.4 ms (keep the smaller) | 1 node removed, 1 renamed, 1 relationship recreated (a relationship can't be repointed), 10.2 ms, one statement, 7.4 ms |
| Provenance (Q5) | designed (`provenance_event`), empty for the Met | not designed; `m5` reads a placeholder `provenance` array | not designed; `c5` reads a placeholder `OWNED_BY` type |
| Where the schema lives | the database (DDL plus constraints) | the loader and readers, unless a validator is added | the loader, plus constraints and indexes; no property is required |

The decision drawn from this table is [ADR-001](../adr/ADR-001-data-model-selection.md): Postgres alone, a normalized core plus a JSONB read model for the page; Neo4j only if a measured trigger is met (deep traversals with a p95 budget below Postgres's, or four or more hops).

How the schema then changes, with a second source, is [ADR-002](../adr/ADR-002-schema-evolution.md), from [`reports/EVOLUTION-LEDGER.md`](../reports/EVOLUTION-LEDGER.md).

Numbers are warm medians under the shared protocol (lab README, "Results across models").

Note: the Met CSV's pipe-packed columns are what you get when you force a document into a flat row. A one-to-few relationship has nowhere to go in a single row, so it gets packed with pipes. Your first single-table sketch was a document squashed into a row.

## References

- Martin Kleppmann and Chris Riccomini, *Designing Data-Intensive Applications*, 2nd ed., O'Reilly, Chapter 3.
- PostgreSQL, `EXPLAIN`: <https://www.postgresql.org/docs/current/sql-explain.html>
- MongoDB, `explain`: <https://www.mongodb.com/docs/manual/reference/command/explain/>
- Neo4j Cypher Manual, `PROFILE` and db hits: <https://neo4j.com/docs/cypher-manual/current/planning-and-tuning/>
- Martin Fowler, CQRS: <https://martinfowler.com/bliki/CQRS.html>

## Changelog

- **2026-12-26**: Link to ADR-002.
- **2026-12-25**: One naming scheme (`docs/findings/lab-structure-audit.md`): `ingest/` (source → core), `projection/` (core → each projection), `reports/`, queries in `queries/postgres|mongo|neo4j/` with one stem per question, one `make query`, `make ingest` and `make project` umbrellas; findings renamed `<scope>-<topic>.md` and indexed.
- **2026-12-25**: Comparison table from the rerun with `core.artwork_doc`; ADR-001's final decision.
- **2026-12-25**: ADR-001 revised after the absorption test (JSONB read model in Postgres; SQL/PGQ absent from Postgres 19).
- **2026-12-25**: Link to ADR-001.
- **2026-12-25**: Numbers from the equal memory budget; three-hop row; both merge directions in Mongo.
- **2026-12-25**: Brought up to date with the graph phase: the graph row, the stores' versions and reports, the measurement protocol, the `:Party(name)` fairness fix, the provenance row, links to each doc.
- **2026-12-25**: Graph column added to the comparison; numbers from the shared protocol.
- **2026-12-25**: First version: the shared skeleton, the fairness rule, relational against document.
