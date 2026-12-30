# Findings

One file per finding, named `<scope>-<topic>.md`. Findings are append-only: a later finding or a resolution line is added, and the original text isn't rewritten. Add the index row in the same commit as the finding.

The lab's other results are in its [reports](../../reports/).

## Index

| File | Date | Scope | What it found | Status |
|---|---|---|---|---|
| [`source-extra-has-two-meanings.md`](source-extra-has-two-meanings.md) | 2026-12-29 | `source` | Vendor 1 includes its surcharges in `extra`; vendor 2 doesn't | confirmed in May to July 2026 |
| [`source-null-is-not-zero.md`](source-null-is-not-zero.md) | 2026-12-29 | `source` | Rows with a null congestion surcharge are often short by exactly $2.50 | confirmed; what the $2.50 is, inferred |

## Changelog

- **2026-12-29**: Created; indexes the two findings from the profile.
