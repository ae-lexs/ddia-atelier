# Findings backlog

Findings from the relational phase, to address later. Nothing here is fixed yet.

## Migration 004: `artwork.title` is multi-valued

**Applied 2026-12-26** as `postgres/migrations/004_title_split.sql` (brief 05b, D5): `title_display` and `title_original`.

`artwork.title` holds an original-language title and an English one joined by `|`. The pipe is in the Met source, not added by the ingest: object 45434 in `raw.met_objects` reads `「富嶽三十六景　神奈川沖浪裏」|Under the Wave off Kanagawa (Kanagawa oki nami ura), also known as The Great Wave, …`. reports/PROFILE.md §1.2 counts 9,579 rows (1.90%) with `|` in `Title`, at most 4 values per cell.

## `period` is free text

`period` has 71 spellings of Edo (Q4c), including typos, embedded line breaks and wrong dates. A future `period` table would use year intervals plus a certainty field.

## The Met CSV header is inconsistent

`AccessionYear` has no spaces while every other header has them (`Object Begin Date`), so snake-casing it gives `accessionyear` in `raw.met_objects`, not `accession_year`.

## Q3 cost scales with the sum of degrees of the frontier

The global edge set (`q3_two_hops.sql`, Q3b) took 2,044 ms, and the indexed local version (`q3_two_hops_local.sql`) 852 ms. In the run recorded in `reports/archive/RESULTS-postgres.md`: Q3b 2,016.8 ms cold and 1,914.3 ms warm; local 647.5 ms cold and 25.7 ms warm. Both return hop 1 = 2,689 and hop 2 = 18,739.

## Credit-line parser v1: the `, Inc.` run-on

v1 doesn't split at a comma before `Inc.`. When text follows `, Inc.` before the next comma, the segment runs on and matches nothing. 12 Met artworks lost a party they had under v0, 2 of them every party (object 11969 loses `The J. M. Kaplan Fund`). The list is `reports/REPARSE-credit-met-changes.csv`. A fix is a v2, diffed against every source before it is applied ([ADR-002](../adr/ADR-002-schema-evolution.md), decision 4).

## Credit-line parser v1: funds typed as persons

`purchased with funds provided by X` types X as `person` even when X is a fund (`Jack A. Jaffe/JRJ Fund`). Same route: a v2 with a diff ([ADR-002](../adr/ADR-002-schema-evolution.md)).

## Provenance parser: bracketed notes split by `;`, years taken from notes

The D7 rule splits on every `;`, so 12,919 segments carry half a bracketed note. The year rule excludes only balanced brackets, so it takes years from notes: 13 events end after 2026, and 5,513 in 2020 or later (aic 111442, event 6: 1894–2026). Needs a version column on `provenance_event` first, then a v2 that keeps brackets whole, diffed before apply ([ADR-002](../adr/ADR-002-schema-evolution.md), residual risk 1).

## Term identity is case-sensitive

508 Chicago labels differ from a Met term only in case (`abstraction`, `Abstraction`) and are separate terms. Folding case merges them, and any pair whose case means something. It needs its own diff before it is applied ([ADR-002](../adr/ADR-002-schema-evolution.md), residual risk 2).

## References

- The Met Open Access CSV: <https://github.com/metmuseum/openaccess>
- `reports/archive/RESULTS-postgres.md`, `reports/PROFILE.md`

## Changelog

- **2026-12-26**: Four parser and term defects from brief 05b, pointing to ADR-002.
- **2026-12-26**: Migration 004 applied.
- **2026-12-25**: The title split renumbered migration 004: 003 is the fairness indexes.
- **2026-12-25**: Created at the close of the relational phase.
