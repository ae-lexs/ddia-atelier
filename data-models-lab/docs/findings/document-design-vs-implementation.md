# Document design vs implementation

This compares [`docs/DOCUMENT-DESIGN.md`](../DOCUMENT-DESIGN.md) with [`DOCUMENTS.md`](../../DOCUMENTS.md), `ingest/core_to_mongo.py`, and the MongoDB collections as they are loaded now. The live collections were inspected with read-only aggregations: the field names, null counts and types across every document and embedded element; collection options; and the indexes. Nothing was rerun or reloaded, and the model is unchanged.

Where the two agree, it isn't listed. They agree on:
- every `_id` and `key` is a string;
- the five `artworks` indexes, with the compound one unique;
- `constituents` and `parties` have only `_id`, and no validator;
- parties hold no array of artworks;
- the title is split on the first `|`, which gives 9,579 `title.original` values;
- no counts or hop sets are stored;
- the measured numbers the design quotes (Q1–Q4, m6 rename, sizes) match `DOCUMENTS.md`.

## Differences

### 1. Fields copied next to a reference (move 4)

- **Constituent references.** The decisions table says "copied name and role". Of the embedded fields, `role`, `qualifier` and `order` describe the link and are not copies. The copied fields are `name`, `nationality`, `born`, `died`, `identity_basis` and `is_anonymous`. The design's diagram lists all of these; its table and move 4 name only the name.
- **Acquisition references.** The table says "copied name". The copies are `party` (the name) and `party_kind`; `seq`, `mode` and `year` describe the link. Again, the diagram matches the implementation and the table doesn't.
- **What m6 shows.** Renaming a party rewrites only `party`. A change to a constituent's nationality or dates, an anonymous flag, or a party's kind would also rewrite every copy. None of those was measured.

**Resolution:** corrected in the doc.

### 2. The `constituents` collection has more fields than the diagram

- **Diagram:** `_id, display_name, nationality, birth_year, death_year, ulan_uri, wikidata_uri`.
- **Collection:** the same, plus `alpha_sort`, `bio_display`, `gender`, `identity_basis` and `is_anonymous`. That is every column of `core.constituent`.

**Resolution:** corrected in the doc.

### 3. The `parties` collection has one more field than the diagram

- **Diagram:** `_id, name, party_kind`.
- **Collection:** also `constituent_key`, which is null in all 17,932 documents, as `core.party.constituent_id` is.

**Resolution:** corrected in the doc.

### 4. Term and place keys point to collections that don't exist

`terms[].key` (term_id) and `places[].keys` (place_id) hold Postgres ids, but Mongo has no `terms` or `places` collection. Only three collections exist: `artworks`, `constituents` and `parties`. The diagram draws no arrow for these keys, but it calls the embedded term a `term_ref`. In this store they are references with nothing on the other end.

**Resolution:** kept by decision; see `docs/DOCUMENT-DESIGN.md`, "Decisions recorded after the design-vs-implementation audit".

### 5. The place hierarchy is not entirely invisible

- **Design:** "Embedding the path turns the tree into strings, so 'every work made anywhere within Japan' works only if the path happens to contain 'Japan'."
- **Implementation:**
  - `places[].path` is an array with one element per level, leaf to root, and `places[].keys` holds the place key of every level beside it. For example: `{"relation": "Made in", "path": ["United States"], "keys": ["cb63adc7-…"]}`.
  - "Within Japan" can therefore be asked as an exact match on an element: `places.path: "Japan"` matched 253 documents. It can also be asked by Japan's key in `places.keys`.
  - Neither field is indexed.
  - What the documents lose is the tree's other directions: a place's children, and places that no artwork links to.
  - This was not compared with Postgres.

**Resolution:** corrected in the doc.

### 6. Classification is stored twice in each document

- **Design:** the diagram has both `classification : string[]` and `term_ref.kind`, and the decisions table says nothing about the overlap.
- **Implementation:** every classification row appears both as a label in `classification` and as an element of `terms` with `kind: "classification"`. That is 500,481 elements of `terms`; the other 411,481 are subjects. The two never disagree: the count of documents where the sizes differ is 0. The design's fairness rule covers computed fields, not repeats within one document.

**Resolution:** kept by decision; see `docs/DOCUMENT-DESIGN.md`, "Decisions recorded after the design-vs-implementation audit".

### 7. Absent values are stored as null

The design doesn't say whether a missing value is omitted or stored. The loader writes every field in every document, null when there is no value. For example, `period` is null in 412,424 of 504,013 documents, `culture` in 293,919 and `dynasty` in 480,669.

