# Brief 05: phase 2, a second source (Art Institute of Chicago) and the cost of schema evolution

## Context

Phase 1 compared three models on one source with a static schema, and ADR-001 recorded the decision. Phase 2 tests the chapter's spine, **schema flexibility**. A second museum arrives in a format we don't control, with fields the Met doesn't have (structured agents, free-text provenance). For each store, we measure **what each change costs, and who pays it**. ADR-002 records the result.

Token: `aic` in file names and data, "Chicago" in prose. License: CC0, **except `description` (CC BY 4.0), which must never be loaded or published.**

The brief has two parts with a **hard stop between them**, the same pattern as session 2 (profile, stop, decide).

## Part A: fix the multi-source blockers, profile Chicago, then STOP

### A1. Fix the two deferred behaviors (separate commit, so phase-1 numbers are untouched)
- **The ingest must be scoped by source.** `met_to_core` currently empties all of `core`. Each `<source>_to_core` must delete and reload only the rows of its own `source_id`, in dependency order, and be rerunnable. Shared entities (constituents, parties, places, terms) are deleted only when no other source references them.
- **Expected counts must be per source.** `results_all.py` must take its expected counts from a per-source manifest (`reports/expected-counts.json`), with totals checked as sums.
- Verify: `make ingest-met` twice in a row gives identical counts, and all 49 checks still pass.

### A2. Land Chicago raw (schema-on-read at the edge)
- Load the bulk dump (already downloaded in session 1) into `raw.aic_artworks`, `raw.aic_agents`, and any other entity files the dump has, **as one `jsonb` document per record**, plus the source file name and a load row number. Exclude `description` at load time.
- Record the record counts per entity, the dump date and its checksum in `data/raw/MANIFEST.json`.

### A3. Profile Chicago against the current schema → `reports/PROFILE-aic.md` and `docs/findings/aic-profile-vs-schema.md`
Report facts, not designs:
- the artwork and agent field lists, with fill rate, type, distinct count and samples;
- **identity:** which agent fields could join to the Met's constituents (ULAN, Wikidata, name plus dates), and how many Chicago agents would merge with an existing Met constituent under each rule;
- **provenance:** the fill rate of the provenance text, 10 samples, and its visible structure (separators, years, "by descent", "sold to"…);
- **the credit line:** its patterns against the Met parser's v0 rules, with the parse rate if v0 were applied unchanged;
- **places, terms, styles, classifications:** how they're represented (ids, titles, arrays) against our tables;
- **titles:** language and packing, compared with the Met's `|` convention (the migration 004 question);
- **every Chicago field with no home in `core`**, grouped by what it describes.

**Then STOP.** Commit A2 and A3, push, and report. Don't write a mapping, migration or projection until I've decided.

## Part B: after my decisions, evolve every store and measure it

Part B is written in detail after Part A. Its fixed frame is:

- **The changes to be applied, each one a measured event:**
  1. migration 004, the title split;
  2. provenance as a new entity (Q5 comes alive);
  3. Chicago-only fields, using whatever placement I decide (new columns, a `jsonb` extension, or raw only);
  4. the identity merge of Chicago agents into existing constituents.
- **An evolution ledger, recorded for every change in every store** (Postgres core plus `artwork_doc`, Mongo, Neo4j):
  - what changed: the DDL or migration, the loader or projection mapping, any query file;
  - lines changed by kind;
  - apply time (migration runtime, backfill, rebuild);
  - **availability while applying:** a reader loop running Q1 during the change, reporting the longest blocked or slowest read (the gh-ost lesson, measured);
  - what the store enforced versus what was left to code;
  - which existing queries broke, and why.
- **The same questions, Q1–Q6, rerun** over both sources, under the uniform protocol, with medians only. No tail claims unless they're run with 100 or more warm runs.
- **Then ADR-002: schema evolution.** It appends to ADR-001 and doesn't rewrite it.
