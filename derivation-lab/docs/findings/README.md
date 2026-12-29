# Findings

One file per finding, named `<scope>-<topic>.md`. Findings are append-only: a later finding or a resolution line is added, and the original text isn't rewritten. Add the index row in the same commit as the finding.

The lab's other results are in its [reports](../../reports/).

## Index

| File | Date | Scope | What it found | Status |
|---|---|---|---|---|
| [`postgres-slow-after-restart.md`](postgres-slow-after-restart.md) | 2026-12-29 | `postgres` | Commits are slow for about 4 minutes after a restart, with no reader | open: cause not proven, seen once |
| [`duckdb-slow-first-run.md`](duckdb-slow-first-run.md) | 2026-12-29 | `duckdb` | The analyst's question can take 12 to 23 s the first time in a new DuckDB shell, then about a second or less | open: cause not known |

## References

- Michael Nygard, "Documenting Architecture Decisions" (2011), the append-only convention borrowed here. <https://cognitect.com/blog/2011/11/15/documenting-architecture-decisions>

## Changelog

- **2026-12-29**: Slow first run in DuckDB indexed.
- **2026-12-29**: Created; indexes the slow start after a restart.
