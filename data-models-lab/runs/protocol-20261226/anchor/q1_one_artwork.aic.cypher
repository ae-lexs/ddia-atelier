// =====================================================================
// C1. Everything about one artwork (graph version of q1_one_artwork.sql)
// Definition: the anchor with its constituents (role on the relationship),
//   terms, acquisition parties and place paths, as one map.
// Anchor: Great Wave, Havemeyer impression (object 111442, JP1847)
//
// PREDICTIONS (fill in BEFORE running)
//   naive rows:                           ?
//   db hits:                              ?
//   time (ms):                            ?
//   hardest part to write:                ?
//
// RESULT
//   naive rows:
//   db hits:
//   execution time (cold / warm):
//   what surprised me:
// =====================================================================

// C1a. Naive: every relationship type in one MATCH. A comma pattern is
// all-or-nothing, so an artwork with no place matches nothing at all.
MATCH (a:Artwork {source_id: 'aic', source_object_id: '111442'}),
      (a)-[:MADE_BY]->(c), (a)-[:TAGGED]->(t), (a)-[:ACQUIRED_FROM]->(p), (a)-[:LOCATED]->(l)
RETURN count(*) AS naive_rows;

// C1a'. Naive, the analogue of SQL's chain of LEFT JOINs: one OPTIONAL MATCH
// per type, so the rows multiply (the Q1a fan-out).
MATCH (a:Artwork {source_id: 'aic', source_object_id: '111442'})
OPTIONAL MATCH (a)-[:MADE_BY]->(c)
OPTIONAL MATCH (a)-[:TAGGED]->(t)
OPTIONAL MATCH (a)-[:ACQUIRED_FROM]->(p)
OPTIONAL MATCH (a)-[:LOCATED]->(l)
RETURN count(*) AS naive_rows;

// C1b. One map, one collect() per relationship type
MATCH (a:Artwork {source_id: 'aic', source_object_id: '111442'})
CALL (a) {
  OPTIONAL MATCH (a)-[r:MADE_BY]->(c:Constituent)
  WITH r, c ORDER BY r.order
  RETURN collect(CASE WHEN c IS NOT NULL THEN {name: c.display_name, role: r.role, qualifier: r.qualifier,
           nationality: c.nationality, born: c.birth_year, died: c.death_year,
           identity_basis: c.identity_basis} END) AS constituents
}
CALL (a) {
  OPTIONAL MATCH (a)-[r:TAGGED]->(t:Term)
  WITH r, t ORDER BY r.kind, t.label
  RETURN collect(CASE WHEN t IS NOT NULL THEN {label: t.label, kind: r.kind, aat: t.aat_uri} END) AS terms
}
CALL (a) {
  OPTIONAL MATCH (a)-[r:ACQUIRED_FROM]->(p:Party)
  WITH r, p ORDER BY r.seq
  RETURN collect(CASE WHEN p IS NOT NULL THEN {seq: r.seq, party: p.name, party_kind: p.party_kind,
           mode: r.mode, year: r.year} END) AS acquisition
}
CALL (a) {
  OPTIONAL MATCH path = (a)-[r:LOCATED]->(:Place)-[:WITHIN*0..]->(root:Place)
  WHERE NOT (root)-[:WITHIN]->()
  RETURN collect(CASE WHEN path IS NOT NULL THEN {relation: r.relation, path: [n IN nodes(path)[1..] | n.name]} END) AS places
}
RETURN {artwork: properties(a), constituents: constituents, terms: terms, acquisition: acquisition, places: places} AS document;
