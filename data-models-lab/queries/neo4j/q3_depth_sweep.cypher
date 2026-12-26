// =====================================================================
// C3 depth sweep. New works reached at k = 1, 2, 3 hops from the anchor,
//   through the same edges as q3_two_hops.cypher. Companion:
//   queries/postgres/q3_depth_sweep.sql. k = 1 and k = 2 must equal 2,689 and
//   18,739; k = 3 must equal the SQL.
// Anchor: Great Wave, Havemeyer impression (object 45434, JP1847)
//
// PREDICTIONS (fill in BEFORE running)
//   new works at k = 3:                          ?
//   time at k = 3 vs SQL:                        ?
//   does the graph's advantage grow with k?      yes / no
//
// RESULT
//   new works at k = 1 / 2 / 3:
//   execution time (cold / warm):
//   db hits:
//   what surprised me:
// =====================================================================
MATCH (a:Artwork {source_id: 'met', source_object_id: '45434'})
WITH a, [a] AS r0
UNWIND r0 AS w
MATCH (w)-[:MADE_BY|ACQUIRED_FROM]->(e)
WHERE (e:Constituent AND NOT e:Anonymous) OR (e:Party AND e.party_kind IN ['person', 'collection'])
WITH a, collect(DISTINCT e) AS es
UNWIND es AS e
MATCH (e)<-[:MADE_BY|ACQUIRED_FROM]-(x:Artwork)
WITH a, collect(DISTINCT x) AS r1
UNWIND r1 AS w
MATCH (w)-[:MADE_BY|ACQUIRED_FROM]->(e)
WHERE (e:Constituent AND NOT e:Anonymous) OR (e:Party AND e.party_kind IN ['person', 'collection'])
WITH a, r1, collect(DISTINCT e) AS es
UNWIND es AS e
MATCH (e)<-[:MADE_BY|ACQUIRED_FROM]-(x:Artwork)
WITH a, r1, collect(DISTINCT x) AS r2
UNWIND r2 AS w
MATCH (w)-[:MADE_BY|ACQUIRED_FROM]->(e)
WHERE (e:Constituent AND NOT e:Anonymous) OR (e:Party AND e.party_kind IN ['person', 'collection'])
WITH a, r1, r2, collect(DISTINCT e) AS es
UNWIND es AS e
MATCH (e)<-[:MADE_BY|ACQUIRED_FROM]-(x:Artwork)
WITH r1, r2, count(DISTINCT x) AS reached3
RETURN size(r1) - 1 AS k1_new_works, size(r2) - size(r1) AS k2_new_works, reached3 - size(r2) AS k3_new_works;