**Resolution:** kept by decision; see `docs/DOCUMENT-DESIGN.md`, "Decisions recorded after the design-vs-implementation audit".

### 8. `title.english` when there is no pipe

- **Design:** `title : {display, original, english}`, as a 1:2 (original, English) split.
- **Implementation:** for the 466,652 titles that have no `|`, `original` is null and `english` is a copy of `display`, whatever language the title is in.
- **Nulls:** 27,782 artworks have no title, so all three fields are null.

**Resolution:** fixed in the loader. `title.english` is now the part after the first `|`, and null when there is none; `display` is the full source title, and `original` is unchanged. After the reload, 9,579 documents have `english` not null and 9,579 have `original` not null. The decision is recorded in the design; see `docs/DOCUMENT-DESIGN.md`, "Decisions recorded after the design-vs-implementation audit".

### 9. Document size in the Q4 note

- **Design:** "Q4: scanning one attribute reads about 2 KB documents."
- **Measured:** `DOCUMENTS.md` gives an average of 1,356 B of BSON, and m4a and m4d examined 504,013 documents each.

**Resolution:** corrected in the doc.

### 10. The identity merge in Mongo, "either way"

- **Design:** in the comparison table, "2,211 documents, about 18.5 ms, either way."
- **Measured:** only the merge that keeps the larger party's id: 2,211 documents, 18.5 ms warm.
  - Keeping the smaller id was not run in Mongo. `DOCUMENTS.md` gives its size by reasoning, not measurement: 2,210 documents, since the one artwork of the smaller party would already carry the surviving key and name. It has no time.
  - The 0.8 ms and 16.5 ms in the relational column were both measured.

**Resolution:** corrected in the doc.

### 11. "Migration 003"

The design says the title split fixes "the problem Postgres still has (migration 003)". There is no migration 003: `postgres/migrations/` holds only `001` and `002`. The fix is item 1 in `docs/findings/backlog.md`, "Migration 003: `artwork.title` is multi-valued".

**Resolution:** corrected in the doc.

### 12. Five questions, but four in Mongo

- **Design:** move 0 lists "the five questions, plus one write", and the design is "for the same five questions".
- **Implementation:** `queries/mongo/` has m1–m4 and m6; there is no m5 (provenance). BRIEF-03 lists no m5.
- **Data:** in Postgres, Q5 returns 0 rows, because `core.provenance_event` is empty.

**Resolution:** added: `queries/mongo/m5_provenance.js`, run by `make results-mongo`, reports 0 Met works with provenance. The projection still has no `provenance` field, because `core.provenance_event` is empty; see `docs/DOCUMENT-DESIGN.md`, "Decisions recorded after the design-vs-implementation audit".

### 13. The outlier is not handled

- **Design:** the largest document (object 385517, 149 constituents) is "where the Outlier pattern applies".
- **Implementation:** the Outlier pattern is not implemented. That document embeds all 149 constituents, like any other.
- **Other arrays:** the largest arrays elsewhere are 8 acquisitions, 5 places and 19 terms.

**Resolution:** corrected in the doc.

### 14. Q2 and the multikey index

The design says Q2 "goes through a multikey index". It was not explained again for this comparison. The evidence is in `RESULTS-mongo.md`: m2 examined 4,498 keys and 2,304 documents, and `acquisition.party_key_1` is the only index on that field.

**Resolution:** not changed in the doc. The decisions table still says "Q2 goes through a multikey index", with no evidence added. The evidence is still m2's 4,498 keys examined, from `RESULTS-mongo.md`.

## References

- [`docs/DOCUMENT-DESIGN.md`](../DOCUMENT-DESIGN.md), [`DOCUMENTS.md`](../../DOCUMENTS.md), [`queries/RESULTS-mongo.md`](../../queries/RESULTS-mongo.md), `ingest/core_to_mongo.py`.
- MongoDB, `$objectToArray`: <https://www.mongodb.com/docs/manual/reference/operator/aggregation/objectToArray/>
- MongoDB, `db.getCollectionInfos()`: <https://www.mongodb.com/docs/manual/reference/method/db.getCollectionInfos/>
- MongoDB, "Building with Patterns: The Outlier Pattern": <https://www.mongodb.com/blog/post/building-with-patterns-the-outlier-pattern>

## Changelog

- **2026-12-25**: A resolution line for each of the 14 items: corrected in the doc (#1, #2, #3, #5, #9, #10, #11, #13), fixed in the loader (#8), kept by decision (#4, #6, #7), added (#12), or not changed in the doc (#14).
- **2026-12-25**: First version, comparing `DOCUMENT-DESIGN.md` with the implementation loaded at a41cbd0.
