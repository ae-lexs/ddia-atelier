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

    A -->|"MADE_BY<br/>role, qualifier, order"| C
    A -->|"MADE_BY"| N
    A -->|"ACQUIRED_FROM<br/>seq, mode, year"| P
    A -->|"LOCATED<br/>relation"| L
    L -->|"WITHIN"| L
    A -->|"TAGGED<br/>kind"| T
```

How to read the diagram: boxes are node labels with their properties. Arrows are relationship types with their properties. The `WITHIN` self-loop is the place hierarchy, the same structure as `place.parent_place_id` in Postgres. Here it is traversed natively, with `-[:WITHIN*0..]->` instead of `WITH RECURSIVE`.

## 3. Decisions, by move

| Element | Decision | Move | Consequence to measure |
|---|---|---|---|
| artwork, constituent, party, place, term | nodes, one label each | 1 | node counts must equal the `core` row counts |
| artwork → constituent | `MADE_BY` with `role`, `qualifier`, `order` on the relationship | 2, 4 | Q1 without a link table; a rename touches 1 node |
| artwork → party | `ACQUIRED_FROM` with `seq`, `mode`, `year` | 2, 4 | Q2 as one pattern |
| artwork → place | `LOCATED` with `relation`, plus `WITHIN` between places | 3 | "within Japan" with no recursion code |
| artwork → term (subject and classification) | `TAGGED` with `kind` | 3 | — |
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

**Predictions to write in the PREDICTIONS blocks before running:**
- Q3 two hops: **2 to 5 times faster than Postgres's local frontier (25.7 ms)**, not orders of magnitude. The cost is still the sum of degrees at the frontier. Index-free adjacency removes the per-edge index lookup, not the edges.
- Depth sweep (k = 1, 2, 3): the graph's advantage should **grow with depth**, because each extra hop is one more pattern element in Cypher, but another pair of CTEs and indexes in SQL.

## 5. Measured results

Protocol (BRIEF-04 §3, the same for all three stores): restart the database container, 1 cold run, then 10 warm runs; warm median / p95 in ms, server-side time unless marked. Full tables, cold and max included: [`queries/RESULTS-all.md`](../queries/RESULTS-all.md) (`make results-all`). Neo4j time is the server's `result_available_after + result_consumed_after` for a `PROFILE` run (whole milliseconds); work is db hits summed over the profile tree. Load, counts, size and c6 are in [`GRAPH.md`](../GRAPH.md).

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

Counts agree across the three stores: 43 of 43 checks in `queries/RESULTS-all.md` (Q2 2,285 and 2,209; Q3 2,689 and 18,739, k = 3 154,197; Q4 91,589, 1,933, 71 and 96; Q5 0).

**Reading the table:**

- **Q3 is the graph's question.** The declarative pattern is the fastest Q3 in any store (15 ms warm), against 2,829 ms for SQL's declarative edge view and 25.5 ms for its hand-planned frontier. At k = 3 the gap is 93 against 343 ms.
- **Whole-collection aggregates (Q4, Q5) are not.** Postgres is faster on Q4 (302 against 454 ms); Neo4j reads a property per node, 4.7 million db hits.
- **Cold runs cost Neo4j 0.4–2.1 s on every query**, including the point read: after a restart the page cache is empty and each query is planned for the first time.
- **The rename touches 1 node, like the 1 row in Postgres, against 2,210 documents in Mongo.** Most of Neo4j's 33,724 db hits find the party by name, which no index covers.

## 6. Revisions

- **`:Anonymous` is set at import, not after it.** The diagram has no `is_anonymous` property to set the label from, so the loader reads `core.constituent.is_anonymous` and writes the label in the CSV's `:LABEL` column.
- **Loaded with `neo4j-admin database import full`**, as recommended; it needed no fallback (`GRAPH.md`).
- **c1's "naive" single MATCH returns 0 rows, not the duplicated rows SQL's join chain gives.** A comma pattern needs every part to match, and the anchor has no place. The SQL analogue is one `OPTIONAL MATCH` per relationship type, which gives SQL's 6 rows. Both are in `c1_one_artwork.cypher`.
- **c5 names a relationship type, `OWNED_BY`, that the model doesn't have.** Provenance is phase 2; the query is a placeholder and returns 0 rows, matching Q5.
- **`Party.name` has no index.** The brief's indexes don't include it, so c6 finds the party with a label scan (17,932 nodes). Not added: the index set is the brief's.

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
