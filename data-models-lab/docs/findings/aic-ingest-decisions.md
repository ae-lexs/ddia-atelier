# Chicago into `core`: what brief 05b's decisions produced

Brief 05b, change 5. The rules are D1, D2, D4, D6 and D7 of [`BRIEF-05b-aic-decisions.md`](../briefs/BRIEF-05b-aic-decisions.md), applied by [`ingest/aic_to_core.py`](../../ingest/aic_to_core.py) (`make ingest-aic`). Every number is in [`reports/INGEST-aic.md`](../../reports/INGEST-aic.md); the ledger entry is change 5 of [`reports/EVOLUTION-LEDGER.md`](../../reports/EVOLUTION-LEDGER.md).

## What was found

1. **Identity (D2): 2,696 merges, not 2,699.** The profile's 2,699 counts every agent with a name-and-dates match, the 3 ambiguous ones included. The rule merges only on exactly one candidate, so 2,699 − 3 = 2,696 agents keep a Met constituent, and 2,678 of those constituents now have artworks from both museums. The other 14,351 agents are `source_key` constituents. All 17,047 have a crosswalk row.
   - **Upper bracket, not applied:** name and birth year would match 3,551 agents (5 ambiguous); the name alone would match 4,846 (132 ambiguous). Between 855 and 2,150 more agents may be people the Met already holds. They are kept apart, because a false merge is worse than a missed one.
   - **Not used:** the one Chicago agent with a ULAN id matches a Met ULAN URI. D2 merges on names and dates only, so that agent merges only if its name and dates also match.

2. **Provenance (D7): 108,609 events from 36,154 texts, 38.05% resolved, mostly to the museum itself.** The median text has 3 segments, and 67.82% of segments carry a year.
   - **Resolution:** 41,331 events resolve to a party by an exact, unique name. 27,795 of them are `the Art Institute of Chicago`, the final owner.
   - **Prior owners:** only 13,536 of the other 80,814 events resolve (16.7%). The rest keep their `owner_text` and no party: possessives (`his daughter`, `his estate`), people named only in provenance, and names written differently from the credit line.
   - **Bracketed notes:** 12,919 segments have unbalanced brackets, because a `;` inside a bracketed note splits it. The rule splits on every `;`, as decided, so a note's halves land in two events.

3. **Places (D1): 649 of 1,643 origin names (39.50%) equal a Met place name, and they stay separate rows.** They carry 127,418 Chicago artworks. "Made in Japan" across both museums needs two predicates: the Met's `WITHIN` hierarchy, and Chicago's flat `origin_text` name.

4. **Terms (D4): the label is the identity, and it collides two ways.**
   - **Across kinds, within Chicago:** 371 labels are used under more than one kind, most often classification + subject (137) and classification + material (62). They are one `core.term` row with several `term_kind` links, so a label's kind lives on the link, not on the term.
   - **Across sources:** 56 Chicago labels equal a Met term exactly and share its row. For example, `Abstraction` is a subject at the Met and a style at Chicago. Another 508 differ from a Met term only in case (`abstraction`), so they are separate terms: the Met's normalization does not fold case.

5. **Extra fields (D6): 79 keys, about 2.1 kB per artwork.**
   - **Homeless:** 71 of the profile's 74 homeless fields. `style_titles`, `material_titles` and `technique_titles` got a home in D4.
   - **Homed but not loaded:** 8 fields with a profile home that duplicate a loaded field or fit it only partly: `fiscal_year`, `artist_id`, `artist_title`, `artist_titles`, `artist_display`, `classification_id`, `classification_ids`, `term_titles`.
   - **Every artwork has some:** all 140,380 artworks carry at least one extra field.

6. **Credit lines: v0 parses 84.54% (112,989 of 133,651), as the profile found.** An earlier run of this ingest gave 84.64%. It had collapsed the whitespace inside the stored text, which the Met's ingest doesn't do. That was reverted, so stored text is trimmed only (`clean`), and `norm` builds identity keys only. Parser v1 is change 6.

7. **Cross-source reloads are independent.** After a Met reload (`make ingest-met`), Chicago's crosswalk (17,047 rows), artist links (122,233) and provenance parties (41,331) were byte-identical (md5 of the ordered rows). A second Chicago ingest reproduced them the same way after its scoped delete had removed every Chicago row.

**Later, change 6 (parser v1, the same day):** v1 parses 123,626 Chicago lines (92.50%). Re-resolving provenance against v1's party set gives 41,197 resolved events, 134 fewer than above, because names such as `X, Inc.` replaced `X`. The numbers above are v0's. [`reports/REPARSE-credit.md`](../../reports/REPARSE-credit.md) has the details.

## References

- Art Institute of Chicago API, data dump and license notes: <https://api.artic.edu/docs/>
- Martin Kleppmann, *Designing Data-Intensive Applications*, ch. 2 (identity across sources, normalization).

## Changelog

- **2026-12-26**: A line added for change 6 (parser v1); the record above is unchanged.
- **2026-12-26**: Created with the Chicago ingest (brief 05b, change 5).
