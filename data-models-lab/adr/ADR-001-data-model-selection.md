# ADR-001: Postgres as the system of record and the page's read model, with a graph projection for deep traversals

- **Status:** Accepted, after the absorption test (lab decision, data-models-lab, DDIA Chapter 3). Revised from the first draft, which kept MongoDB as the page's read model: see §1, "What changed".
- **Date:** 2026-12-25
- **Evidence:** [`queries/RESULTS-all.md`](../queries/RESULTS-all.md), produced by `make results-all` at commit 79d8e82, plus the absorption runs (`q1c`, `q6c`, migration 005) in the same harness under the same budget: 49 of 49 count checks match across the three stores. The query files are linked in the Evidence table below.
- **Designs:** [`docs/RELATIONAL-DESIGN.md`](../docs/RELATIONAL-DESIGN.md), [`docs/DOCUMENT-DESIGN.md`](../docs/DOCUMENT-DESIGN.md), [`docs/GRAPH-DESIGN.md`](../docs/GRAPH-DESIGN.md); each store's load report: [`INGEST.md`](../INGEST.md), [`DOCUMENTS.md`](../DOCUMENTS.md), [`GRAPH.md`](../GRAPH.md).
- **Environment:** one laptop, Docker Compose. Every store runs in a 3 GiB container with a 1 GiB database cache. The data is the Met's 504,013 works, all of it warm in memory. Absolute numbers belong to this machine; the claims are about rankings, ratios and the crossover.

## 1. Decision

For one museum collection, use **two stores, with one of them owning the truth** (a CQRS-style split):

- **Postgres (relational) is the system of record.** Every write goes there: renames, identity merges, new works. Postgres also answers the many-to-many lookup (Q2), the aggregates (Q4) and traversals up to **two hops**, the last with the hand-planned frontier query.
- **The catalogue page (Q1) is read from a JSONB read model inside Postgres**, `core.artwork_doc`: one document per artwork, the same shape as the Mongo document, derived from `core.*` and kept in step **in the writer's transaction**. A rename updates the fact and every copy of it atomically.
- **Neo4j (graph) is a derived projection for traversals of depth 3 or more.** It is rebuilt from `core.*`, and nothing else writes to it.

