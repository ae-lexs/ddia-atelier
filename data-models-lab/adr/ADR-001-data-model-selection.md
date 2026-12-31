# ADR-001: Postgres alone, a normalized core plus a JSONB read model; a graph projection only on a measured trigger

- **Status:** Accepted (lab decision, data-models-lab, DDIA Chapter 3). Final revision: the first draft kept MongoDB for the page and Neo4j for deep traversals. The absorption test removed MongoDB, and the same cost test, applied to Neo4j, made it conditional (§1, "What changed").
- **Date:** 2026-12-25
- **Evidence:** [`queries/RESULTS-all.md`](../reports/RESULTS-all.md), from `make migrate && make project-artwork_doc && make results-all`. Every Postgres number is measured with `core.artwork_doc` present in the same 1 GiB cache. 49 of 49 count checks match across the three stores. The query files are linked in the Evidence table below.
- **Designs:** [`docs/RELATIONAL-DESIGN.md`](../docs/RELATIONAL-DESIGN.md), [`docs/DOCUMENT-DESIGN.md`](../docs/DOCUMENT-DESIGN.md), [`docs/GRAPH-DESIGN.md`](../docs/GRAPH-DESIGN.md); each store's load report: [`reports/INGEST-met.md`](../reports/INGEST-met.md), [`reports/PROJECTION-mongo.md`](../reports/PROJECTION-mongo.md), [`reports/PROJECTION-neo4j.md`](../reports/PROJECTION-neo4j.md).
- **Environment:** one laptop, Docker Compose. Every store runs in a 3 GiB container with a 1 GiB database cache. The data is the Met's 504,013 works, all of it warm in memory. Absolute numbers belong to this machine; the claims are about rankings, ratios and the triggers.

## 1. Decision

For one museum collection, use **Postgres alone**:

- **The normalized core (`core.*`) is the system of record.** Every write goes there: renames, identity merges, new works. It answers the many-to-many lookup (Q2), the aggregates (Q4) and traversals of up to three hops, with the hand-planned frontier query.
- **The catalogue page (Q1) is read from a JSONB read model, `core.artwork_doc`.** One document per artwork, the same shape as the Mongo document, derived from `core.*` and kept in step **in the writer's transaction**, so a rename changes the fact and every copy of it atomically.
  - **That holds for a single write. A bulk change, such as a reparse, rebuilds `artwork_doc` right after instead,** and until the rebuild ends the page shows the old values. How it's rebuilt is [ADR-002](ADR-002-schema-evolution.md), decision 3.

**One cost test decides every specialized store.** A specialized store earns its place only when a hot path has a latency budget that Postgres misses and the specialized store meets, measured at p95. Postgres's measured p95 is the threshold. Each threshold below is a range of measured p95s, not one number: run-to-run variance on this machine is as large as that range. Before either trigger is acted on, both stores must be re-measured on the production machine, with the production data, under this protocol.

