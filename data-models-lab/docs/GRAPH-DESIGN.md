# Graph model v1: method, decisions, sources

Design of the Neo4j store (a property graph). It follows the shared skeleton described in `docs/README.md`, and is read alongside `RELATIONAL-DESIGN.md` and `DOCUMENT-DESIGN.md`. Sections 5 and 6 are filled in after the graph phase runs.

## 1. Method: seven moves, in order (0–6)

Relational design starts from entities and dependencies. Document design starts from access patterns and aggregates. Graph design starts from **the questions written as paths**. The model is whatever makes those paths short, specific and cheap to walk.

**0. Write each question as a path pattern before modeling anything.** Write the five questions in Cypher-like notation on paper. Whatever appears as a node or an arrow in those patterns is a candidate for the model. This is query-driven modeling.
- Q1: `(a:Artwork)-[*1]-(x)`, the artwork and its neighbors.
- Q2: `(a)-[:ACQUIRED_FROM]->(p:Party)<-[:ACQUIRED_FROM]-(b)`
- Q3: the Q2 pattern, through a party *or* a constituent, repeated twice.
- Q4: a grouping over a property. It isn't a path.
- Q5: an ordered chain of ownership (phase 2).

**1. Nouns with identity become nodes; verbs become relationships.** Artworks, constituents, parties, places and terms are things with identity that questions walk *through*, so they become nodes. "Made by", "acquired from", "located in", "tagged with" and "within" become relationships.

**2. Put each attribute where its determinant is.** This is the functional-dependency rule from the relational design, applied to a graph. An attribute of one thing is a node property. An attribute of the pair is a **relationship property**: `role`, `qualifier` and `order` on `MADE_BY`, and `seq`, `mode` and `year` on `ACQUIRED_FROM`. Property graphs are the only one of the three models where a link is a first-class record without an extra table or a copied sub-document.

**3. Node or property? Promote a value to a node only if a question walks through it.** A traversal can only pass through nodes. Place is walked (within Japan, and the hierarchy), so it becomes a node. Terms are shared across artworks, so they become nodes. Period, culture and department are only grouped on (Q4) or displayed, so they stay properties. Promoting them now would be designing for questions we don't have.

**4. Use specific relationship types, with a meaningful direction.** Use `MADE_BY`, not a generic `LINKED`. The engine stores and filters relationships by type, so a pattern on `:MADE_BY` never touches tags. Direction encodes meaning: artwork → constituent, place → parent. Queries can still walk both ways at no extra cost.

**5. Name the super-nodes and decide how traversals treat them.** In a graph, a node's degree is its cost. Anonymous constituents ("Unknown" is on 4,787 works) and large parties (Havemeyer: 2,285) are dense nodes. Anonymous constituents get an extra `:Anonymous` label, so a traversal can exclude them by label instead of by property filter. Large parties are kept, because they are the question.

**6. Decide where the schema lives.** A property graph needs no schema, so any node can link to any node. The only database-enforced structure in Neo4j Community is uniqueness constraints, plus indexes. Property existence and type constraints require Enterprise Edition. So this model enforces identity (unique keys per label), and everything else lives in the loader, which is the same position as Mongo without a validator.

## 2. Diagram

```mermaid
flowchart LR
    A[":Artwork<br/>artwork_id (unique)<br/>source_id, source_object_id<br/>title_display, title_original<br/>date_display, begin_year, end_year<br/>classification, culture, period<br/>department, credit_line"]
    C[":Constituent<br/>constituent_id (unique)<br/>display_name, nationality<br/>birth_year, death_year<br/>identity_basis, ulan_uri"]
    N[":Constituent:Anonymous<br/>(same properties)"]
    P[":Party<br/>party_id (unique)<br/>name, party_kind"]
    L[":Place<br/>place_id (unique)<br/>name, place_type"]
    T[":Term<br/>term_id (unique)<br/>label, aat_uri"]
    E[":OwnershipEvent<br/>event_id (unique)<br/>seq, owner_text<br/>start_year, end_year"]

    A -->|"MADE_BY<br/>role, qualifier, order"| C
    A -->|"MADE_BY"| N
    A -->|"ACQUIRED_FROM<br/>seq, mode, year"| P
    A -->|"LOCATED<br/>relation"| L
    L -->|"WITHIN"| L
    A -->|"TAGGED<br/>kind"| T
    E -->|"OF"| A
    E -->|"BY<br/>(when resolved)"| P
    E -->|"NEXT"| E
```

