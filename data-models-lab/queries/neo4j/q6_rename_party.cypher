// =====================================================================
// C6. One fact changed (graph version of q6_rename_party.sql and q6_rename_party.js).
//   Every change is reverted.
//   (a) Attribute change: rename "Mrs. H. O. Havemeyer" to
//       "Louisine Waldron Havemeyer": one node.
//   (b) Identity merge, as m6 (b): "Louisine W. Havemeyer" (1 work) merged
//       into "Mrs. H. O. Havemeyer" (2,210 works). The larger party's node
//       survives and is renamed "Louisine W. Havemeyer"; the smaller one's
//       ACQUIRED_FROM relationship is moved to it, and the smaller node is
//       removed. One statement, so one transaction. A relationship's end
//       node can't be changed, so moving one means creating a copy and
//       removing the original; the copy carries the removed party's id in
//       m6_moved_from, kept to revert it (the role the temporary tables play
//       in the SQL).
//
// PREDICTIONS (fill in BEFORE running)
//   (a) nodes changed, time (ms):                    ?
//   (b) nodes / relationships changed, time (ms):    ?
//
// RESULT
//   (a) nodes changed, time (cold / warm):
//   (b) nodes / relationships changed, time (cold / warm):
//   what surprised me:
// =====================================================================

// (a) attribute change, then back
MATCH (p:Party {name: 'Mrs. H. O. Havemeyer', party_kind: 'person'})
SET p.name = 'Louisine Waldron Havemeyer'
RETURN count(p) AS nodes_renamed;
MATCH (p:Party {name: 'Louisine Waldron Havemeyer', party_kind: 'person'})
SET p.name = 'Mrs. H. O. Havemeyer'
RETURN count(p) AS nodes_renamed;

// (b) merge into the larger party
MATCH (big:Party {name: 'Mrs. H. O. Havemeyer', party_kind: 'person'}),
      (small:Party {name: 'Louisine W. Havemeyer', party_kind: 'person'})
MATCH (w:Artwork)-[r:ACQUIRED_FROM]->(small)
CREATE (w)-[moved:ACQUIRED_FROM]->(big)
SET moved = properties(r), moved.m6_moved_from = small.party_id
DELETE r
WITH big, small, count(moved) AS relationships_moved
DELETE small
SET big.name = 'Louisine W. Havemeyer'
RETURN relationships_moved, 1 AS parties_removed, 1 AS parties_renamed;

// revert (b)
MATCH (big:Party {name: 'Louisine W. Havemeyer', party_kind: 'person'})
SET big.name = 'Mrs. H. O. Havemeyer'
WITH big
MATCH (w:Artwork)-[moved:ACQUIRED_FROM]->(big)
WHERE moved.m6_moved_from IS NOT NULL
MERGE (small:Party {party_id: moved.m6_moved_from})
  ON CREATE SET small.name = 'Louisine W. Havemeyer', small.party_kind = 'person'
CREATE (w)-[r:ACQUIRED_FROM]->(small)
SET r = properties(moved)
REMOVE r.m6_moved_from
DELETE moved
RETURN count(r) AS relationships_restored;

// back to the starting state?
MATCH (p:Party {party_kind: 'person'})
WHERE p.name IN ['Mrs. H. O. Havemeyer', 'Louisine W. Havemeyer', 'Louisine Waldron Havemeyer']
RETURN p.name AS name, COUNT { (p)<-[:ACQUIRED_FROM]-() } AS acquisition_relationships,
       COUNT { (p)<-[r:ACQUIRED_FROM]-() WHERE r.m6_moved_from IS NOT NULL } AS markers_left
ORDER BY name;