- **MongoDB, for the page: not added.** Postgres's page p95 from `core.artwork_doc` is **1.4–1.7 ms** (1.7 in the absorption test, under P3's setup; 1.4 in P4). Mongo's is 0.3–0.5 ms (0.5 in P3, 0.3 in P4). MongoDB would be added only for a page budget below Postgres's re-measured p95, which on this machine falls in 1.4–1.7 ms. No question in the lab has one.
- **Neo4j, for deep traversals: conditional.** Add the graph projection (§6, "Postgres + Neo4j") when either trigger fires:
  1. **Three-hop traversals become an interactive feature with a p95 budget.** The zones come from the measured three-hop p95 ranges (`q3_depth_sweep.sql`), which don't overlap: Neo4j 143–161 ms (142.6 in P3, 161.4 in P4) and Postgres 244–546 ms (across every protocol run: P3 401.6, P4 364.3, the clean-volume verification 243.9, the `work_mem` control 545.5, and at 64 MB 323.2 and 421.2).
     - **Below 161 ms:** no store reliably meets it (Neo4j's own p95 ranges 143–161); measure again.
     - **161–244 ms:** Neo4j meets it and Postgres doesn't. Add the projection.
     - **244–546 ms:** indeterminate on this machine. Measure on production.
     - **Above 546 ms:** Postgres alone.
  2. **Traversals of four or more hops are required.** Not measured. At three hops the frontier already reaches 175,625 works, 35 % of the collection, and the third hop grew Postgres's time 11.0 times against Neo4j's 2.3 times. A fourth hop is a new measurement, not an extrapolation.

**What changed.**

- **First draft:** three stores. MongoDB was the page's read model, on a 2.7 ms gap between its document read and the normalized join. Neo4j handled traversals of depth 3 or more, on a 2.7× gap at three hops.
- **Absorption test:** the same document, stored in Postgres, read within 0.2 ms of Mongo's in that run (0.6 against 0.4 ms), so MongoDB left the decision. The page's gap was the join's, not the store's.
- **This revision:** the same test applied to Neo4j. Postgres's three-hop p95 is 244–546 ms. Nothing in the lab says a traversal has to be interactive, and a p95 of a few hundred ms is not obviously a failure for a feature no one has asked for. A second database and a CDC pipeline are a standing cost, paid before any reader benefits. The graph is therefore a trigger, not a component. The rerun also weakened the two-hop parity the draft relied on (§ Measurement history).

Writers pay for the decision: a rename that keeps every copy in step costs **47.6 ms and 2,211 rows**, against 0.5 ms and 1 row without the copies. Renames and merges are rare corrections; page reads are the traffic. If a party's copies grow by orders of magnitude, or renames become frequent, the copies move out of the transaction into an asynchronous projection inside Postgres, and readers pay with lag instead.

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

No single model is the fastest for all of them:

- **Q1 goes to the document shape.** Mongo's document is 1.6 ms faster than the normalized join (0.1 against 1.7 ms; 17×). The same document as a JSONB row in Postgres is 0.8 ms faster than the join (0.9 against 1.7 ms; 1.9×).
- **Q2, Q4 and the writes go to the normalized relational model.** Q2 is 2.8 ms faster than in Neo4j (4.1 against 6.9; 1.7×) and 3.9 ms faster than in Mongo (against 8.0; 2.0×). Q4 is 2.0 times faster than in Neo4j and 5.2 times faster than in Mongo.
- **Q3 at three hops goes to the graph:** 2.1 times faster at the median and 2.3 times at p95.

The question this ADR answers is therefore not "which model is fastest" but "which of these gaps is worth a second database". Measured at p95 against a budget, none of them is yet.

## 3. Theoretical grounding

**The relational model (Codd 1970; Codd 1971; Kent 1983).** Relations, keys and functional dependencies. Normalization to third normal form or BCNF stores each fact once, so a change to a fact touches one tuple. The model guarantees *update consistency by construction*: there is no second copy to go stale. The lab measures this directly. A rename is 1 row (Q6a), and a merge repoints 1 row, deletes 1 and renames 1, inside one transaction. The price is that every read of a composite object is a join: 13 rows across five tables for one artwork page (Q1).

**Aggregates as consistency boundaries (Evans 2003; Sadalage and Fowler 2012).** An aggregate is the unit of retrieval and of atomic change. The document model makes the aggregate the storage unit, so m1 is one document, 1 key and 1 document examined. Its guarantee is narrower: **atomicity is per document**. Any fact shared across aggregates is copied, by the extended-reference pattern, and changing it becomes a multi-document write. On a standalone server that write has no transaction: 2,210 documents are rewritten by an `updateMany` that is atomic for each document and not across them (`reports/PROJECTION-mongo.md`, M6). The aggregate is a modelling choice, not a storage engine. Stored as a JSONB row next to the normalized tables, the same aggregate keeps the one-read retrieval (`q1_jsonb_read_model.sql`, 2 rows examined) and gains the transaction, so its copies change atomically with the fact (`q6_rename_with_doc.sql`). This ADR keeps the aggregate and drops the engine.

**The property graph (Francis et al. 2018).** Nodes and relationships with properties. A relationship is stored once and can be read from either end. Cypher's pattern matching declares a path, and the engine expands it from the bound node by following adjacency. The guarantee that matters here is that a relationship is a first-class record. A two-hop query is one pattern, 15 lines, with no join plan to choose.

**The traversal cost model: cost ∝ the sum of degrees at the frontier.** A traversal from an anchor visits every relationship of every node on its current frontier, so the cost of hop k is the sum of degrees across hop k − 1's frontier, not the size of the collection. The lab's numbers fit:

- **The frontiers:** 2,689 new works at k = 1, 18,739 at k = 2, 154,197 at k = 3.
- **Neo4j's work for the third hop** grows 9.2 times (109,220 to 1,000,945 db hits), and Postgres's 9.3 times (47,103 to 435,851 rows read).
- **The work is the same in both stores; what differs is the cost per unit.** Neo4j's time grows 2.3 times and Postgres's 11.0 times. `EXPLAIN (ANALYZE, BUFFERS)` of `q3_depth_sweep.sql` (warm, 358 ms instrumented; `work_mem` 4 MB; [finding](../docs/findings/postgres-q3-depth-explain.md)) shows where Postgres's third hop goes:
  - **Index probes, not a hash join.** The hop is two nested loops that probe the link tables' indexes once per frontier entity: 4,789 constituents (131,412 rows) and 688 parties (143,748 rows), 428,640 buffer hits.
  - **A spill.** The HashAggregate that deduplicates those 275,160 rows into 175,626 works runs in 5 batches and writes **597 temp blocks** (3,376 kB on disk, 247 read back). The planner expected 1,825 rows, 150 times too few, so it sized the hash for memory.
  - **The set difference** (`NOT IN` hop 2, a hashed subplan) is the smallest step.

  The third hop, from the end of the second-hop frontier (143 ms) to the final count (314 ms), takes about 171 ms of the 358. At work_mem 4 MB the third hop's dedup spills to disk (planner estimate 150× too low); raising work_mem to 64 MB removes the spill but not the growth (9.1–11.8×), so the cost is the plan's per-entity index lookups (hypothesis, unisolated). Following adjacency has neither the per-entity index probe nor the spill.
- **The declarative SQL query pays the whole edge set instead of the frontier:** 1,615,978 rows read for two hops. It is the cost model ignored, not refuted.

The cost model explains why Neo4j's lead grows with depth. It does not decide whether that lead is needed. That depends on a budget, which is why the graph is a trigger in §1.

**Atomicity scope: the document versus the transaction.** Postgres and Neo4j put any set of rows, or of nodes and relationships, in one ACID transaction. Mongo's guarantee is the document, unless there is a replica set and a multi-document transaction. Under this decision every copy of a fact lives in one Postgres database and changes in the fact's transaction. The atomicity question disappears, at the cost of the writer's time (§5).

## 4. Genealogy

**Codd against Bachman.** Bachman's Turing lecture, *The Programmer as Navigator* (1973), describes the CODASYL programmer walking record by record along owner–member sets. Codd's relational model was the argument that the programmer should declare the result and let the system find the path. The **hand-planned SQL frontier** in `q3_two_hops_local.sql` is navigation coming back, inside SQL. Its 45 lines spell out the access path, hop by hop, because the declarative edge view (36 lines, 2,065 ms) leaves the planner a join over the whole edge set. The graph pattern is the same navigation, declared again: 15 lines, with the expansion strategy back in the engine. This decision accepts the navigator's cost (62 lines for three hops, against Cypher's 24) as the price of one database. The trigger in §1 is the point where that price stops being worth paying.