How to read the diagram: boxes are node labels with their properties. Arrows are relationship types with their properties. The `WITHIN` self-loop is the place hierarchy, the same structure as `place.parent_place_id` in Postgres. Here it is traversed natively, with `-[:WITHIN*0..]->` instead of `WITH RECURSIVE`.

## 3. Decisions, by move

| Element | Decision | Move | Consequence to measure |
|---|---|---|---|
| artwork, constituent, party, place, term | nodes, one label each | 1 | node counts must equal the `core` row counts |
| artwork → constituent | `MADE_BY` with `role`, `qualifier`, `order` on the relationship | 2, 4 | Q1 without a link table; a rename touches 1 node |
| artwork → party | `ACQUIRED_FROM` with `seq`, `mode`, `year` | 2, 4 | Q2 as one pattern |
| artwork → place | `LOCATED` with `relation`, plus `WITHIN` between places | 3 | "within Japan" with no recursion code |
| artwork → term | `TAGGED` with `kind`: subject and classification, and from Chicago also style, material and technique (brief 05b, D4) | 3 | — |
| provenance (brief 05b, D7) | each ownership event a node: `(:OwnershipEvent {seq, owner_text, start_year, end_year})-[:OF]->(:Artwork)`, `-[:BY]->(:Party)` when the owner resolved, `-[:NEXT]->` between consecutive events; `event_id` (artwork id and seq) is the import key | 2, 4 | Q5 walks the chain; an unresolved owner keeps its text and has no `BY` |
| a source's extra fields (brief 05b, D6) | `:Artwork` properties, one per key, all strings; a nested value is its JSON text | 3 | no store change; types and names unchecked |
| period, culture, department | properties on `:Artwork` | 3 | Q4 is a property scan, expected to be the graph's weakest question |
| title | `title_display` plus `title_original` (split as in Mongo, after the loader fix) | 2 | — |
| anonymous constituents | extra label `:Anonymous` | 5 | Q3 excludes them with `NOT x:Anonymous` |
| `parties.constituent_key` (null everywhere) | dropped; no `SAME_AS` relationship | 1 | — |
| identity | `UNIQUE` constraint on each label's key | 6 | the Havemeyer duplicate would still be accepted: uniqueness is on the ID, not on the name |
| everything else | not enforced | 6 | the schema lives in the loader |

## 4. What the model makes easy, hard, and invisible (predicted, before measuring)

**Predicted easy:**
- **Q3 as a pattern.** Two hops through either relationship type, in a few lines, with no hand-planned frontier.
- **"Within Japan" and other walks up the place hierarchy:** `-[:WITHIN*0..]->`.
- **Renames touch one node.** Like Postgres, unlike Mongo.

**Predicted hard:**
- **Q4.** Grouping on a property means scanning every `:Artwork` node, with no columnar advantage.
- **Q1's output shape.** Cypher returns rows, so building one document needs `collect()` per relationship type. That's the same fan-out trap as SQL's naive join, if done wrong.

**Predicted invisible:**
- **Cardinality.** Nothing stops an artwork from having 149 `MADE_BY` relationships, or none. The model has no 1:1 or 1:N; everything is N:M.
- **Duplicate entities,** since uniqueness is only on the ID.

