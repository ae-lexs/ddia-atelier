# Brief 03: the document model (MongoDB)

## Context

Session 3 of the chapter 3 lab, in `ddia-atelier/data-models-lab/`. The relational model is loaded, and the five queries ran in Postgres (`queries/*.sql`). This session builds the **same data as documents** and runs the **same questions**, so the two models can be compared on identical facts.

**Source of truth for the load: `core.*` in Postgres, not the raw CSV.** The identity work (constituent identity, anonymous flags, parsed parties, places) has already been done once. Redoing it would change two things at once, so the comparison would no longer isolate the model. Note in the README that the document store is a derived projection of the relational one. That is itself a CQRS-style decision.

## Document design (implement as written; report contradictions, don't redesign)

**Collection `artworks`: one document per artwork.** It embeds everything that Q1 reads:

```json
{
  "_id": "<artwork_id uuid>",
  "source": { "id": "met", "object_id": "45434", "accession_number": "JP1847" },
  "title": { "display": "<full title>", "original": "<before |>", "english": "<after |>" },
  "object_name": "...", "classification": ["Prints"], "department": "...",
  "medium": "...", "dimensions": "...",
  "date": { "display": "ca. 1830–32", "begin": 1820, "end": 1842 },
  "culture": "Japan", "period": "Edo period (1615–1868)",
  "credit_line": "...", "accession_year": 1929, "is_public_domain": true,
  "constituents": [
    { "key": "<constituent_id>", "name": "...", "role": "Artist", "qualifier": null,
      "nationality": "...", "born": 1760, "died": 1849,
      "identity_basis": "ulan", "is_anonymous": false, "order": 1 }
  ],
  "acquisition": [
    { "seq": 1, "party_key": "<party_id>", "party": "...", "party_kind": "collection",
      "mode": "collection", "year": 1929 }
  ],
  "places": [ { "relation": "Made in", "path": ["Tokyo", "Japan"], "keys": ["<place_id>", "..."] } ],
  "terms": [ { "key": "<term_id>", "label": "Waves", "kind": "subject", "aat": "..." } ]
}
```

- `title.original` and `title.english` come from splitting on the first `|`. If there's no pipe, `english` = `display`. **This fixes in the document what Postgres still packs** (the migration 003 item). Report how many titles had a pipe.
- `classification` is an array of the `artwork_term` rows with `term_kind = 'classification'`.
- Names are copied into each document (denormalized). Keys are kept next to them, so references still exist.

**Collections `constituents` and `parties`: one document per entity, with its fields.** They exist only so that the write-amplification test has an entity to rename.

**Indexes** (create them, and list them in the README):
- `artworks`: `{ "source.id": 1, "source.object_id": 1 }` unique, `constituents.key`, `acquisition.party_key`, `period`, `date.begin`.

## Queries → `queries/mongo/`, one file per question

Use the same header format as the SQL files, with the **PREDICTIONS** block left empty for me to fill in. Run with `mongosh --file`, and add `make mongo-query FILE=...`. Each file prints its timing (`explain("executionStats")`, with `executionTimeMillis`, `totalDocsExamined` and `totalKeysExamined`) and runs twice: cold, then warm.

- **m1_one_artwork.js:** fetch the anchor (`met` / `45434`) as one document.
- **m2_same_donor.js:** works sharing a party with the anchor, counted per party. Use the same party kinds as the SQL (`person`, `collection`).
- **m3_two_hops.js:** the same hop-1 and hop-2 counts as `q3_two_hops_local.sql`, with anonymous excluded. Write it **twice**:
  - (a) a single aggregation pipeline (`$lookup` or `$graphLookup`, whichever expresses it; explain the choice in a comment);
  - (b) application-side, in the mongosh script: query hop 1, collect keys, then query hop 2.

  Counts must equal Postgres's (2,689 / 18,739). If they don't, stop and report.
- **m4_per_period.js:** coverage, the top 30 periods, the Edo variants and the by-century count, matching `q4_per_period.sql`.
- **m6_rename_party.js (write amplification):** rename the party "Mrs. H. O. Havemeyer" → "Louisine W. Havemeyer" in the `parties` collection and in every embedded copy in `artworks`. Report documents matched and modified, time, and whether the update is atomic across documents. Then run the equivalent in Postgres (`UPDATE core.party ...`, one row) and report its time. **Revert both afterwards.**

## Report → `DOCUMENTS.md`

- Document count, average and maximum document size (bytes), total collection size versus the Postgres `core` schema size.
- **A results table: one row per question, with Postgres versus Mongo time (cold and warm), rows or documents examined, and lines of query code.**
- The write-amplification result (m6).
- Anything that was easy in Mongo and hard in Postgres, or the reverse, as factual observations.

## Done when
- `make mongo-load` reproduces the collection from `core.*` from a clean state.
- All query files run, and the m3 counts match Postgres.
- Committed to `main` and pushed.

## Out of scope
Neo4j, Chicago data, and changing the Postgres schema.
