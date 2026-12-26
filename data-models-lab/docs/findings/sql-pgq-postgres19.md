# SQL/PGQ is not in Postgres 19.0

The absorption test (ADR-001 §6) asked for Q3 at k = 3 written with SQL/PGQ (`CREATE PROPERTY GRAPH`, `GRAPH_TABLE`) if the lab's Postgres supports it. It doesn't.

**The probe**, against the lab's container, inside a transaction that is rolled back:

```
$ psql -XAt -c "SELECT version()" -c "BEGIN" \
       -c "CREATE PROPERTY GRAPH pgq_probe VERTEX TABLES (core.party)" -c "ROLLBACK"
PostgreSQL 19.0 (Debian 19.0-2.pgdg13+1) on aarch64-unknown-linux-gnu, compiled by gcc (Debian 14.2.0-19) 14.2.0, 64-bit
BEGIN
ERROR:  syntax error at or near "PROPERTY"
ROLLBACK
```

The parser doesn't know the statement, so there is no `GRAPH_TABLE` to write Q3 with.

**Why:** SQL/PGQ was committed for Postgres 19 and announced in the beta 1 release notes, then reverted on 2026-09-07, before the final release. The earliest release that can carry it is Postgres 20 (Neon's Postgres 19 feature page, below). The `docs/19` property-graph pages on postgresql.org still describe the feature; the shipped server is the authority, and the probe above is its answer.

**Consequence for ADR-001:** the in-Postgres alternative at depth 3 stays the hand-planned frontier (250.2 ms, p95 364.3, against Neo4j's 118.0, p95 161.4, in the final run). A recursive CTE is the other in-Postgres option, and it is not measured. When a Postgres release ships SQL/PGQ, the depth boundary should be measured again.

## References

- Neon, "PostgreSQL 19: SQL/PGQ Property Graph Queries" (records the 2026-09-07 revert). <https://neon.com/postgresql/postgresql-19/sql-pgq-graph-queries>
- PostgreSQL, "CREATE PROPERTY GRAPH" (devel / 19 documentation). <https://www.postgresql.org/docs/19/sql-create-property-graph.html>
- ISO/IEC 9075-16:2023, *SQL/PGQ: Property Graph Queries*.

## Changelog

- **2026-12-25**: Created, from the probe against `postgres:19.0`.