**Predictions, written here before running:**
- Q3 two hops: **2 to 5 times faster than Postgres's local frontier (25.7 ms)**, not orders of magnitude. The cost is still the sum of degrees at the frontier. Index-free adjacency removes the per-edge index lookup, not the edges.
- Depth sweep (k = 1, 2, 3): the graph's advantage should **grow with depth**, because each extra hop is one more pattern element in Cypher, but another pair of CTEs and indexes in SQL.

## 5. Measured results

Protocol (the same for all three stores): restart the database container, then 1 cold run and 10 warm runs. Times are client wall time in one Python harness, with no instrumentation (plain SQL, plain find / aggregate / update, Cypher without PROFILE), around sending the query and reading every row; writes include their commit. Work comes from a separate profiling run. Every store runs in a 3 GiB container with a 1 GiB database cache. Cells are warm median / p95 ms. Full tables, cold and max included: [`reports/RESULTS-all.md`](../reports/RESULTS-all.md) (`make results-all`). Load, counts, size and c6 are in [`reports/PROJECTION-neo4j.md`](../reports/PROJECTION-neo4j.md).

| Question | Postgres ms | Mongo ms | Neo4j ms | Neo4j cold ms | Neo4j db hits | Lines (SQL / JS / Cypher) |
|---|---|---|---|---|---|---|
| Q1, one artwork | 1.7 / 2.6 | 0.1 / 0.3 | 3.4 / 9.0 | 597 | 65 | 55 / 2 / 25 |
| Q2, same donor | 4.1 / 5.4 | 8.0 / 8.8 | 6.9 / 15.3 | 601 | 9,003 | 18 / 13 / 7 |
| Q3, declarative | 2,065.0 / 2,163.7 | 123.8 / 166.7 | 51.1 / 72.3 | 1,474 | 109,220 | 36 / 29 / 15 |
| Q3, hand-planned | 22.8 / 28.1 | 48.0 / 86.4 (end to end) | (same pattern) | | | 45 / 20 / 15 |
| Q3, depth k = 1..3 | 250.2 / 364.3 | not written | 118.0 / 161.4 | 2,006 | 1,000,945 | 62 / – / 24 |
| Q4, per period | 267.2 / 303.5 | 1,388.4 / 1,997.2 | 528.6 / 915.2 | 2,213 | 4,719,015 | 24 / 17 / 14 |
| Q5, provenance | 163.4 / 241.2 | 330.5 / 397.7 | 140.2 / 254.9 | 2,490 | 2,016,057 | 12 / 6 / 6 |
| Rename a party | 0.5 / 5.9 | 16.2 / 20.0 | 4.7 / 7.9 | 654 | 4 | 1 / 6 / 3 |
| Merge, keeping the larger party | 1.8 / 2.8 | 16.5 / 29.6 | 7.4 / 11.2 | 364 | 24 | 3 / 9 / 10 |

**New works at each depth** (Postgres and Neo4j agree): k = 1 2,689; k = 2 18,739; **k = 3 154,197**. Three hops from one artwork reach 175,625 works, 35 % of the collection.

Counts agree across the three stores: 49 of 49 checks in `reports/RESULTS-all.md`.

**Reading the table:**

- **The crossover is between two and three hops.** At two hops the hand-planned SQL frontier is faster than the Cypher pattern (22.8 against 51.1 ms; the previous run had them level, 19.4 against 20.3), but the SQL is 45 lines that spell out the plan and the pattern is 15. At three hops the pattern is 2.1 times faster (118.0 against 250.2 ms; p95 161.4 against 364.3). Both stores do about 9 times more work for the third hop (Postgres rows 47,103 to 435,851; Neo4j db hits 109,220 to 1,000,945); Postgres's time grows 11.0 times, Neo4j's 2.3 times. The two-hop number is the less stable of the two: Neo4j's moved 2.5 times between runs with nothing changed in Neo4j, its three-hop number 1.3 times.
- **Declaratively, the graph wins from the first hop.** SQL's edge view takes 2,065 ms for two hops, 40 times the pattern.
- **Whole-collection aggregates are not the graph's.** Postgres is 2.0 times faster on Q4 (267 against 529 ms). Q5 is not a comparison: in Neo4j it checks a relationship type that doesn't exist (§6).
- **Cold runs cost Neo4j 0.4–2.5 s on every query**, the point read included, and the cold three-hop sweep (2,006 ms) is slower than Postgres's (1,494 ms). The traversal advantage is a warm one.
- **Writes go to Postgres.** The rename is 1 node in Neo4j, as it is 1 row in Postgres, but takes 4.7 against 0.5 ms; the merge 7.4 against 1.8 ms.