**Absorption (Stonebraker and Pavlo 2024).** Their survey of twenty years of non-relational systems concludes that the relational model and SQL absorb each new model's useful ideas (JSON documents, graph queries through SQL/PGQ) and outlast the specialised systems. The lab tested both halves of the claim:

- **JSON absorption holds.** A JSONB table gives the page Mongo's document and a sub-millisecond read inside the system of record. This ADR removed MongoDB on that result.
- **Graph absorption hasn't arrived.** SQL/PGQ was reverted from Postgres 19 before release ([finding](../docs/findings/postgres-sql-pgq.md)). In-Postgres traversal is still hand-planned SQL, and at three hops the specialised engine is 2.1 times faster on the same data.

Absorption needn't be complete to win the decision. A gap that no budget requires is a gap the operator doesn't pay for.

**TAO (Bronson et al. 2013).** Facebook served its social graph from MySQL behind a cache, through a deliberately narrow API (objects and associations, association lists by type and time), because a few dense nodes make general graph queries unpredictable. It is the precedent for this decision: a graph workload at scale, kept in a relational store, with the traversal shape bounded by the API rather than handed to a graph engine. The lab's dense nodes are "Unknown" (4,787 works, excluded as anonymous) and the H. O. Havemeyer collection (2,285 works). They are why Q3 filters entity types, and why 306 entities at hop 1 already reach 18,739 works at hop 2. If the graph projection is ever added, it inherits TAO's lesson: expose traversals of bounded depth from an anchor, not arbitrary pattern queries.

**CQRS and event sourcing (Young 2010; Kleppmann and Riccomini, DDIA ch. 3).** Separate the model that accepts commands from the models that answer queries, and derive the second from the first. The decision keeps CQRS's separation and drops its distribution. `core.*` is the write model and `core.artwork_doc` the read model, in one database, kept in step by the writer's transaction instead of a pipeline. The lab's loaders already derive every projection from `core.*`, not the CSV, so the graph can be added on its trigger without changing the write side.

## 5. Trade-offs: who pays

| Choice | Readers | Writers | Operators | The next schema change |
|---|---|---|---|---|
| **The normalized core as system of record** | Q2 and Q4 are the fastest of any store (4.1 and 267.2 ms). Two hops are the fastest too (22.8 ms), but the query costs **45 lines** against Cypher's **15**, and the declarative version is unusable (2,065 ms) | Pay least: **1 row** per rename (0.5 ms), 3 rows per merge (1.8 ms), atomic | One database to back up, restore, upgrade and monitor | Pays in DDL and migrations, checked by the database: the work is upfront and the safety is enforced |
| **The page's read model as JSONB** (`core.artwork_doc`) | Q1 in **0.9 ms** (p95 1.4) and 4 lines, against the join's 1.7 ms and 55 lines; 0.8 ms behind Mongo at the median, 1.1 ms at p95 | **Pay for every copy, in their own transaction:** a rename rewrites the party and **2,210 documents**, 47.6 ms (p95 69.7) against 0.5 ms, about 95 times slower, but atomic. Each copy is a new row version (MVCC), so a rename also leaves 2,210 dead tuples for vacuum | Pay **753 MB** more on disk and in the same 1 GiB cache as `core.*`, a 46–58 s rebuild (`make project-artwork_doc`), and a GIN index (30 MB) to find a party's copies | Pays twice in one database: the migration and the document's SQL mapping (`projection/core_to_artwork_doc.sql`). JSONB doesn't check the copied fields; the check is the build's comparison with a second assembly from `core.*` (`projection/check_artwork_doc.py`), which needs no other store |
| **Three hops in Postgres, no graph** | Three hops in **250.2 ms, p95 364.3**, against Neo4j's 118.0 / 161.4, and 62 lines against 24. They pay first, if three-hop traversals become interactive | Pay nothing | Pay nothing: no second store, no CDC, no warm-up. The cold three-hop sweep (1,494 ms) is faster than Neo4j's cold sweep (2,006 ms) | Pays in the hand-planned SQL: each new edge type is another branch of the frontier query |
| **Not adding Neo4j now** | Accept the 2.1× three-hop gap until a budget makes it a defect | — | Avoid the bill the first draft carried: a second database, an outbox or CDC feed from Postgres's WAL (DDIA ch. 12) with ordering, retries, idempotent apply, replay (`make project-neo4j`, about 30 s) and lag monitoring, plus 0.4–2.5 s cold starts | Every change lands twice (migration, document mapping), not three times |

