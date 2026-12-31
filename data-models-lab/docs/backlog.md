# Findings backlog

Findings from the relational phase, to address later. Each is open unless it says it was applied or closed.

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

**Closed 2026-12-31** by parser v2 ([`REPARSE-credit-v2.md`](../reports/REPARSE-credit-v2.md)).

v1 doesn't split at a comma before `Inc.`. When text follows `, Inc.` before the next comma, the segment runs on and matches nothing. 4 artworks lost a fund they had under v0: the Met's 11969, 482551 and 489009, and Chicago's 5567. v2 adds one rule, tried last: `… Fund, Inc.` with text after it is that fund.

**The count was 12, and is 3 for the Met.** `make check-credit CANDIDATE=v1` counts a party as lost if its old name isn't part of any new name, and no new name is part of it. The other 9 were repairs: `Inc. Purchase Fund` became `Warner Communications, Inc. Purchase Fund`. With Chicago, never checked before, v1 lost a party in 8 artworks. v2 fixes 4; the other 4 are the next item.

## Credit-line parser v3: losses still open, wrong names and ignored text

4 Chicago artworks have lost a party since v1. They are accepted by name in [`ingest/check_credit.py`](../ingest/check_credit.py), which fails once one is fixed, so its entry has to be removed with the fix.

- **A line break before the year:** 90730, 90731 and 90732 (`Gift of Walter A. Netsch, Jr.`, line break, `1981`) have no party. `.` doesn't match a line break, so no rule matches the segment. Turning the line break into a space isn't enough: the party would become `Walter A. Netsch, Jr. 1981`, with the year inside the donor's name. `make check-credit` wouldn't catch that, because the old name is part of the new one. The fix has to take the year off, and needs a golden line for it. 344 credit lines contain a line break (232 Chicago, 112 Met).
- **`Collection, Inc.`:** 120173 (`Gift of Daniel Morris and Denis Gallion, Historical Design Collection, Inc.`) loses `Historical Design Collection`. The segment ends in `Inc.`, and the collection rule needs it to end in `Collection`.
- **A stray `of` in the donor's name:** Chicago's 189724 now has the donor `of Jack A. Jaffe/JRJ Fund`. The source itself says `purchased with funds provided by of Jack A. Jaffe/JRJ Fund`, and v1's rule takes everything after `by`. Nothing is lost, so `make check-credit` passes it. It isn't alone: 63 Chicago artworks have a donor whose name starts with `of `, 23 names in all (counted 2026-12-31, read-only), such as `of anonymous donor` (18) and `of David S. Logan` (16).
- **Text a rule ignores:** two rules use the start of a piece and drop the rest, without returning it as unmatched. The v3 should return it, or a "not understood" mark won't show it ([ADR-003](../adr/ADR-003-one-meaning-for-external-data.md), risk 2).
  - **v2's `Fund, Inc.` rule** ignores any text after it. In Met 11969, `The J. M. Kaplan Fund, Inc. and Mrs. Frederick A. Stoughton Gifts`, Mrs. Stoughton isn't even returned as unmatched.
  - **The `Purchase` rule,** since v0, ignores the rest of the piece: 2,101 Met artworks and 31 in Chicago (counted 2026-12-31, read-only). 2,059 say `Purchase by subscription` and name nobody. Others name a donor: `Purchase George White Thorne Bequest` (21, such as Met 78924), `Purchase Rogers Fund` (6).

## Going back to an earlier parser version

**Closed 2026-12-31** by `make rollback-credit TO=v1`, rehearsed there and back ([ADR-003](../adr/ADR-003-one-meaning-for-external-data.md), decision 5 and section 5). It prints what the earlier version loses and applies it. `make reparse-credit` still refuses a version that fails the check.

## After a rollback, a new ingest goes back to v2 without a warning

`make rollback-credit` changes the stored rows, not `VERSION` in `ingest/credit_line.py`. The next `make ingest-met` or `make ingest-aic` parses with `VERSION` again, and says nothing ([ADR-003](../adr/ADR-003-one-meaning-for-external-data.md), risk 3). It should warn when the stored `parser_version` and `VERSION` differ.

## The title rule is written twice, and leaves 447 titles unsplit

The rule that splits `original|display` is in migration 004 and in `ingest/met_to_core.py` (`title_parts`), and nothing ties them together: a known exception to [ADR-003](../adr/ADR-003-one-meaning-for-external-data.md), decision 2. It splits at the first `|` only, so 447 Met display titles still hold another one, such as object 36029 (counted 2026-12-31, read-only). Nothing marks them.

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

- **2026-12-31**: Added: a new ingest after a rollback should warn that the versions differ.
- **2026-12-31**: The way back to an earlier parser version closed: built and rehearsed.
- **2026-12-31**: Added: the way back to an earlier parser version, the title rule and its 447 titles, and the text two credit-line rules ignore.
- **2026-12-31**: The stray `of` in 189724's donor added for the v3, with the 62 other artworks like it.
- **2026-12-31**: The `, Inc.` run-on closed by parser v2, and the recount verified: v1 lost a party in 3 Met artworks, not 12, and in 5 in Chicago (recounted with `make check-credit CANDIDATE=v1`, over every stored credit line of both sources. A party is lost if its old name isn't part of any new name, and no new name is part of it). Two causes added for a v3.
- **2026-12-31**: The recount of the 12 Met regressions, to verify.
- **2026-12-26**: Four parser and term defects from brief 05b, pointing to ADR-002.
- **2026-12-26**: Migration 004 applied.
- **2026-12-25**: The title split renumbered migration 004: 003 is the fairness indexes.
- **2026-12-25**: Created at the close of the relational phase.
