# Chicago's raw data against the current schema

Brief 05, A3. The full numbers are in [`reports/PROFILE-aic.md`](../../reports/PROFILE-aic.md) (`make profile-aic`), and the load in [`ingest/aic_to_raw.py`](../../ingest/aic_to_raw.py) (`make ingest-aic-raw`). This finding lists where Chicago's data and the current `core` schema disagree, with the numbers. It proposes no mapping, migration or projection: those wait for decisions.

## What was found

1. **The brief's license premise holds for artworks, not for every endpoint.** Each endpoint's own `license_text` says artworks are CC0 except `description`. But `places` is CC BY 4.0 as a whole, with Getty TGN data under ODC-By. `places` (4,195 records) was therefore not loaded. `description` was removed from every artwork (140,380) and every agent (17,047), although the agents' license is CC0 throughout.

2. **Identity: the shared identifiers are almost empty.** Of 17,047 Chicago agents, 1 has a ULAN id and 0 have a Wikidata id. The Met has 16,066 constituents with a ULAN URI and 20,211 with a Wikidata URI. The ULAN and Wikidata rules match 1 and 0 agents. Only names are left:

   | Rule | Chicago agents matched | Ambiguous (> 1 Met constituent) |
   |---|---|---|
   | Name, birth year and death year | 2,699 (15.83%) | 3 |
   | Name and birth year | 3,551 (20.83%) | 5 |
   | Name only | 4,846 (28.43%) | 132 |

   The Met's identity rule (migration 002: ULAN, then Wikidata, then name plus biography) would place nearly every Chicago agent under its third, weakest basis. Chicago agents have no nationality, gender or display biography, so the Met's name-plus-biography key can't be built for them. Chicago has `agent_type_title` instead: Individual 14,323, Corporate Body 1,805, Culture 377, and others. `core.constituent` has no column for it.

3. **Provenance is structured enough to parse, and the Met has none.** `provenance_text` is filled for 36,154 artworks (25.75%), while `core.provenance_event` is empty.
   - **Segments:** 96.02% of texts use `;` as the segment separator, with a median of 3 segments and a maximum of 27.
   - **Years and the final transfer:** 99.86% contain a year. 80.15% end with a transfer to the Art Institute and a year.
   - **Verbs:** `given to` 58.21%, `sold to` 38.11%, `by descent` 23.61%, `bequeathed` 12.13%.
   - **Notes and uncertainty:** 37.39% carry a bracketed note (`[see Pinto 1987]`, `[copy of invoice in curatorial object file]`). Uncertainty markers are rare: `possibly`/`probably` 2.74%, `?` 1.84%.
   - **Dates:** they come at three precisions: a year, `by` a year (19.73%), and full dates (`June 7, 1934`).

4. **The credit line: v0 parses 84.54% unchanged, against 88.87% for the Met.** It finds a party in 112,989 of 133,651 Chicago credit lines. The misses are of three kinds:
   - **Splitting on commas cuts names.** The fragments `Inc.` (1,869) and `Jr.` (1,427) come from names that contain a comma, so the segments around them are wrong too.
   - **Chicago's own phrasing isn't in v0's rules.** `Endowment` (`Kate S. Buckingham Endowment`, 1,081 lines with no party), `purchased with funds provided by …` (6,784 lines start `Purchased with funds`), `… Memorial`, `Allocation`, and a lower-case `gift of` after a comma.
   - **Anonymous gifts:** `Anonymous gift`, 534 lines.

   Some parses that v0 counts as successes are only partial: `U.L.A.E. Collection acquired through a challenge grant of Mr. and Mrs. Thomas Dittmer` (3,179) matches no rule, while other segments in the same lines do.

5. **Vocabulary: Chicago has five kinds; we have two.** Chicago links an artwork to classification (98.53% of artworks), material (69.99%), style (29.07%), technique (22.92%) and subject (21.96%), each as an id array plus a parallel title array.
   - **Shape:** in 100% of filled records the two arrays have the same length, and every id resolves in `raw.aic_category_terms`.
   - **What `core.term` can hold:** `artwork_term.term_kind` takes only `tag` or `classification`, so style, material and technique have no kind to go to.
   - **No identifiers:** fewer than 1.1% of Chicago's terms carry an AAT id, while 1,080 of the Met's 1,910 terms (56.5%) carry an AAT URI.
   - **Little overlap with the Met's labels:** an exact, case-insensitive label match covers 73 of 1,083 classifications and 530 of 3,053 subjects.
   - **Departments and themes:** `category_ids` (98.08%) points at departments and website themes, not at vocabulary.