## 6. Revisions

- **`:Anonymous` is set at import, not after it.** The diagram has no `is_anonymous` property to set the label from, so the loader reads `core.constituent.is_anonymous` and writes the label in the CSV's `:LABEL` column.
- **Loaded with `neo4j-admin database import full`**, as recommended; it needed no fallback (`reports/PROJECTION-neo4j.md`).
- **The naive single MATCH drops the artwork.** c1's naive version, every relationship type in one `MATCH`, returns 0 rows: a comma pattern is all-or-nothing, and the anchor has no place, so the artwork disappears from the result rather than being multiplied as in SQL's join chain. The SQL analogue is one `OPTIONAL MATCH` per relationship type, which gives SQL's 6 rows. Both are in `q1_one_artwork.cypher`.
- **Provenance designed (brief 05b, D7), superseding the next bullet.** Ownership events are nodes, because Q5 walks the chain: an event carries `seq`, the owner's text and its years; `OF` ties it to its artwork, `BY` to a party when the owner resolved, `NEXT` to the following event. `q5_provenance.cypher` reads `OF` and `BY`; the `OWNED_BY` placeholder is gone.
- **Chicago's extra fields are properties (brief 05b, D6).** Neo4j accepted them with no schema change. A property can't hold a map, and the bulk importer's header names every column, so the projection writes one text property per key, a nested value as JSON. Nothing checks the names or the types.
- **Provenance is undesigned.** The model has no provenance relationship; it is phase 2. `OWNED_BY` in `q5_provenance.cypher` is a placeholder for it, a type that doesn't exist in the database, so c5 returns 0 rows, matching Q5, and Neo4j warns that the type is unknown.
- **Fairness fix: an index on `:Party(name)`.** Postgres finds a party by name through its `UNIQUE (name, party_kind)` index; the brief's Neo4j indexes had none on the name, so c6 scanned all 17,932 `:Party` nodes (33,724 db hits) to find one. With the index the rename costs 4 db hits. It is an index, not a uniqueness constraint.
- **Equal memory budget.** Every store now runs in a 3 GiB container with a 1 GiB database cache: Neo4j's page cache went from 512 MiB, smaller than its 540 MiB store, to 1 GiB, and its heap is fixed at 1 GiB initial and max. Postgres also uses the OS page cache inside its limit, a difference the budget bounds but doesn't remove.
- **Timing split from profiling.** The first protocol run timed each store with its own instrument (EXPLAIN ANALYZE, explain, PROFILE). Times now come from uninstrumented runs in one client harness, and work from a separate profiling run.

**Superseded: instrumented protocol (commit 40feea3).** The first run of the shared protocol timed each store with its own server-side instrument (EXPLAIN ANALYZE, explain executionTimeMillis, PROFILE), so timing and profiling were the same run and the instruments differed by store. Replaced by the uninstrumented client-side timing in §5:

