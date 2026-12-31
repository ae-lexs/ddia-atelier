# Walk through the lab: one artwork, three models

Follow Hokusai's *Great Wave* through a relational, a document and a graph model. Read it, walk away from it, rename its donor and change its schema, and see who pays each time. About 40 minutes once the data is loaded.

Your own times are not measured results. The numbers in the text are from [`RESULTS-all.md`](../reports/RESULTS-all.md) and [`EVOLUTION-LEDGER.md`](../reports/EVOLUTION-LEDGER.md).

**What it changes, before you start:**

- On a clean clone there is nothing to lose. If the lab is already loaded, run only `make up` in step 0: `make ingest` replaces every row in `core.*`, and `make project` rebuilds MongoDB, Neo4j and `core.artwork_doc`.
- Step 4 writes to Postgres and MongoDB, and undoes it. Don't interrupt it halfway.
- Step 6 rebuilds `core.artwork_doc` and drops the old copy.

```mermaid
flowchart LR
    R["Museum files<br/>the Met, Chicago"] --> C[("Postgres core.*<br/>each fact once<br/>source of truth")]
    C --> D[("artwork_doc<br/>one JSON document<br/>per artwork, in Postgres")]
    C --> M[("MongoDB<br/>the same documents")]
    C --> N[("Neo4j<br/>nodes and relationships")]
```

MongoDB, Neo4j and `artwork_doc` are copies, built from `core.*`.

## 0. Load it

From `data-models-lab/`, 10 to 15 minutes of waiting after the download:

```sh
make up
make fetch-data
make migrate
make ingest
make project
```

The three databases share about 8 GB of memory. Close other heavy containers.

## 1. One page, from tables

```sh
make query FILE=queries/postgres/q1_one_artwork.sql
```

An artwork's page needs its makers, terms, places and donors, each in its own table. The file first joins them all at once, then does it properly.

**Look for** `naive_rows` against the four counts below it. One maker, three terms and two donors come back as six rows: the lists multiply, so the simple join repeats facts. The correct query gathers each list separately and assembles one document.
**Who pays:** every reader, on every page view, for facts stored only once.

## 2. The same page, stored as a document

```sh
make query FILE=queries/postgres/q1_jsonb_read_model.sql
make query FILE=queries/mongo/q1_one_artwork.js | grep RESULT | tail -1
```

The first reads a JSON document stored in Postgres. The second reads the same document from MongoDB, and prints its last run.

**Look for** the short query and the time on the first, and `totalDocsExamined` on the second: one document, no join. The lab measured a median of 1.3 ms for the join, 0.7 ms for the document in Postgres and 0.2 ms in MongoDB.

Most of what looked like a reason for a second database was the shape of the data. Postgres can store that shape too, which is why [ADR-001](../adr/ADR-001-data-model-selection.md) keeps Postgres alone.

## 3. Walk two hops

Which works share an artist or a donor with the *Great Wave*, and which share one with those? Ask it three ways:

```sh
make query FILE=queries/postgres/q3_two_hops.sql
make query FILE=queries/postgres/q3_two_hops_local.sql
make query FILE=queries/neo4j/q3_two_hops.cypher
```

```mermaid
flowchart LR
    A["Great Wave"] --> E1["its artist<br/>and donors"] --> H1["hop 1:<br/>works that share them"] --> E2["their artists<br/>and donors"] --> H2["hop 2:<br/>works that share those"]
```

1. The first SQL builds every link in the collection, then looks for the two hops.
2. The second starts at the artwork and follows only what it reaches.
3. The Cypher says the path, and the graph database follows it.

**Look for** the same hop 1 and hop 2 counts from all three, then the last time each one prints. Run each file twice: the first run also reads from disk. Now compare the two SQL files: same database, same question.
**Who pays:** in SQL, whoever writes the query, who has to plan the walk by hand to make it fast. With a graph, whoever runs and feeds a second database. The lab measured medians of 2,559.5 ms, 28.4 ms and 28.1 ms, so at two hops the query's plan mattered far more than the model.

## 4. Rename a donor

One person's name changes. How many places hold it?

```sh
make query FILE=queries/postgres/q6_rename_party.sql
make query FILE=queries/postgres/q6_rename_with_doc.sql
make mongosh
```

In `mongosh`, rename the donor everywhere, then put the name back:

