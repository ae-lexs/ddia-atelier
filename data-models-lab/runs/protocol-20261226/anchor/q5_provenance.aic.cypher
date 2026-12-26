// =====================================================================
// C5. The chain of owners of one artwork (provenance)
//     (graph version of q5_provenance.sql)
// PHASE 2 (brief 05b, D7): an ownership event is a node,
// (:OwnershipEvent)-[:OF]->(:Artwork), -[:BY]->(:Party) when resolved,
// -[:NEXT]-> to the next event (GRAPH-DESIGN.md). This replaced the
// OWNED_BY placeholder. The Met has no provenance, so its counts stay 0;
// the Chicago anchor is a harness substitution (reports/EVOLUTION-LEDGER.md).
// Anchor: Great Wave, Havemeyer impression (object 111442, JP1847)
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
MATCH (a:Artwork {source_id: 'aic', source_object_id: '111442'})<-[:OF]-(e:OwnershipEvent)
OPTIONAL MATCH (e)-[:BY]->(p:Party)
RETURN e.seq AS seq, e.start_year AS start_year, e.end_year AS end_year, p.name AS owner
ORDER BY seq;

// C5b. How much provenance exists at all, per source?
MATCH (a:Artwork)
RETURN a.source_id AS source_id, count(CASE WHEN EXISTS { (a)<-[:OF]-(:OwnershipEvent) } THEN 1 END) AS works_with_provenance
ORDER BY source_id;
