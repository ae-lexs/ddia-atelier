# Prompt: phase 2, Part B (my decisions on the five questions, then evolve and measure)

Working in `ddia-atelier/data-models-lab/`. Commit to `main`. Save this prompt as `docs/briefs/BRIEF-05b-aic-decisions.md` first, verbatim.

Your licence call on the places endpoint was right: CC BY 4.0 with Getty data under ODC-By is not CC0, so it stays out.

## The five decisions

**D1. Places: the places endpoint is not loaded (licence).** Map each Chicago artwork's own `place_of_origin` text to `core.place`:
- `place_type = 'origin_text'`, no parent, unique by name within that type;
- `artwork_place.relation = 'Made in'`.

**Don't merge these into the Met's hierarchy.** Cross-source place identity stays unresolved. Report how many Chicago origin names equal a Met place name, and record that number as a finding.

**D2. Identity: merge by name plus birth year plus death year only.**
- That gives 2,699 merges. **The 3 ambiguous cases are not merged.**
- **Rule: a false merge is worse than a missed merge.** A false merge silently corrupts traversals, while a miss only fragments them.
- Record the name-plus-birth-year (3,551) and name-only (4,846) counts as the upper bracket in the finding.

**Implementation:**
- Finally use `core.constituent_source_id`: every Chicago agent gets a row there, whether merged or not.
- Chicago agents that aren't merged become constituents with a new `identity_basis = 'source_key'`: Chicago's own agent ID is a stable key, stronger than `name_bio`.
- Merged ones keep their Met constituent and its basis, and gain the crosswalk row.
- Migration: extend the `identity_basis` CHECK constraint with `'name_dates'` (used when a Chicago agent creates no new constituent but matched by name plus dates) and `'source_key'`. That's a measured event.

**D3. Credit lines: a parser v1, with the Met reparsed by the same v1.**
- Add Chicago's patterns: "Endowment", "purchased with funds provided by", and protection for ", Inc." and ", Jr." suffixes. Set `parser_version = 'v1'`.
- **Reparse the Met with v1 too**, and report the Met's parse rate under v0 and under v1, plus every Met artwork whose parties changed.
- This is the reader-side schema changing, and the old data has to follow it. That cost is exactly what the ledger is for.

**D4. Style, material, technique: no schema change.** `artwork_term.term_kind` is free text, so add the kinds `style`, `material` and `technique` (plus Chicago's `classification` and `subject`). Keep term identity by normalized label. **Report cross-kind and cross-source label collisions:** labels shared by two kinds (for example a material and a subject), and labels shared between the Met and Chicago. That's the price of the generic design, surfaced instead of hidden.

**D5. Title: migration 004 is general.**
- Add `artwork.title_original` (nullable) to the schema for every source.
- The reader rules are per source. The Met splits on `|`. Chicago keeps its `title` as `title_display`, and leaves `title_original` null.
- **Don't parse parentheses.** They also carry dates, dimensions and alternate names, so they're too ambiguous.

**D6 (the third ledger change). Chicago-only fields go in a schema-on-read extension.**
- Add `artwork.extra jsonb` (nullable), holding the Chicago fields that no question reads.
- Don't promote any of the 74 homeless fields to columns.
- This is the relational–document hybrid, measured.
- In Mongo they're plain fields. In Neo4j they're properties. Record that neither store had to change anything to accept them, and what that leaves unchecked.

**D7. Provenance (the second ledger change).** Split the text on `;`. Each segment becomes one `provenance_event`:
- `seq`;
- `owner_text`, always kept;
- `start_year` and `end_year`, when a year is present;
- `party_id`, only on an exact match with an existing party, otherwise null.

Report the fill rate, the number of segments, the share resolved to a party, and 10 parses next to their source text.

- **Mongo and `artwork_doc`:** an embedded ordered array `provenance[]`. One-to-few and ordered is the document model's strength (DDIA's reorderable-list point).
- **Neo4j, following its own method:** Q5 walks the chain, so ownership events are nodes. `(:OwnershipEvent {seq, owner_text, start_year, end_year})-[:OF]->(:Artwork)`, `-[:BY]->(:Party)` when resolved, and `-[:NEXT]->` between consecutive events. Update `GRAPH-DESIGN.md` §2, §3 and §6, and remove the `OWNED_BY` placeholder.

## Order and the evolution ledger

Apply the changes **one at a time, as separate commits**, each with a ledger entry, in this order: D5 (migration 004), D2 (identity CHECK migration plus crosswalk), D6 (`extra jsonb`), D7 (provenance), then the Chicago ingest (`aic_to_core`), D3 (parser v1 plus the Met reparse), and the re-projection of `artwork_doc`, Mongo and Neo4j.

**Ledger → `reports/EVOLUTION-LEDGER.md`.** One row per change per store (Postgres core, `artwork_doc`, Mongo, Neo4j), with these columns:
- what changed: DDL or migration, ingest or projection code, query files;
- lines changed, by kind;
- apply time: migration, backfill, rebuild;
- **availability:** while each Postgres migration and each rebuild runs, a reader loop runs Q1 (the JSONB read for Postgres; m1 and c1 elsewhere) at a fixed rate. Report its slowest read and any read that blocked or failed;
- what the store enforced, and what was left to code;
- which existing query files broke, and the fix.

## After all changes

- Record per-source expected counts in `reports/expected-counts.json`. The checks must pass for both sources and for the totals.
- **Rerun Q1–Q6 under the uniform protocol, with medians only** (no tail claims). Use the same Met anchor, and add one Chicago anchor that has provenance and a merged constituent. Report it, and Q5 becomes live.
- Add a column to the results showing each question's median **before and after** Chicago, so the effect of doubling the sources is visible.

Then **stop** and report the ledger summary. ADR-002 is written in the next prompt.
