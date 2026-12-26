// =====================================================================
// C5. The chain of owners of one artwork (provenance)
//     (graph version of q5_provenance.sql)
// PHASE 2: the Met has no provenance field and core.provenance_event is
// empty. GRAPH-DESIGN.md has no provenance relationship yet (Q5 is "an
// ordered chain of ownership (phase 2)"), so OWNED_BY below is a
// placeholder name, not a design decision: no relationship of that type
// exists, and the counts are 0. In phase 2, switch the anchor to a
// Chicago work.
// Anchor: Great Wave, Havemeyer impression (object 45434, JP1847)
//
// PREDICTIONS (fill in BEFORE running, for phase 2)
//   pattern elements:                       ?
//   chain length for a typical painting:    ?
//   % of owners resolved to a party:        ?
//
// RESULT
//   Met (today):
//   Chicago (phase 2):
//   what surprised me:
// =====================================================================

// C5a. Provenance chain of the anchor, in order
MATCH (a:Artwork {source_id: 'met', source_object_id: '45434'})-[r:OWNED_BY]->(p:Party)
RETURN r.seq AS seq, r.start_year AS start_year, r.end_year AS end_year, p.name AS owner
ORDER BY seq;

// C5b. How much provenance exists at all, per source?
MATCH (a:Artwork)
RETURN a.source_id AS source_id, count(CASE WHEN EXISTS { (a)-[:OWNED_BY]->() } THEN 1 END) AS works_with_provenance
ORDER BY source_id;