The decision puts the cost on writers and on the authors of deep-traversal SQL, not on operators. Writers keep one atomic path, slower by the page's copies. Readers get the page in under 1.5 ms at p95 and every other question from the store that is fastest or within the trigger. The operator runs one database. The bill that the first draft charged operators, for a gap no budget requires, is deferred until a budget does.

## 6. Alternatives considered

Measured on the same data, under the same protocol. Warm median ms (p95 where it decides); the loss is against the best store for that question.

| Alternative | Q1 point read | Q2 lookup | Q3 two hops | Q3 three hops | Q4 aggregate | Writes |
|---|---|---|---|---|---|---|
| **Postgres only, normalized** (no read model) | loses: 1.7 against 0.1 (+1.6 ms; p95 2.6 against 0.3, +2.3 ms), 55 lines against 2 | best (4.1) | best, hand-planned (22.8); declarative 2,065 | loses: 250.2 against 118.0 (2.1×) | best (267.2) | best (0.5 / 1.8) |
| **Postgres only (absorption): the decision** | close: 0.9 against 0.1 (+0.8 ms; p95 1.4 against 0.3, +1.1 ms), 4 lines against 2 | best (4.1) | best, hand-planned (22.8) | loses: 250.2 against 118.0 (2.1×); p95 364.3 against 161.4. SQL/PGQ isn't in Postgres 19.0; recursive CTE not measured | best (267.2) | rename with every copy: 47.6, +47.1 ms against 0.5 without copies and +31.4 ms against Mongo's 16.2 (2.9×); 2,211 rows, **atomic** |
| **Postgres + Neo4j (conditional: §1's trigger)** | as the decision | as the decision | as the decision | **best: 118.0, p95 161.4**, 24 lines | as the decision | as the decision in Postgres, plus the projection's apply: 4.7 per rename, 7.4 per merge in Neo4j, behind a pipeline |
| **Postgres + Mongo + Neo4j (the first draft)** | best (0.1) | as the decision | as the decision | best (118.0) | as the decision | Postgres's 0.5 / 1.8, plus 2,210 Mongo documents per rename (16.2), not atomic, plus the graph's apply |
| **Mongo only** | best (0.1) | loses: 8.0 against 4.1 (+3.9 ms; 2.0×) | loses: 48.0 app-side, end to end, against 22.8 (2.1×); 123.8 in one pipeline | not written; `$graphLookup` untested | loses: 1,388.4 against 267.2 (5.2×) | loses: rename 16.2 against 0.5 (+15.7 ms; 32×), 2,210 documents against 1 row, not atomic |
| **Neo4j only** | loses: 3.4 against 0.1 (+3.3 ms) | loses: 6.9 against 4.1 (+2.8 ms; 1.7×) | loses: 51.1 against 22.8 (2.2×), in 15 lines | best (118.0) | loses: 528.6 against 267.2 (2.0×) | loses: rename 4.7 against 0.5 (+4.2 ms; 9.4×), merge 7.4 against 1.8 (+5.6 ms; 4.1×) |

- **Postgres only, normalized.** It loses the page by 1.6 ms at the median (2.3 at p95) and three hops by 132 ms. Both losses are latency, not correctness. Adding the JSONB table moves the page to 0.9 ms for 753 MB and a slower rename, which is the decision.
- **Postgres only (absorption).** The decision. Measured: `core.artwork_doc` (migration 005) holds the Mongo document for all 504,013 works, 753 MB, identical to Mongo's in a sample of about 5,000 documents, rechecked against `core.*` on every build. The page read is sub-millisecond. The rename with every copy is the price: 47.6 ms, 2,210 documents, atomic. The graph half of absorption couldn't be tested, because SQL/PGQ was reverted from Postgres 19.
- **Postgres + Neo4j (the conditional alternative).** What the decision becomes when §1's trigger fires. It halves three-hop latency at the median, 250.2 → 118.0 ms (p95 364.3 → 161.4), with a 24-line pattern. In exchange it adds a second database, a CDC or outbox pipeline to a second consumer, projection lag for deep-traversal readers, and 0.4–2.5 s cold starts. Neo4j's cold three-hop run (2,006 ms) is slower than Postgres's (1,494 ms), so its advantage is a warm one, and the operator must keep it warm. The loaders already derive the graph from `core.*`, so the step is additive: no change to the write side.
- **Postgres + Mongo + Neo4j (the first draft).** Rejected by the absorption test. Mongo's only win, the page, is 0.8 ms ahead of the JSONB row at the median and 1.1 ms at p95, against a second store and a 2,210-document non-atomic rename.
- **Mongo only.** It loses four of the six: Q2, Q3, Q4 and the writes. It has no store-side unique constraint, so it would have accepted the duplicate party that Postgres refused (`reports/PROJECTION-mongo.md`, M6). Rejected: the cheapest read is paid for with the most expensive and least safe write.
- **Neo4j only.** It wins three hops. It loses the page, the lookup, two hops, the aggregate and both writes, and it pays 0.4–2.5 s cold on every query. Rejected as the system of record: its writes are 4.2–5.6 ms slower than Postgres's (4–9×), and its schema is unchecked.

Q5 is excluded from every comparison. Only the relational model designs provenance, the Met has none, and Neo4j's Q5 (140.2 ms) checks a relationship type that doesn't exist.

## Evidence

Final run: `make migrate && make project-artwork_doc && make results-all`, with `core.artwork_doc` present. Each cell is **warm median / p95 ms · work examined · lines of query code**. Work is rows read (Postgres), documents / keys examined (Mongo) and db hits (Neo4j). Times are client wall time in one Python harness with no instrumentation; writes include their commit.

| Question | Postgres | Mongo | Neo4j | Files |
|---|---|---|---|---|
| Q1 one artwork | 1.7 / 2.6 · 13 · 55 | **0.1 / 0.3** · 1 / 1 · 2 | 3.4 / 9.0 · 65 · 25 | [`.sql`](../queries/postgres/q1_one_artwork.sql), [`.js`](../queries/mongo/q1_one_artwork.js), [`.cypher`](../queries/neo4j/q1_one_artwork.cypher) |
| Q1 from the JSONB read model (the decision) | 0.9 / 1.4 · 2 · 4 (cold 3.8, against Mongo's 6.8) | | | [`q1_jsonb_read_model.sql`](../queries/postgres/q1_jsonb_read_model.sql) |
| Q2 same donor | **4.1 / 5.4** · 4,503 · 18 | 8.0 / 8.8 · 2,304 / 4,498 · 13 | 6.9 / 15.3 · 9,003 · 7 | [`.sql`](../queries/postgres/q2_same_donor.sql), [`.js`](../queries/mongo/q2_same_donor.js), [`.cypher`](../queries/neo4j/q2_same_donor.cypher) |
| Q3 two hops, declarative | 2,065.0 / 2,163.7 · 1,615,978 · 36 | 123.8 / 166.7 · 26,876 / 33,779 · 29 | **51.1 / 72.3** · 109,220 · 15 | [`.sql`](../queries/postgres/q3_two_hops.sql), [`.js`](../queries/mongo/q3_two_hops.js) (a), [`.cypher`](../queries/neo4j/q3_two_hops.cypher) |
| Q3 two hops, hand-planned | **22.8 / 28.1** · 47,103 · 45 | 48.0 / 86.4 end to end (51.5 / 68.2 round trips only) · 24,120 / 33,779 · 20 | (the same pattern) | [`q3_two_hops_local.sql`](../queries/postgres/q3_two_hops_local.sql), [`.js`](../queries/mongo/q3_two_hops.js) (b) |
| Q3 depth k = 1..3 | 250.2 / 364.3 · 435,851 · 62 (cold 1,494) | not written | **118.0 / 161.4** · 1,000,945 · 24 (cold 2,006) | [`q3_depth_sweep.sql`](../queries/postgres/q3_depth_sweep.sql), [`q3_depth_sweep.cypher`](../queries/neo4j/q3_depth_sweep.cypher) |
| Q4 per period | **267.2 / 303.5** · 1,603,627 · 24 | 1,388.4 / 1,997.2 · 1,110,701 / 1,191,205 · 17 | 528.6 / 915.2 · 4,719,015 · 14 | [`.sql`](../queries/postgres/q4_per_period.sql), [`.js`](../queries/mongo/q4_per_period.js), [`.cypher`](../queries/neo4j/q4_per_period.cypher) |
| Q5 provenance (0 rows) | 163.4 / 241.2 · 504,014 · 12 | 330.5 / 397.7 · 504,014 / 1 · 6 | 140.2 / 254.9 · 2,016,057 · 6 | [`.sql`](../queries/postgres/q5_provenance.sql), [`.js`](../queries/mongo/q5_provenance.js), [`.cypher`](../queries/neo4j/q5_provenance.cypher) |
| Rename a party | **0.5 / 5.9** · 1 · 1 | 16.2 / 20.0 · 2,211 / 2,211 · 6 | 4.7 / 7.9 · 4 · 3 | [`.sql`](../queries/postgres/q6_rename_party.sql), [`.js`](../queries/mongo/q6_rename_party.js), [`.cypher`](../queries/neo4j/q6_rename_party.cypher) |
| Rename, with every JSONB copy, one transaction (the decision) | 47.6 / 69.7 · 2,212 · 10 (1 party + 2,210 documents) | | | [`q6_rename_with_doc.sql`](../queries/postgres/q6_rename_with_doc.sql) |
| Merge, keep the larger | **1.8 / 2.8** · 7 · 3 | 16.5 / 29.6 · 2,213 / 2,215 · 9 | 7.4 / 11.2 · 24 · 10 | as above |
| Merge, keep the smaller | **10.7 / 15.7** · 2,214 · 2 (rolled back) | 26.4 / 33.1 · 2,211 / 2,211 · 7 (reverted) | not written | as above |

### The central finding: the graph's lead appears at the third hop, and a budget decides whether it matters

| Depth | New works | Postgres (hand-planned) | Neo4j (pattern) | Ratio (median / p95) |
|---|---|---|---|---|
| k ≤ 2 | 2,689 + 18,739 | 22.8 / 28.1 ms · 47,103 rows · 45 lines | 51.1 / 72.3 ms · 109,220 db hits · 15 lines | 0.45 / 0.39 (Postgres faster). **Not robust across runs (P1–P4 flipped):** graph faster in P1, SQL in P2, level in P3, SQL in P4 |
| k ≤ 3 | + 154,197 | 250.2 / 364.3 ms · 435,851 rows · 62 lines | 118.0 / 161.4 ms · 1,000,945 db hits · 24 lines | 2.1 / 2.3 (graph faster) |

Both stores do about nine times more work for the third hop. Postgres's time grows 11.0 times and Neo4j's 2.3 times. Below three hops the graph's advantage is the query's length, not its speed. In this run Postgres is 2.2 times faster at two hops, where the previous run had the two level. At three hops the graph is faster in every protocol the lab has run. The lead is real and it grows with depth. §1 turns it into a trigger instead of a component, because no measured question carries a budget that Postgres's 244–546 ms p95 misses.

### Measurement history: which claims flipped, and why

| Protocol | Timer | Memory | What it said | What flipped next |
|---|---|---|---|---|
| **P0, session 3** ([`RESULTS-postgres.md`](../reports/archive/RESULTS-postgres.md), [`RESULTS-mongo.md`](../reports/archive/RESULTS-mongo.md)) | one cold and one warm run: psql `\timing`, Mongo explain and wall time | defaults | Point reads at parity (Postgres 1.2, Mongo 1.0 ms); Mongo's cold m3a varied 1,894 / 551 / 734 ms across runs | Single runs couldn't separate a 0.2 ms difference from noise |
| **P1, 40feea3** | 1 cold + 10 warm, each store's own server-side timer (EXPLAIN ANALYZE, executionTimeMillis, PROFILE) | defaults | **The graph pattern is the fastest two-hop query** (15.0 against 25.5 ms hand-planned); Postgres's declarative Q3 at 2,829 ms; Mongo's Q1 "0 ms"; Neo4j's rename 33,724 db hits | The timers weren't comparable. EXPLAIN ANALYZE's per-node timing put Q3 at 2,829 ms against psql's 1,914; Mongo's whole-millisecond timer read Q1 as 0; Neo4j's server time left out the round trip and decoding that a client pays (two hops: 15.0 server-side, 36.0 client-side in P2) |
| **P2, a9f6d2e / 790f6b0** | one uninstrumented client harness for all three stores | defaults (Postgres 128 MB, Mongo 3.4 GiB, Neo4j 512 MiB, smaller than its store) | **Flipped: the hand-planned SQL is faster at two hops** (24.8 against 36.0 ms); Neo4j merges faster than Postgres (6.3 against 7.0); Neo4j ahead of Mongo on Q2 (8.0 against 10.3); with the `:Party(name)` index, Neo4j's rename is 4 db hits | The caches differed by 27 times, and Postgres lacked the Q4 indexes the others had |
| **P3, 79d8e82** | as P2; m3b timed end to end; Mongo's b′ merge timed | 3 GiB container, 1 GiB cache, every store | **Two hops: level** (19.4 against 20.3); **flipped: Postgres merges fastest** (1.1 against 10.2); **flipped: Mongo ahead of Neo4j on Q2** (5.6 against 8.3). First draft of this ADR | A new question, not a new protocol: would the document beat the join inside Postgres? |
| **Absorption test** | as P3, for `q1_jsonb_read_model.sql` and `q6_rename_with_doc.sql` only | as P3 | **The page's gap was the join, not the store:** the JSONB document read in 0.6 ms against Mongo's 0.4. MongoDB left the decision | The other Postgres numbers were measured without the 753 MB table in the cache |
| **P4 (final)** | as P3, every file | as P3, with `core.artwork_doc` in Postgres's cache | **Flipped: Postgres 2.2× faster at two hops** (22.8 against 51.1); **flipped back: Neo4j ahead of Mongo on Q2** (6.9 against 8.0); Neo4j at three hops still ahead, 2.1× (118.0 against 250.2) | — |

**P4's moves are mostly not the table's doing.** `core.artwork_doc` can only change Postgres's numbers, but Neo4j's moved too, with nothing changed in Neo4j: two hops 20.3 → 51.1 ms, Q4's p95 497 → 915 ms. Mongo's point read went 0.4 → 0.1 ms. The cause is not isolated. A memory snapshot after the run showed the three containers at about 2.4 GiB of the VM's 7.8, which makes memory pressure unlikely, but a snapshot after the fact doesn't establish it. The lesson for the method is that run-to-run variance on this machine is larger than several of the gaps the lab has ranked.

**The claims that survived every protocol are the ones this ADR rests on:**

- Neo4j wins at three hops: 93 against 343 ms in P1, 103 against 314 in P2, 89.5 against 239.0 in P3, 118.0 against 250.2 in P4.
- Postgres wins the aggregate, ahead of Neo4j and then Mongo in every protocol.
- Mongo's rename rewrites 2,210 documents against 1 row in Postgres.
- The declarative SQL traversal is the slowest Q3 by an order of magnitude or more.
- From the absorption test on, the JSONB document reads in under 1 ms (0.6, then 0.9).

**The claims that flipped all depended on the timer, the cache or the run, not on the model:**

- who is fastest at two hops (graph, then SQL, then level, then SQL);
- who merges fastest;
- who is second on Q2.

**p95 from 10 runs ≈ the maximum; tail claims need ≥ 100 runs.**

The method is part of the evidence. A ranking decided by a few milliseconds is a claim about the harness until it survives a rerun. The decision's triggers are therefore stated as p95 budgets against the range of measured p95s (Postgres three hops 244–546 ms across every protocol run, Neo4j 143–161 ms across P3 and P4; the page 1.4–1.7 ms against 0.3–0.5 ms), not as rankings, and they hold only after a re-measurement on the production machine.

## 7. Residual risk

1. **Identity is resolved by string.** Constituents without a ULAN or Wikidata URI are keyed by normalized name plus biography. 266 of the 40,975 `name_bio` constituents (0.65 %) have exactly the display name of a ULAN-identified one (`reports/INGEST-met.md` §4). That is a floor on the duplicates, not a count: names that differ by a character aren't caught. The Havemeyer merge (Q6b) is one hand-found case. Every projection inherits these duplicates from `core.*`, and traversals count a duplicated person as two entities.
2. **Free-text fields carry the meaning.** "Edo" appears in 71 distinct `period` strings (Q4c), with variant dashes, date ranges and qualifiers. Q4 counts 1,933 distinct periods, which are spellings, not periods. Every model groups the strings faithfully and the count is wrong in all three. The backlog's period table, with year intervals and a certainty field, is the fix, and it is a schema change (risk 6).
3. **Work against item (FRBR).** The Met catalogues objects: each impression of the Great Wave is its own artwork. FRBR separates the work from its expressions, manifestations and items. The model has no work entity, so Q2 and Q3 count impressions. A question about "the Great Wave" has no node, document or row to start from.
4. **The source export is lossy.** The CSV's `Constituent ID` is the API ID with its last digit dropped, so it can't be used as an identity (`docs/findings/met-constituent-id-spike.md`). Every model is built on a reconstruction of identity that the source made ambiguous. A second source (Chicago) will meet the same problem from the other side.
5. **One machine, 504k rows, all in memory, and noisy.** Every store's working set fits its 1 GiB cache, there is no network between client and store, and only one store runs a query at a time. Scale can move every threshold:
   - a Postgres frontier that spills to disk;
   - `core.artwork_doc` plus `core.*` outgrowing `shared_buffers`;
   - documents too large for one read (the 33 KB outlier).

   Run-to-run variance moved an unchanged store 2.5 times between P3 and P4. The triggers in §1 should be re-measured on the production machine before anyone acts on them.
6. **Schema evolution is untested.** The lab hasn't changed a schema since the load. §5 predicts that a change costs one checked migration plus one unchecked JSONB mapping, and a third mapping once the graph is added. That prediction is the decision's largest unmeasured cost. Phase 2 (the Chicago data, provenance, the title split as migration 004) measures it, and ADR-002 records the result.
7. **Only the rename was measured with copies.** The merge with copies (repoint 1 or 2,210 acquisition elements, delete the party, rename the survivor, all in `core.artwork_doc` too) and an artwork's own edits are not measured. A party with ten times Havemeyer's works would cost a rename about ten times 47.6 ms, inside one transaction holding the rows' locks.
8. **The recursive CTE is unmeasured.** Postgres's other way to express k hops, `WITH RECURSIVE` over the edge set, was not built. It could move Postgres's three-hop p95, and with it the threshold in §1's first trigger, in either direction. The trigger is stated against the hand-planned frontier, the best in-Postgres query the lab has.
9. **Four or more hops are unmeasured.** The second trigger rests on the third hop's growth rates (11.0× for Postgres, 2.3× for Neo4j) and on a frontier that already covers 35 % of the collection. At four hops both stores may simply read most of the graph, and the gap may narrow rather than widen.
10. **Graph absorption is pending, not refuted.** SQL/PGQ (ISO/IEC 9075-16) was reverted from Postgres 19 and may arrive in Postgres 20. If it does, the first trigger should be measured against it before the graph projection is built.
11. **The cost allocation assumes a read-heavy workload, and the mix is unmeasured.** §5 puts the bill on writers because renames and merges are rare corrections and page reads are the traffic. No read or write rate was measured. A bulk correction, such as an identity-resolution pass that renames or merges hundreds of parties (risk 1), inverts who pays. Each rename of a large party costs about 47.6 ms and 2,210 row versions in one transaction, so 500 Havemeyer-sized renames are about 24 s of writes, 1.1 million dead tuples and their vacuum. Readers would see locks and bloat during the batch. The fallback in §1, an asynchronous copy, then moves the bill to readers as lag.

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
- Martin Fowler, "CQRS". <https://martinfowler.com/bliki/CQRS.html>
- Martin Kleppmann and Chris Riccomini, *Designing Data-Intensive Applications*, 2nd ed., O'Reilly: ch. 3 (data models, derived data) and ch. 12 (change data capture, event sourcing).
- IFLA Study Group, *Functional Requirements for Bibliographic Records: Final Report*, K. G. Saur, 1998. <https://repository.ifla.org/handle/20.500.14598/811>
- PostgreSQL 19 documentation, "Using EXPLAIN" (`BUFFERS`, temp blocks) and "Resource Consumption" (`work_mem`, hash spilling). <https://www.postgresql.org/docs/19/using-explain.html>, <https://www.postgresql.org/docs/19/runtime-config-resource.html>
- PostgreSQL 19 documentation, "JSON Types" (jsonb, GIN `jsonb_path_ops`) and "Concurrency Control" (MVCC). <https://www.postgresql.org/docs/19/datatype-json.html>, <https://www.postgresql.org/docs/19/mvcc.html>
- Neon, "PostgreSQL 19: SQL/PGQ Property Graph Queries" (the 2026-09-07 revert). <https://neon.com/postgresql/postgresql-19/sql-pgq-graph-queries>

## Changelog

- **2026-12-31**: §1 says which writes keep `artwork_doc` in step in their own transaction, and which rebuild it right after. The parser v2 reparse had shown the difference.
- **2026-12-26**: Followed by [ADR-002](ADR-002-schema-evolution.md) (schema evolution). This ADR is unchanged.
- **2026-12-26**: first trigger zone widened to cover Neo4j's p95 spread.
- **2026-12-25**: erratum: spill does not explain growth; trigger restated as zones.
- **2026-12-25**: `work_mem` fairness check on the k = 3 spill ([finding](../docs/findings/postgres-q3-depth-explain.md), follow-up). At 64 MB per session no temp blocks are written, and the two-to-three-hop growth stays 9.1–11.8× (same-session control at 4 MB: 10.8×). §3's spill explains none of the measured growth. The p95 moved outside 364–402 ms: the 64 MB runs gave 323.2 and 421.2, and the same-session 4 MB control gave 545.5. **New range for Postgres's three-hop p95: 244–546 ms** across all runs under the protocol (P3 401.6, P4 364.3, the clean-volume verification 243.9, the control 545.5, at 64 MB 323.2 and 421.2). Neo4j was not re-measured and stays 143–161 ms. The decision text is unchanged.
- **2026-12-25**: precision pass. Both thresholds stated as the range across P3 and P4 (Postgres three-hop p95 364–402 ms, Neo4j 143–161 ms; the page 1.4–1.7 ms against 0.3–0.5 ms), with re-measurement on the production machine required. The k ≤ 2 row marked not robust across runs. The per-row cost claim replaced with `EXPLAIN (ANALYZE, BUFFERS)`'s mechanism: index probes per frontier entity and a HashAggregate spill of 597 temp blocks. Risk 11 added (the read-heavy assumption). Sub-10 ms differences given in ms before any ratio in §2 and §6.
- **2026-12-25**: Neo4j made conditional; the same cost test applied to both specialized stores. Decision: Postgres alone (normalized core plus the JSONB read model). The graph projection is added only when three-hop traversals become interactive with a p95 budget below Postgres's measured 364.3 ms (Neo4j: 161.4 ms), or when four or more hops are required. "Postgres + Neo4j" moved to §6 as the conditional alternative. Every number re-measured in one run with `core.artwork_doc` in Postgres's cache (P4); the recursive CTE stays a risk.
- **2026-12-25**: Revised and accepted after the absorption test: the page's read model moved from MongoDB to `core.artwork_doc` in Postgres; SQL/PGQ found absent from Postgres 19.0.
- **2026-12-25**: First draft, from P3 (commit 79d8e82): MongoDB as the page's read model, Neo4j for traversals of depth 3 or more.