```js
use museum
donor = db.parties.findOne({ name: "Mrs. H. O. Havemeyer", party_kind: "person" })
rename = to => [
  db.parties.updateOne({ _id: donor._id }, { $set: { name: to } }).modifiedCount,
  db.artworks.updateMany({ "acquisition.party_key": donor._id }, { $set: { "acquisition.$[x].party": to } },
                         { arrayFilters: [{ "x.party_key": donor._id }] }).modifiedCount ]
rename("Louisine Waldron Havemeyer")
rename("Mrs. H. O. Havemeyer")
exit
```

**Look for** how many rows or documents one rename changes:

- In `core.*`, one row. Every page shows the new name, because the name is stored once.
- With the JSON documents kept in step, one row plus the 2,210 documents that copy the name, all in one transaction.
- In MongoDB, one donor and the same 2,210 documents. `updateMany` is atomic for each document, not across them, so a reader can see some works renamed and others not.

**Who pays:** the writer pays for the reader's fast page. That is a good trade when pages are read all day and names change rarely, and a bad one the other way round.

## 5. Change the schema

```sh
make psql
```

A museum wants a note on each donor. Add the column, fill it in the same transaction, look at the lock, then undo everything:

```sql
\timing on
BEGIN;
ALTER TABLE core.party ADD COLUMN note text;
SELECT mode FROM pg_locks WHERE relation = 'core.party'::regclass AND pid = pg_backend_pid();
UPDATE core.party SET note = 'to review';
ROLLBACK;
\q
```

**Look for** `AccessExclusiveLock`, and compare the two times. Adding the column is almost instant; filling it takes the time. The lock lasts until the transaction ends, so every reader of the table waits for the fill as well.
**Who pays:** every reader, unless you add the column first and fill it in a separate step. The lab's own combined change blocked readers for 0.81 s; column changes alone took 6 to 39 ms and blocked nobody.

The lock also has to wait its turn. While a long query is reading the table, even an instant `ALTER` waits for it, and new readers queue behind the `ALTER`. That is why step 6's swap gives up after 2 seconds instead of waiting.

MongoDB would have accepted the new field without any of this, and checked nothing. The schema is still there, in the code that reads it.

## 6. Rebuild a copy without stopping its readers

A copy is wrong as soon as its shape changes, so it is built again. In one terminal:

```sh
make project-artwork_doc
```

Meanwhile, in another, read the page:

```sh
make query FILE=queries/postgres/q1_jsonb_read_model.sql
```

**Look for** the page still answering while hundreds of thousands of documents are rebuilt. The new copy is built beside the old one, checked, and only then takes its name.

```mermaid
flowchart LR
    B["Build the new copy<br/>beside the old one"] --> K["Check it<br/>against core.*"] --> S["Swap the names<br/>in milliseconds"] --> X["Drop<br/>the old copy"]
```

**Who pays:** the disk, for two copies at once (1,341 MB more at the peak). Before this, the lab emptied the table and filled it again, and a reader waited 96.6 s ([ADR-002](../adr/ADR-002-schema-evolution.md)).

## 7. Optional: catch a lost donor before it's stored

A donor's name is read out of a sentence, the credit line, by a parser. Compare two of its versions with the earlier ones, on every stored line. It changes no data and takes a few seconds:

```sh
make check-credit CANDIDATE=v1
make check-credit CANDIDATE=v2
```

**Look for** `FAIL` at the end of the first, which `make` also reports as an error, and `PASS` at the end of the second. Under `LOST`, v1 names the artworks whose donor disappeared. v2 gives four of them back, and lists as `accepted` the four that are still lost, each with its cause.

The number of Met lines with a donor was the same before and after v1, because two artworks lost their only donor and two gained their first. Only the comparison line by line shows it.
**Who pays:** whoever writes the new version, who has to tell the repairs from the losses. Without the check it's the reader, who sees no donor and no error ([ledger](../reports/EVOLUTION-LEDGER.md), change 6).

## 8. Stop

```sh
make down
```

It keeps the loaded data. `make reset` deletes it, and you would have to load it again.

## References

- E. F. Codd. "A Relational Model of Data for Large Shared Data Banks." *Communications of the ACM*, 1970. <https://doi.org/10.1145/362384.362685>
- Martin Fowler. "Schemaless Data Structures." 2013. <https://martinfowler.com/articles/schemaless/>
- PostgreSQL, explicit locking. <https://www.postgresql.org/docs/current/explicit-locking.html>
- MongoDB, atomicity and transactions. <https://www.mongodb.com/docs/manual/core/write-operations-atomicity/>

## Changelog

- **2026-12-31**: Optional step 7, `make check-credit`; Stop is now step 8. Both commands run on the loaded lab, not from a fresh clone.
- **2026-12-29**: Created. Every step run from a fresh clone, with the museum files already downloaded.
