# Findings

One file per finding, named `<scope>-<topic>.md`. Findings are append-only: a later finding or a resolution line is added, and the original text isn't rewritten. Add the index row in the same commit as the finding.

## Index

| File | Date | Scope | What it found | Status |
|---|---|---|---|---|
| [`snowset-session-1.md`](snowset-session-1.md) | 2026-11-21 | `snowset` | Query skew, read-only against read-write load, warehouse sizes, and a cost knee past 16 nodes (Q1–Q6) | open: its "Open questions" |

## References

- Michael Nygard, "Documenting Architecture Decisions" (2011), the append-only convention borrowed here. <https://cognitect.com/blog/2011/11/15/documenting-architecture-decisions>

## Changelog

- **2026-12-26**: Created; `findings-session-1.md` moved here as `snowset-session-1.md`.
