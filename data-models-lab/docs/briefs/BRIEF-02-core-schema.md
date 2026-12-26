# Brief 02: apply the relational model and load the Met into it

## Context

Session 2 of the chapter 3 lab, in `ddia-atelier/data-models-lab/`. Session 1 (BRIEF.md) built the Docker environment, landed `MetObjects.csv` as `raw.met_objects` (all text), and wrote `PROFILE.md`. If session 1 isn't done, finish it first.

I have designed the relational model myself. It's in two files that I'll paste into the repo: `schema.sql` and `RELATIONAL-DESIGN.md`. **Do not redesign the model.** If the data contradicts the schema (a constraint fails, a field is shaped differently than assumed), stop, report it with numbers and samples, and propose the smallest change. Don't silently adapt.

## Where things go

- `data-models-lab/postgres/migrations/001_core_schema.sql`: `schema.sql`, unchanged.
- `data-models-lab/docs/RELATIONAL-DESIGN.md`: unchanged. It contains a Mermaid ER diagram that GitHub renders.
- `data-models-lab/ingest/met_to_core.py`: the ingest step.
- `data-models-lab/queries/`: create it empty with a README. **I write the queries myself.**

## Scope

### 1. Migrations
- `make migrate` applies `postgres/migrations/*.sql` in order, idempotently (a simple `schema_migrations` table is enough).
- `make reset` followed by `make up` and `make migrate` must work from a clean clone.

### 2. Ingest: `raw.met_objects` → `core.*` (Met only)
Read from `raw.met_objects` and write into `core.*` in one transaction per batch. The ingest must be rerunnable: truncate the `core` tables for `source_id = 'met'` and reload.

- **source:** insert `('met', 'The Metropolitan Museum of Art', 'CC0')`.
- **artwork:** one row per CSV row.
  - `source_object_id` = Object ID.
  - `date_display` = Object Date. `begin_year` and `end_year` come from Object Begin Date and Object End Date.
  - Use empty-string → NULL consistently.
- **constituent + constituent_source_id + artwork_constituent:**
  - Split the artist columns on `|` as parallel lists (PROFILE.md says whether they are truly parallel; skip and count the rows where they aren't).
  - Constituent identity comes from the Met Constituent ID, via `constituent_source_id`.
  - `role` = Artist Role, `attribution_qualifier` = Artist Prefix, `role_suffix` = Artist Suffix, and `display_order` = position in the list.
  - Parse `birth_year` and `death_year` from Artist Begin Date and Artist End Date.
- **place + artwork_place:**
  - Build the hierarchy from the geography columns in the order country → region → subregion → state → county → city → locale.
  - Each level's parent is the nearest non-empty level above it. Deduplicate on `(parent_place_id, name, place_type)`.
  - `relation` = Geography Type.
- **term + artwork_term:**
  - Split Tags, Tags AAT URL and Tags Wikidata URL as parallel lists.
  - Term identity is the AAT URI when present, otherwise the label. `term_kind = 'subject'`.
- **party + artwork_acquisition:** parse Credit Line with a deliberately simple parser, `parser_version = 'v0-regex'`.
  - Split on commas and semicolons.
  - Detect the mode from the prefixes `Gift of`, `Bequest of`, `Purchase`, `... Fund`, `... Collection`, and the trailing 4-digit year.
  - Anything unmatched is not loaded. It's counted and sampled.
  - `artwork.credit_line` always keeps the original text.
- **provenance_event:** leave empty. The Met has no provenance.

### 3. Ingest report → `data-models-lab/INGEST.md`
- Row counts for every `core` table, plus `raw.met_objects` for comparison.
- Rows skipped, and why, for each step, with 5 samples each.
- **Credit-line parser coverage:** the percentage of artworks with at least one parsed party, the top 20 parties by number of artworks, and 20 unparsed credit lines.
- **Constituent identity check:** how many Met constituent IDs map to more than one distinct display name. This is the Van Gogh case, so report the top 10.
- The ten deepest place chains.
- Ingest wall time.

## Done when
- From a clean clone, `make up && make migrate && make ingest` reproduces `INGEST.md`.
- All constraints in `001_core_schema.sql` hold. No constraint is dropped to make the load pass.
- Committed directly to `main` and pushed (the ddia-atelier rule is no branches), with `docs/RELATIONAL-DESIGN.md` rendering its Mermaid diagram on GitHub.

## Out of scope
- Writing any of the five experiment queries.
- MongoDB, Neo4j, and Chicago data.
- Improving the credit-line parser beyond v0. Its failure rate is a result, not a bug.
