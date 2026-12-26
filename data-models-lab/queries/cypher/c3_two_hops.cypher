// =====================================================================
// C3. Works connected to this one within two hops, through a shared artist
//     (MADE_BY) or a shared donor (ACQUIRED_FROM): the same counts as
//     q3_two_hops_local.sql (hop 1 = 2,689, hop 2 = 18,739).
// Anchor: Great Wave, Havemeyer impression (object 45434, JP1847)
// Edges: constituents that are not :Anonymous; parties of kind person or
//   collection (funds excluded).
//
// Each hop collects the distinct entities of the frontier, then the works
// that share them. A frontier contains the works it came from (each was
// reached through one of its own edges), so the new works at a hop are the
// size difference of two consecutive frontiers.
//
// PREDICTIONS (fill in BEFORE running)
//   time vs Postgres local frontier (25.7 ms):   ?
//   db hits:                                     ?
//   counts identical to SQL?                     yes / no
//
// RESULT
//   hop1 / hop2 counts:
//   execution time (cold / warm):
//   db hits:
//   what surprised me (and: who plans the traversal here?):
// =====================================================================
MATCH (a:Artwork {source_id: 'met', source_object_id: '45434'})
MATCH (a)-[:MADE_BY|ACQUIRED_FROM]->(e0)
WHERE (e0:Constituent AND NOT e0:Anonymous) OR (e0:Party AND e0.party_kind IN ['person', 'collection'])
WITH a, collect(DISTINCT e0) AS entities0
UNWIND entities0 AS e0
MATCH (e0)<-[:MADE_BY|ACQUIRED_FROM]-(h1:Artwork)
WITH a, collect(DISTINCT h1) AS hop1
UNWIND hop1 AS h1
MATCH (h1)-[:MADE_BY|ACQUIRED_FROM]->(e1)
WHERE (e1:Constituent AND NOT e1:Anonymous) OR (e1:Party AND e1.party_kind IN ['person', 'collection'])
WITH a, hop1, collect(DISTINCT e1) AS entities1
UNWIND entities1 AS e1
MATCH (e1)<-[:MADE_BY|ACQUIRED_FROM]-(h2:Artwork)
WITH a, hop1, entities1, count(DISTINCT h2) AS reached2
RETURN size(hop1) - 1 AS hop1_works, reached2 - size(hop1) AS hop2_new_works, size(entities1) AS hop1_entities;
