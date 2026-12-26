# Findings

One file per finding, named `<scope>-<topic>.md`. Findings are append-only: a later finding or a resolution line is added, and the original text isn't rewritten. A note written about one run stays in that run's folder under `runs/`, and is indexed here. Add the index row in the same commit as the finding.

## Index

| File | Date | Scope | What it found | Status |
|---|---|---|---|---|
| [`runs/trigger-retries/drain-note.md`](../../runs/trigger-retries/drain-note.md) | 2026-12-12 | run `trigger-retries` | The host slept twice during the drain after phase E, so the drain time includes frozen time | resolved: `make phases` now holds `caffeinate` through the drain and records host sleeps, and the report flags an overlapping drain |

## References

- Michael Nygard, "Documenting Architecture Decisions" (2011), the append-only convention borrowed here. <https://cognitect.com/blog/2011/11/15/documenting-architecture-decisions>

## Changelog

- **2026-12-26**: Created; indexes the `trigger-retries` drain note.