| Question | Postgres ms | Mongo ms | Neo4j ms | Neo4j cold ms | Neo4j db hits | Lines (SQL / JS / Cypher) |
|---|---|---|---|---|---|---|
| Q1, one artwork | 0.2 / 0.3 | 0 / 0 | 3.5 / 7.8 | 408 | 65 | 55 / 2 / 25 |
| Q2, same donor | 3.4 / 3.9 | 8.0 / 8.0 | 5.5 / 20.6 | 810 | 9,003 | 18 / 13 / 7 |
| Q3, declarative | 2,829.1 / 3,020.6 | 112.5 / 160.6 | 15.0 / 26.3 | 1,068 | 109,220 | 36 / 29 / 15 |
| Q3, hand-planned | 25.5 / 28.9 | 69.2 / 106.3 (client wall) | (same pattern) | | | 45 / 20 / 15 |
| Q3, depth k = 1..3 | 342.7 / 406.2 | not written | 93.0 / 120.1 | 1,303 | 1,000,945 | 62 / – / 24 |
| Q4, per period | 302.0 / 343.1 | 1,479.0 / 2,480.3 | 453.5 / 561.1 | 2,127 | 4,719,015 | 24 / 17 / 14 |
| Q5, provenance | 184.1 / 221.6 | 415.0 / 639.6 | 92.0 / 105.5 | 888 | 2,016,057 | 12 / 6 / 6 |
| Rename a party | 0.1 / 0.2 | 16.4 / 19.9 (client wall) | 5.0 / 9.1 | 475 | 33,724 | 1 / 6 / 3 |
| Merge, keeping the larger party | 1.6 / 1.8 | 17.7 / 21.4 (client wall) | 9.0 / 13.6 | 364 | 67,465 | 3 / 9 / 10 |