6. **Places: one string, no hierarchy, no id.** `place_of_origin` is filled for 96.85% of artworks, with 1,643 distinct values. It mixes levels, such as `United States`, `Chicago` and `Roman Empire`.
   - 649 of those values equal a Met place name at some level, covering 127,418 artworks; 164 of them equal a Met country (118,057 artworks).
   - 994 values (8,537 artworks) match no Met place name.
   - The only coordinates, `latitude`/`longitude` on 430 artworks, all lie within 0.1° of the museum. They record where the work is displayed, not where it was made.

7. **Titles: one title per artwork; translations are in parentheses, not `|`.** No Chicago title contains `|`, while 9,579 Met titles (1.90%) do. Chicago keeps alternative titles in `alt_titles`, filled for 493 artworks (0.35%), with at most 8 values. The original-language and English forms often share one string with parentheses: `La Route de Jouy (The Road to Jouy)`, `Gifts from the Ebb Tide (Shiohi no tsuto 潮干のつと)`. 16.10% of titles contain parenthesised text, though not all of it is a translation (`(Furnishing Fabric)`). CJK characters appear in 298 titles (0.21%).

8. **Fields with no home, by what they describe.** The full list is in `PROFILE-aic.md` §8. Of the artwork fields, 26 have a home in `core` and 74 have none:
   - **Vocabulary with no table:** style, subject, material and technique links; `nomisma_id`; date qualifiers.
   - **Cataloguing text:** `inscriptions` (12.78%), publication and exhibition history, edition, `short_description` (0.70%).
   - **Location in the museum:** gallery, on view, coordinates.
   - **Images and media.**
   - **Website and search fields.**
   - **Record metadata.**

   Of the agent fields, 7 have a home. The 15 without one include `agent_type_title`, `is_artist` and `alt_titles` (42.49% filled, though the most frequent values are gallery and fund names, not alternative names).

## Decisions this needs (for Part B)

| Question | Options | Evidence | What changes if chosen |
|---|---|---|---|
| Load `places`? | (a) no, keep `place_of_origin` text only; (b) load it with attribution under CC BY and ODC-By | finding 1; finding 6 (no artwork field references a place id) | (b) requires attribution wherever places are published, the first non-CC0 data in the lab |
| The identity rule for the merge (Part B, change 4) | (a) name + birth + death; (b) name + birth; (c) name only; (d) no merge | finding 2: 2,699 / 3,551 / 4,846 matched, 3 / 5 / 132 ambiguous | which share of Chicago's artists becomes a shared constituent; how many ambiguous cases need a rule |
| Credit line: extend v0 or parse Chicago separately? | (a) v0 unchanged (84.54%); (b) add Chicago's patterns (Endowment, purchased with funds, Memorial, comma-safe names); (c) one parser per source | finding 4 | v0's version tag in `artwork_acquisition.parser_version`; whether the Met's numbers move |
| Where style, material and technique go | (a) new `term_kind` values; (b) a `jsonb` extension; (c) raw only | finding 5; Part B, change 3 | which store has to evolve its schema, and Q4's shape |
| The title split (migration 004) for Chicago | (a) `title` as is, `alt_titles` as extra rows; (b) also split parenthesised translations | finding 7 | whether 004 is the Met's `|` split alone or a general title table |

## References

- Art Institute of Chicago, public API data dump: <https://github.com/art-institute-of-chicago/api-data>
- Art Institute of Chicago API documentation: <https://api.artic.edu/docs>
- Creative Commons Attribution 4.0: <https://creativecommons.org/licenses/by/4.0/>
- Open Data Commons Attribution License: <https://opendatacommons.org/licenses/by/>
- Getty ULAN: <https://www.getty.edu/research/tools/vocabularies/ulan/>

## Changelog

- **2026-12-26**: Created from the first `make profile-aic`.
