// =====================================================================
// C2. Works that came from the same donor as this one
//     (graph version of q2_same_donor.sql, Q2b)
// Anchor: Great Wave, Havemeyer impression (object 45434, JP1847)
// Party kinds: person, collection (the same DECISION as the SQL)
//
// PREDICTIONS (fill in BEFORE running)
//   pattern elements:     ?
//   works returned:       ?
//   db hits:              ?
//   time (ms):            ?
//
// RESULT
//   works returned (by party):
//   execution time (cold / warm):
//   db hits:
//   what surprised me:
// =====================================================================
MATCH (a:Artwork {source_id: 'met', source_object_id: '45434'})-[:ACQUIRED_FROM]->(p:Party)
WHERE p.party_kind IN ['person', 'collection']      // <- the DECISION
WITH DISTINCT a, p
MATCH (p)<-[:ACQUIRED_FROM]-(b:Artwork)
WHERE b <> a
RETURN p.name AS name, p.party_kind AS party_kind, count(DISTINCT b) AS works
ORDER BY works DESC;