**What changed (revised after the absorption test).** The first draft put the page in MongoDB, on a 2.7 ms gap (0.4 ms against the normalized join's 3.1). The same document stored in Postgres reads in **0.6 ms** (p95 1.7), 0.2 ms behind Mongo at the median. A 0.2 ms gap doesn't pay for a second database, a second pipeline consumer and a non-atomic multi-document update. The document boundary survives; the document *database* doesn't. The cost moves to the writers: a rename that keeps every copy in step costs **38.0 ms and 2,211 rows** against 0.7 ms and 1 row, and it is atomic, where Mongo's 17.2 ms is not. The depth boundary is unchanged, because no in-Postgres alternative could be measured at depth 3: SQL/PGQ is not in Postgres 19.0 ([finding](../docs/findings/sql-pgq-postgres19.md)).

Each boundary has a condition:

- **The write boundary.** Postgres is the fastest writer and the only one that changes one fact in one place, atomically: a rename takes 0.7 ms against 7.1 ms in Neo4j and 17.2 ms in Mongo, and a merge 1.1 ms against 10.2 and 19.2. Keeping the page's copies in the same transaction raises the rename to 38.0 ms. That is acceptable because renames and merges are rare corrections, while page reads are the traffic. If a party's copies grow by orders of magnitude, or renames become frequent, the copy moves out of the transaction into an asynchronous projection, and readers pay with lag instead.
- **The page boundary is now a table, not a store.** The document read model is 5.2 times faster than the normalized join (0.6 against 3.1 ms; 4 lines against 55). MongoDB remains 1.5 times faster at the median and 3.4 times at p95 (0.5 against 1.7 ms). Only a page budget below about 2 ms at p95 would bring Mongo back.
- **The depth boundary is the measured crossover, not a round number.** At two hops the hand-planned SQL (19.4 ms) and the Cypher pattern (20.3 ms) are level. At three hops the pattern is 2.7 times faster (89.5 against 239.0 ms). Below three hops the graph store buys a shorter query, not speed. The boundary should be measured again when Postgres ships SQL/PGQ, or against a recursive CTE.

## 2. Problem

One domain, the Met's collection loaded into `core.*`. The experiment asks six questions of very different shapes:

| # | Shape | Question |
|---|---|---|
| Q1 | point read of an aggregate | one artwork with its makers, terms, donors and place paths |
| Q2 | many-to-many lookup | works that share a donor with the anchor |
| Q3 | multi-hop traversal | works within k hops through shared artists or donors (k = 1, 2, 3) |
| Q4 | whole-collection aggregate | works per period and per century |
| Q5 | ordered chain | an artwork's owners in order (provenance; phase 2, empty for the Met) |
| Q6 | writes | rename a party; merge two parties that are the same person |

No single model is cheapest for all of them:

- **Q1** goes to the document *model*: Mongo's document is 7.8 times faster than the normalized join, and the same document as a JSONB row in Postgres 5.2 times faster.
- **Q2, Q4 and the writes** go to Postgres. Q4 is 1.6 times faster than in Neo4j and 5.0 times faster than in Mongo.
- **Q3 at three hops** goes to the graph, 2.7 times faster than Postgres.

A single model chosen for its best question pays its worst cost on the others (§6).

## 3. Theoretical grounding

**The relational model (Codd 1970; Codd 1971; Kent 1983).** Relations, keys and functional dependencies. Normalization to third normal form or BCNF stores each fact once, so a change to a fact touches one tuple. The model guarantees *update consistency by construction*: there is no second copy to go stale. The lab measures this directly. A rename is 1 row (Q6a), and a merge repoints 1 row, deletes 1 and renames 1, inside one transaction. The price is that every read of a composite object is a join: 13 rows across five tables for one artwork page (Q1).

**Aggregates as consistency boundaries (Evans 2003; Sadalage and Fowler 2012).** An aggregate is the unit of retrieval and of atomic change. The document model makes the aggregate the storage unit, so Q1 is one document, 1 key and 1 document examined. Its guarantee is narrower: **atomicity is per document**. Any fact shared across aggregates is copied, by the extended-reference pattern, and changing it becomes a multi-document write. On a standalone server that write has no transaction: 2,210 documents are rewritten by an `updateMany` that is atomic for each document and not across them (`DOCUMENTS.md`, M6). The aggregate is a modelling choice, not a storage engine: stored as a JSONB row next to the normalized tables, the same aggregate keeps the one-read retrieval (Q1c, 2 rows examined) and gains the transaction, so the copies change atomically with the fact (Q6c).

**The property graph (Francis et al. 2018).** Nodes and relationships with properties. A relationship is stored once and can be read from either end. Cypher's pattern matching declares a path, and the engine expands it from the bound node by following adjacency. The guarantee that matters here is that a relationship is a first-class record. A two-hop query is one pattern, 15 lines, with no join plan to choose.

**The traversal cost model: cost ∝ the sum of degrees at the frontier.** A traversal from an anchor visits every relationship of every node on its current frontier, so the cost of hop k is the sum of degrees across hop k − 1's frontier, not the size of the collection. The lab's numbers fit:

- **The frontiers:** 2,689 new works at k = 1, 18,739 at k = 2, 154,197 at k = 3.
- **Neo4j's work for the third hop** grows 9.2 times (109,220 to 1,000,945 db hits), and Postgres's 9.3 times (47,103 to 435,851 rows read).
- **The work is the same in both stores; what differs is the cost per unit.** Neo4j's time grows 4.4 times and Postgres's 12.3 times. A hash join over a growing frontier, plus the `NOT IN` set difference, costs more per row as the frontier grows. Following adjacency doesn't.
- **The declarative SQL query pays the whole edge set instead of the frontier:** 1,615,978 rows read for two hops. It is the cost model ignored, not refuted.

**Atomicity scope: the document versus the transaction.** Postgres and Neo4j put any set of rows, or of nodes and relationships, in one ACID transaction, and the c6 merge is one Cypher statement. Mongo's guarantee is the document, unless there is a replica set and a multi-document transaction. Under this decision the difference no longer touches the page: its copies live in Postgres and change in the fact's transaction. Neo4j never accepts writes from users, so its atomicity scope bounds only how stale the projection can look mid-update.

## 4. Genealogy

**Codd against Bachman.** Bachman's Turing lecture, *The Programmer as Navigator* (1973), describes the CODASYL programmer walking record by record along owner–member sets. Codd's relational model was the argument that the programmer should declare the result and let the system find the path. The **hand-planned SQL frontier** in `q3_two_hops_local.sql` is navigation coming back, inside SQL. Its 45 lines spell out the access path, hop by hop, because the declarative edge view (36 lines, 1,913 ms) leaves the planner a join over the whole edge set. The graph pattern is the same navigation, declared again: 15 lines, with the expansion strategy back in the engine.

**Absorption (Stonebraker and Pavlo 2024).** Their survey of twenty years of non-relational systems concludes that the relational model and SQL absorb each new model's useful ideas (JSON documents, graph queries through SQL/PGQ) and outlast the specialised systems. The lab measured two of its claims. **JSON absorption holds:** a JSONB table gives the page Mongo's shape and a read 0.2 ms behind Mongo's, inside the system of record, and this ADR removed MongoDB on that result. **Graph absorption hasn't arrived:** SQL/PGQ was reverted from Postgres 19 before release ([finding](../docs/findings/sql-pgq-postgres19.md)), so the only graph query Postgres can run is the hand-planned frontier, and at three hops the specialised engine is 2.7 times faster on the same data. The ADR is a bet against absorption at depth only, and only for now. The recursive-CTE form is not measured (§7).

**TAO (Bronson et al. 2013).** Facebook served its social graph from MySQL behind a cache, through a deliberately narrow API (objects and associations, association lists by type and time), because a few dense nodes make general graph queries unpredictable. The lab's dense nodes are "Unknown" (4,787 works, excluded as anonymous) and the H. O. Havemeyer collection (2,285 works). They are why Q3 filters entity types, and why 306 entities at hop 1 already reach 18,739 works at hop 2. The graph projection inherits TAO's lesson: expose traversals of bounded depth from an anchor, not arbitrary pattern queries.

**CQRS and event sourcing (Young 2010; Kleppmann and Riccomini, DDIA ch. 3).** Separate the model that accepts commands from the models that answer queries, and derive the second from the first. The lab built the document store and the graph this way from the start: both loaders read `core.*`, not the CSV, so identity resolution happens once. This ADR makes that a production rule: one write model and two read models. The page's read model is kept by the writer's transaction; the graph is kept by a pipeline (§5).

## 5. Trade-offs: who pays

| Choice | Readers | Writers | Operators | The next schema change |
|---|---|---|---|---|
| **Postgres as system of record** | Q2, Q4 and two-hop reads are the fastest of any store (3.5, 273.5 and 19.4 ms), but the two-hop query costs **45 lines** against Cypher's **15**, and the declarative version is unusable (1,913 ms) | Pay least: **1 row** per rename (0.7 ms), 3 rows per merge (1.1 ms), atomic | One store to back up and restore as the truth | Pays in DDL and migrations, checked by the database: the work is upfront and the safety is enforced |
| **The page's read model as JSONB in Postgres** (`core.artwork_doc`) | Q1 in **0.6 ms** (p95 1.7) and 4 lines, against the join's 3.1 ms and 55 lines; 0.2 ms behind Mongo at the median, 1.2 ms at p95 | **Pay for every copy, in their own transaction:** a rename rewrites the party and **2,210 documents**, 38.0 ms (p95 51.3) against 0.7 ms, 54 times slower but atomic. Each copy is a new row version (MVCC), so a rename also leaves 2,210 dead tuples for vacuum | No second database. Pay **753 MB** more on disk and in the same 1 GiB cache as `core.*`, a 46 s rebuild (`make doc-load`), and a GIN index (30 MB) to find a party's copies | Pays twice in one database: the migration and the document's SQL mapping (`postgres/derived/artwork_doc.sql`). JSONB doesn't check the copied fields; the check is the build's comparison with `core.*` |
| **Neo4j as the deep-traversal projection** | Three hops in **89.5 ms** against 239.0, one 24-line pattern against 62 lines | Pay nothing directly; the projection replays each change as node and relationship updates (a merge recreates a relationship, because a relationship's end can't be changed) | Pay the **cold start**: 0.3–2.4 s for the first run of any query after a restart, and 2,032 ms for the cold three-hop sweep against Postgres's 1,794 ms. The advantage exists only while the store is warm, so the operator keeps it warm (warm-up queries after every deploy) | Pays in the loader and in Cypher: no schema to migrate, but no store-side check that a property exists |
| **Keeping the graph in step** | Deep-traversal readers see data that lags the truth by the pipeline's delay; page readers don't, because their copy is transactional | Write once to Postgres; the graph's correctness rests on the pipeline delivering every change | **The bill for the polyglot decision, now for one consumer.** An outbox table or change data capture from Postgres's WAL (DDIA ch. 12), with ordering, retries, idempotent apply, replay from scratch (`make neo4j-load`, about 30 s) and lag monitoring. None of this is built in the lab | Every change lands three times: the Postgres migration, the document mapping, the graph mapping |

The revised decision moves part of the bill from the operator to the writers. Writers still have one atomic path, but a rename now pays 38 ms for the page's copies. Readers get the page in 0.6 ms and deep traversals from the fastest engine. The operator runs two databases and one pipeline instead of three and two, and every schema change is still made three times. The graph half of the trade only pays where traversals of three hops or more are a hot path.

## 6. Alternatives considered

Measured on the same data, under the same protocol. Warm median ms; the loss is against the best store for that question.

| Alternative | Q1 point read | Q2 lookup | Q3 two hops | Q3 three hops | Q4 aggregate | Writes |
|---|---|---|---|---|---|---|
| **Postgres only, normalized** | loses: 3.1 against 0.4 (7.8×), 55 lines against 2 | best (3.5) | level, hand-planned only (19.4 against 20.3); declarative 1,913 (94×) | loses: 239.0 against 89.5 (2.7×) | best (273.5) | best (0.7 / 1.1) |
| **Postgres only (absorption):** JSONB read model, SQL/PGQ where available | close: 0.6 against 0.4 (1.5×; p95 1.7 against 0.5), 4 lines against 2 | best (3.5) | as normalized: level, hand-planned only | loses: 239.0 against 89.5 (2.7×). SQL/PGQ isn't in Postgres 19.0 (rejected as a syntax error); recursive CTE not measured | best (273.5) | rename with every copy: 38.0 against 0.7 without copies (54×) and Mongo's 17.2 (2.2×), 2,211 rows, **atomic** |
| **Mongo only** | best (0.4) | loses: 5.6 against 3.5 (1.6×) | loses: 37.8 app-side, end to end, against 19.4 (1.9×); 115.3 in one pipeline | not written; `$graphLookup` untested | loses: 1,356.8 against 273.5 (5.0×) | loses: rename 17.2 against 0.7 (25×), 2,210 documents against 1 row, not atomic |
| **Neo4j only** | loses: 3.4 against 0.4 (8.5×) | loses: 8.3 against 3.5 (2.4×) | level (20.3 against 19.4), in 15 lines | best (89.5) | loses: 439.4 against 273.5 (1.6×) | loses: rename 7.1 against 0.7 (10×), merge 10.2 against 1.1 (9.3×) |

- **Postgres only, normalized.** It loses the page by 2.7 ms and three hops by 150 ms. Both losses are latency, not correctness.
- **Postgres only (absorption).** Measured: `core.artwork_doc` (migration 005) holds the Mongo document for all 504,013 works, built in 46 s, 753 MB, and identical to Mongo's in a 5,065-document sample. The page read closes 2.5 of the 2.7 ms. The rename with every copy is the price: 38.0 ms, 2,210 documents, atomic. The graph half of absorption couldn't be tested, because SQL/PGQ was reverted from Postgres 19. This is the strongest alternative, and the revised decision is this alternative plus one graph projection: everything except traversals of depth 3 or more stays in Postgres. If deep traversals are not a hot path, it is the whole answer.
- **Mongo only.** Mongo, as the page's read model, was this ADR's first draft; the absorption row removed it. As the only store it loses four of the six: Q2, Q3, Q4 and the writes. Its rename rewrites 2,210 documents without a transaction, and it has no store-side unique constraint, so it would have accepted the duplicate party that Postgres refused (`DOCUMENTS.md`, M6). Rejected: the cheapest read is paid for with the most expensive and least safe write.
- **Neo4j only.** It wins three hops and ties two. It loses the page, the lookup, the aggregate and both writes, and it pays 0.3–2.4 s cold on every query. Rejected as the system of record: its writes are 9–10 times slower than Postgres's, and its schema is unchecked.

Q5 is excluded from every comparison. Only the relational model designs provenance, the Met has none, and Neo4j's fastest Q5 (122.0 ms) checks a relationship type that doesn't exist.

## Evidence

Final run: `make results-all` at commit 79d8e82. Each cell is **warm median / p95 ms · work examined · lines of query code**. Work is rows read (Postgres), documents / keys examined (Mongo) and db hits (Neo4j). Times are client wall time in one Python harness with no instrumentation; writes include their commit.

| Question | Postgres | Mongo | Neo4j | Files |
|---|---|---|---|---|
| Q1 one artwork | 3.1 / 5.2 · 13 · 55 | **0.4 / 0.5** · 1 / 1 · 2 | 3.4 / 9.9 · 65 · 25 | [`q1`](../queries/sql/q1_one_artwork.sql), [`m1`](../queries/mongo/m1_one_artwork.js), [`c1`](../queries/cypher/c1_one_artwork.cypher) |
| Q1 from the JSONB read model (absorption) | 0.6 / 1.7 · 2 · 4 (cold 11.0, against Mongo's 6.6) | | | [`q1c`](../queries/sql/q1c_jsonb_read_model.sql) |
| Q2 same donor | **3.5 / 5.0** · 4,503 · 18 | 5.6 / 7.7 · 2,304 / 4,498 · 13 | 8.3 / 12.2 · 9,003 · 7 | [`q2`](../queries/sql/q2_same_donor.sql), [`m2`](../queries/mongo/m2_same_donor.js), [`c2`](../queries/cypher/c2_same_donor.cypher) |
| Q3 two hops, declarative | 1,912.9 / 2,296.2 · 1,615,978 · 36 | 115.3 / 132.3 · 26,876 / 33,779 · 29 | **20.3 / 27.4** · 109,220 · 15 | [`q3`](../queries/sql/q3_two_hops.sql), [`m3`](../queries/mongo/m3_two_hops.js) (a), [`c3`](../queries/cypher/c3_two_hops.cypher) |
| Q3 two hops, hand-planned | **19.4 / 21.3** · 47,103 · 45 | 37.8 / 48.5 end to end (33.6 / 43.5 round trips only) · 24,120 / 33,779 · 20 | (the same pattern) | [`q3_local`](../queries/sql/q3_two_hops_local.sql), [`m3`](../queries/mongo/m3_two_hops.js) (b) |
| Q3 depth k = 1..3 | 239.0 / 401.6 · 435,851 · 62 | not written | **89.5 / 142.6** · 1,000,945 · 24 | [`q3_depth`](../queries/sql/q3_depth_sweep.sql), [`c3_depth`](../queries/cypher/c3_depth_sweep.cypher) |
| Q4 per period | **273.5 / 307.3** · 1,603,627 · 24 | 1,356.8 / 1,637.0 · 1,110,701 / 1,191,205 · 17 | 439.4 / 497.2 · 4,719,015 · 14 | [`q4`](../queries/sql/q4_per_period.sql), [`m4`](../queries/mongo/m4_per_period.js), [`c4`](../queries/cypher/c4_per_period.cypher) |
| Q5 provenance (0 rows) | 163.3 / 183.2 · 504,014 · 12 | 294.1 / 364.8 · 504,014 / 1 · 6 | 122.0 / 176.5 · 2,016,057 · 6 | [`q5`](../queries/sql/q5_provenance.sql), [`m5`](../queries/mongo/m5_provenance.js), [`c5`](../queries/cypher/c5_provenance.cypher) |
| Rename a party | **0.7 / 11.1** · 1 · 1 | 17.2 / 19.5 · 2,211 / 2,211 · 6 | 7.1 / 14.3 · 4 · 3 | [`q6`](../queries/sql/q6_rename_party.sql), [`m6`](../queries/mongo/m6_rename_party.js), [`c6`](../queries/cypher/c6_rename_party.cypher) |
| Rename, with every JSONB copy, one transaction (absorption) | 38.0 / 51.3 · 2,212 · 10 (1 party + 2,210 documents) | | | [`q6c`](../queries/sql/q6c_rename_with_doc.sql) |
| Merge, keep the larger | **1.1 / 1.8** · 7 · 3 | 19.2 / 24.9 · 2,213 / 2,215 · 9 | 10.2 / 24.1 · 24 · 10 | as above |
| Merge, keep the smaller | **12.1 / 18.7** · 2,214 · 2 (rolled back) | 26.6 / 32.8 · 2,211 / 2,211 · 7 (reverted) | not written | as above |

### The central finding: the crossover between two and three hops

| Depth | New works | Postgres (hand-planned) | Neo4j (pattern) | Ratio |
|---|---|---|---|---|
| k ≤ 2 | 2,689 + 18,739 | 19.4 ms · 47,103 rows · 45 lines | 20.3 ms · 109,220 db hits · 15 lines | 1.05 (level) |
| k ≤ 3 | + 154,197 | 239.0 ms · 435,851 rows · 62 lines | 89.5 ms · 1,000,945 db hits · 24 lines | 2.7 (graph) |

Both stores do about nine times more work for the third hop. Postgres's time grows 12.3 times and Neo4j's 4.4 times. Below the crossover the graph's advantage is the query's length, not its speed. Above it, the advantage is speed too, and it widens with depth for as long as the frontier keeps growing: three hops already reach 175,625 works, 35 % of the collection. This is the only boundary in §1 that comes from a crossover rather than a ranking. It is also the one most exposed to scale (§7).

### Measurement history: which claims flipped, and why

| Protocol | Timer | Memory | What it said | What flipped next |
|---|---|---|---|---|
| **P0, session 3** ([`RESULTS-postgres.md`](../queries/RESULTS-postgres.md), [`RESULTS-mongo.md`](../queries/RESULTS-mongo.md)) | one cold and one warm run: psql `\timing`, Mongo explain and wall time | defaults | Point reads at parity (Postgres 1.2, Mongo 1.0 ms); Mongo's cold m3a varied 1,894 / 551 / 734 ms across runs | Single runs couldn't separate a 0.2 ms difference from noise |
| **P1, 40feea3** | 1 cold + 10 warm, each store's own server-side timer (EXPLAIN ANALYZE, executionTimeMillis, PROFILE) | defaults | **The graph pattern is the fastest two-hop query** (15.0 against 25.5 ms hand-planned); Postgres's declarative Q3 at 2,829 ms; Mongo's Q1 "0 ms"; Neo4j's rename 33,724 db hits | The timers weren't comparable. EXPLAIN ANALYZE's per-node timing put Q3 at 2,829 ms against psql's 1,914; Mongo's whole-millisecond timer read Q1 as 0; Neo4j's server time left out the round trip and decoding that a client pays (two hops: 15.0 server-side, 36.0 client-side in P2) |
| **P2, a9f6d2e / 790f6b0** | one uninstrumented client harness for all three stores | defaults (Postgres 128 MB, Mongo 3.4 GiB, Neo4j 512 MiB, smaller than its store) | **Flipped: the hand-planned SQL is faster at two hops** (24.8 against 36.0 ms); Neo4j merges faster than Postgres (6.3 against 7.0); Neo4j ahead of Mongo on Q2 (8.0 against 10.3); with the `:Party(name)` index, Neo4j's rename is 4 db hits | The caches differed by 27 times, and Postgres lacked the Q4 indexes the others had |
| **P3, 79d8e82 (final)** | as P2; m3b timed end to end; Mongo's b′ merge timed | 3 GiB container, 1 GiB cache, every store | **Two hops: level** (19.4 against 20.3); **flipped: Postgres merges fastest** (1.1 against 10.2); **flipped: Mongo ahead of Neo4j on Q2** (5.6 against 8.3); Q1 p95: Mongo ahead of Postgres (0.5 against 5.2) | A new question, not a new protocol: would the document beat the join inside Postgres? |
| **Absorption test (this revision)** | as P3, for q1c and q6c | as P3 | **The page's 2.7 ms gap was the join, not the store:** the same document in Postgres reads in 0.6 ms. MongoDB leaves the decision | — |

**The claims that survived every protocol are the ones this ADR rests on:**

- Neo4j wins at three hops: 93 against 343 ms in P1, 103 against 314 in P2, 89.5 against 239.0 in P3.
- Postgres wins the aggregate, ahead of Neo4j and then Mongo in every protocol.
- Mongo's rename rewrites 2,210 documents against 1 row in Postgres.
- The declarative SQL traversal is the slowest Q3 by an order of magnitude or more.

**The claims that flipped all depended on the timer or the cache, not on the model:**

- who is fastest at two hops;
- who merges fastest;
- who is second on Q2.

The absorption test changed the decision without changing any earlier number: it measured an alternative the first draft had named and left unmeasured. The method is part of the evidence. A ranking decided by a few milliseconds is a claim about the harness until it survives an equal budget.

## 7. Residual risk

1. **Identity is resolved by string.** Constituents without a ULAN or Wikidata URI are keyed by normalized name plus biography. 266 of the 40,975 `name_bio` constituents (0.65 %) have exactly the display name of a ULAN-identified one (`INGEST.md` §4). That is a floor on the duplicates, not a count: names that differ by a character aren't caught. The Havemeyer merge (Q6b) is one hand-found case. Every store inherits these duplicates from `core.*`, and traversals count a duplicated person as two entities.
2. **Free-text fields carry the meaning.** "Edo" appears in 71 distinct `period` strings (Q4c), with variant dashes, date ranges and qualifiers. Q4 counts 1,933 distinct periods, which are spellings, not periods. Every model groups the strings faithfully and the count is wrong in all three. The backlog's period table, with year intervals and a certainty field, is the fix, and it is a schema change (risk 6).
3. **Work against item (FRBR).** The Met catalogues objects: each impression of the Great Wave is its own artwork. FRBR separates the work from its expressions, manifestations and items. The model has no work entity, so Q2 and Q3 count impressions. A question about "the Great Wave" has no node, document or row to start from.
4. **The source export is lossy.** The CSV's `Constituent ID` is the API ID with its last digit dropped, so it can't be used as an identity (`docs/findings/constituent-id-spike.md`). Every model is built on a reconstruction of identity that the source made ambiguous. A second source (Chicago) will meet the same problem from the other side.
5. **One machine, 504k rows, all in memory.** Every store's working set fits in its 1 GiB cache, there is no network between client and store, and only one store runs a query at a time. Scale can move every crossover:
   - a Postgres frontier that spills to disk;
   - a Neo4j store larger than its page cache (P2 had one: 512 MiB for a 540 MiB store);
   - documents too large for one read (the 33 KB outlier).

   The least robust number is the two-hop parity. The page's gap is no longer a boundary between stores.
6. **Schema evolution is untested.** The lab hasn't changed a schema in any store since the load. The trade-off table (§5) predicts that a change costs one checked migration in Postgres and two unchecked mappings in the projections. That prediction is the decision's largest unmeasured cost. Phase 2 (the Chicago data, provenance, the title split as migration 004) measures it, and ADR-002 records the result.
7. **The synchronization pipeline is unbuilt.** The decision assumes an outbox or CDC feed to Neo4j with bounded lag and idempotent apply. The lab rebuilds the graph in bulk instead. Projection lag is therefore a design risk with no measurement behind it.
8. **The JSONB copy shares Postgres's cache, and the other Postgres numbers were measured without it.** `core.artwork_doc` adds 753 MB to a 1 GiB `shared_buffers`. Q2, Q3, Q4 and the writes were measured before the table existed. With page reads competing for the same cache, those numbers can move, and they have not been re-measured.
9. **Only the rename was measured with copies.** The merge with copies (repoint 1 or 2,210 acquisition elements, delete the party, rename the survivor, all in `core.artwork_doc` too) and an artwork's own edits are not measured. A party with ten times Havemeyer's works would cost a rename about ten times 38 ms, inside one transaction holding the rows' locks.
10. **Graph absorption is pending, not refuted.** SQL/PGQ (ISO/IEC 9075-16) was reverted from Postgres 19 and may arrive in Postgres 20. The depth boundary is a fact about the engines available today.

## References

- E. F. Codd, "A Relational Model of Data for Large Shared Data Banks", *Communications of the ACM* 13(6), 1970. <https://doi.org/10.1145/362384.362685>
- E. F. Codd, "Further Normalization of the Data Base Relational Model", IBM Research Report RJ909, 1971; in R. Rustin (ed.), *Data Base Systems*, Courant Computer Science Symposia 6, Prentice-Hall, 1972.
- William Kent, "A Simple Guide to Five Normal Forms in Relational Database Theory", *Communications of the ACM* 26(2), 1983. <https://doi.org/10.1145/358024.358054>
- Charles W. Bachman, "The Programmer as Navigator", *Communications of the ACM* 16(11), 1973 (Turing Award lecture). <https://doi.org/10.1145/355611.362534>
- Eric Evans, *Domain-Driven Design*, Addison-Wesley, 2003, ch. 6 ("Aggregates").
- Pramod J. Sadalage and Martin Fowler, *NoSQL Distilled*, Addison-Wesley, 2012, ch. 2 ("Aggregate Data Models").
- Nadime Francis et al., "Cypher: An Evolving Query Language for Property Graphs", *SIGMOD 2018*. <https://doi.org/10.1145/3183713.3190657>
- Michael Stonebraker and Andrew Pavlo, "What Goes Around Comes Around... And Around...", *SIGMOD Record* 53(2), 2024. <https://db.cs.cmu.edu/papers/2024/whatgoesaround-sigmodrec2024.pdf>
- Nathan Bronson et al., "TAO: Facebook's Distributed Data Store for the Social Graph", *USENIX ATC 2013*. <https://www.usenix.org/conference/atc13/technical-sessions/presentation/bronson>
- Greg Young, "CQRS Documents", 2010. <https://cqrs.files.wordpress.com/2010/11/cqrs_documents.pdf>
- Martin Kleppmann and Chris Riccomini, *Designing Data-Intensive Applications*, 2nd ed., O'Reilly: ch. 3 (data models, derived data) and ch. 12 (change data capture, event sourcing).
- IFLA Study Group, *Functional Requirements for Bibliographic Records: Final Report*, K. G. Saur, 1998. <https://repository.ifla.org/handle/20.500.14598/811>
- Martin Fowler, "CQRS". <https://martinfowler.com/bliki/CQRS.html>
- PostgreSQL 19 documentation, "JSON Types" (jsonb, GIN `jsonb_path_ops`) and "Concurrency Control" (MVCC). <https://www.postgresql.org/docs/19/datatype-json.html>, <https://www.postgresql.org/docs/19/mvcc.html>
- Neon, "PostgreSQL 19: SQL/PGQ Property Graph Queries" (the 2026-09-07 revert). <https://neon.com/postgresql/postgresql-19/sql-pgq-graph-queries>

## Changelog

- **2026-12-25**: Revised and accepted after the absorption test: the page's read model moves from MongoDB to `core.artwork_doc` in Postgres (0.6 ms against Mongo's 0.4; rename with copies 38.0 ms, atomic); SQL/PGQ found absent from Postgres 19.0, so the depth boundary stands. Alternatives gains the "Postgres only (absorption)" row; risks 8–10 added.
- **2026-12-25**: First draft, from the final run (P3, commit 79d8e82): MongoDB as the page's read model.