**Superseded: uniform harness, unequal memory (commit 790f6b0's run).** Timed as in §5, but with each store's default cache (Postgres `shared_buffers` 128 MB, Mongo 3.4 GiB, Neo4j 512 MiB, no container limits), without the Q4 indexes in Postgres, and with m3b timed as round trips only. Replaced by the equal memory budget in §5:

| Question | Postgres ms | Mongo ms | Neo4j ms | Neo4j cold ms | Neo4j db hits | Lines (SQL / JS / Cypher) |
|---|---|---|---|---|---|---|
| Q1, one artwork | 1.2 / 1.5 | 0.2 / 2.1 | 4.2 / 10.9 | 470 | 65 | 55 / 2 / 25 |
| Q2, same donor | 3.4 / 3.5 | 10.3 / 11.5 | 8.0 / 16.0 | 643 | 9,003 | 18 / 13 / 7 |
| Q3, declarative | 2,308.5 / 2,506.3 | 146.4 / 220.0 | 36.0 / 44.4 | 973 | 109,220 | 36 / 29 / 15 |
| Q3, hand-planned | 24.8 / 32.6 | 48.1 / 67.8 | (same pattern) | | | 45 / 20 / 15 |
| Q3, depth k = 1..3 | 313.9 / 412.6 | not written | 103.4 / 132.5 | 1,477 | 1,000,945 | 62 / – / 24 |
| Q4, per period | 297.6 / 384.7 | 1,319.4 / 1,597.4 | 483.6 / 508.6 | 2,043 | 4,719,015 | 24 / 17 / 14 |
| Q5, provenance | 142.3 / 183.4 | 350.7 / 399.0 | 109.8 / 127.6 | 1,369 | 2,016,057 | 12 / 6 / 6 |
| Rename a party | 1.2 / 4.2 | 21.5 / 26.6 | 5.2 / 8.0 | 443 | 4 | 1 / 6 / 3 |
| Merge, keeping the larger party | 7.0 / 10.7 | 21.1 / 26.8 | 6.3 / 10.5 | 331 | 25 | 3 / 9 / 10 |

**Superseded: equal budget, before the JSONB read model (commit 79d8e82's run).** Timed as in §5, under the same budget, but before migration 005 put `core.artwork_doc` (753 MB) in Postgres's 1 GiB cache. The stores the table didn't touch moved too between the two runs (Neo4j's two-hop pattern 20.3 → 51.1 ms), so the difference between the two runs is mostly run-to-run variance on this machine, not the table; the cause is not isolated.

| Question | Postgres ms | Mongo ms | Neo4j ms | Neo4j cold ms | Neo4j db hits | Lines (SQL / JS / Cypher) |
|---|---|---|---|---|---|---|
| Q1, one artwork | 3.1 / 5.2 | 0.4 / 0.5 | 3.4 / 9.9 | 435 | 65 | 55 / 2 / 25 |
| Q2, same donor | 3.5 / 5.0 | 5.6 / 7.7 | 8.3 / 12.2 | 610 | 9,003 | 18 / 13 / 7 |
| Q3, declarative | 1,912.9 / 2,296.2 | 115.3 / 132.3 | 20.3 / 27.4 | 821 | 109,220 | 36 / 29 / 15 |
| Q3, hand-planned | 19.4 / 21.3 | 37.8 / 48.5 (end to end) | (same pattern) | | | 45 / 20 / 15 |
| Q3, depth k = 1..3 | 239.0 / 401.6 | not written | 89.5 / 142.6 | 2,032 | 1,000,945 | 62 / – / 24 |
| Q4, per period | 273.5 / 307.3 | 1,356.8 / 1,637.0 | 439.4 / 497.2 | 2,383 | 4,719,015 | 24 / 17 / 14 |
| Q5, provenance | 163.3 / 183.2 | 294.1 / 364.8 | 122.0 / 176.5 | 1,202 | 2,016,057 | 12 / 6 / 6 |
| Rename a party | 0.7 / 11.1 | 17.2 / 19.5 | 7.1 / 14.3 | 610 | 4 | 1 / 6 / 3 |
| Merge, keeping the larger party | 1.1 / 1.8 | 19.2 / 24.9 | 10.2 / 24.1 | 309 | 24 | 3 / 9 / 10 |

## 7. Sources, by move

**Moves 0 and 1: query-driven modeling, nodes and relationships**
- Ian Robinson, Jim Webber and Emil Eifrem, *Graph Databases*, 2nd ed. (O'Reilly, 2015), ch. 3, "Data Modeling with Graphs," and ch. 4, "Building a Graph Database Application" (modeling guidelines and pitfalls). The primary source for this method.
- DDIA 2nd ed., ch. 3, "Property Graphs" and "The Cypher Query Language," including Figure 3-6, the heterogeneous location hierarchy.

**Move 2: properties on relationships**
- Nadime Francis et al., "Cypher: An Evolving Query Language for Property Graphs," SIGMOD 2018 (DDIA ref 40). The formal property graph model, with typed relationships that carry properties.

**Moves 3 and 4: node versus property, typed and directed relationships**
- Robinson, Webber and Eifrem, ch. 3, on fine-grained versus generic relationships, and when to promote a value to a node.
- Alin Deutsch et al., "Graph Pattern Matching in GQL and SQL/PGQ," SIGMOD 2022 (DDIA ref 47). How the same patterns are being standardized in ISO GQL and inside SQL itself.

**Move 5: dense nodes and traversal cost**
- Maciej Besta et al., "Demystifying Graph Databases," arXiv:1910.09017 (DDIA ref 38). A taxonomy of storage designs, including index-free adjacency versus index-based edge lookup, which is the basis for the "2 to 5 times, not orders of magnitude" prediction.
- Nathan Bronson et al., "TAO: Facebook's Distributed Data Store for the Social Graph," USENIX ATC 2013 (DDIA ref 35). The counterpoint: a deliberately narrow one-hop API, *because* of dense nodes and the cost of deep traversals.

**Move 6: where the schema lives**
- Neo4j Operations and Cypher manuals, "Constraints." Uniqueness constraints are available in Community Edition; property existence, property type and node key constraints are Enterprise only.
- Martin Fowler, "Schemaless Data Structures" (2013), DDIA ref 19. The same question as in the other two docs.

## Changelog

- **2026-12-26**: Section added; results links now point to `reports/`; the predictions line no longer asks for PREDICTIONS blocks.
