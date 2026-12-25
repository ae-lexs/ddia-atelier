-- =====================================================================
-- Q3. Works connected to this one within two hops,
--     through a shared donor or a shared artist (anonymous excluded)
-- Anchor: Great Wave, Havemeyer impression (object 45434, JP1847)
--
-- Model of the question: a bipartite graph.
--   Nodes: artworks and entities (constituents, parties).
--   Edge:  artwork -- entity, from the link tables.
--   hop 1: artworks sharing an entity with the anchor
--   hop 2: artworks sharing an entity with any hop-1 artwork (and not already in hop 1)
--
-- DECISIONS (same as Q2, plus one)
--   party kinds included:           person, collection (edit if you decided otherwise)
--   anonymous constituents:         excluded (super-nodes)
--   the other Great Wave impressions are hop-1 neighbours via Hokusai. Keep them? yes / no
--
-- PREDICTIONS (fill in BEFORE running)
--   joins:                  ?
--   hop-1 works:            ?
--   hop-2 works:            ?
--   time (s):               ?
--   which entity dominates: ?
--
-- RESULT
--   hop-1 / hop-2 counts:
--   execution time (cold / warm):
--   shared hit / read buffers, temp written:
--   what surprised me (and: how would this look in Cypher?):
-- =====================================================================
\timing on
SET search_path = core, raw, public;

-- Q3a. Hop-1 neighbours, broken down by the entity that connects them
WITH anchor AS (
  SELECT artwork_id FROM artwork
  WHERE source_id = 'met' AND source_object_id = '45434'
),
edges AS (
  SELECT ac.artwork_id, 'constituent' AS entity_kind, ac.constituent_id AS entity_id
  FROM artwork_constituent ac
  JOIN constituent c ON c.constituent_id = ac.constituent_id
  WHERE NOT c.is_anonymous
  UNION
  SELECT aq.artwork_id, 'party', aq.party_id
  FROM artwork_acquisition aq
  JOIN party p ON p.party_id = aq.party_id
  WHERE p.party_kind IN ('person', 'collection')      -- <- your DECISION
)
SELECT e1.entity_kind,
       coalesce(c.display_name, p.name) AS via,
       count(DISTINCT e2.artwork_id)    AS neighbours
FROM edges e1
JOIN edges e2 ON e2.entity_kind = e1.entity_kind
             AND e2.entity_id   = e1.entity_id
             AND e2.artwork_id <> e1.artwork_id
LEFT JOIN constituent c ON e1.entity_kind = 'constituent' AND c.constituent_id = e1.entity_id
LEFT JOIN party p       ON e1.entity_kind = 'party'       AND p.party_id       = e1.entity_id
WHERE e1.artwork_id = (SELECT artwork_id FROM anchor)
GROUP BY 1, 2
ORDER BY neighbours DESC;

-- Q3b. Hop-1 and hop-2 counts (this is the one to EXPLAIN ANALYZE)
WITH anchor AS (
  SELECT artwork_id FROM artwork
  WHERE source_id = 'met' AND source_object_id = '45434'
),
edges AS (
  SELECT ac.artwork_id, 'constituent' AS entity_kind, ac.constituent_id AS entity_id
  FROM artwork_constituent ac
  JOIN constituent c ON c.constituent_id = ac.constituent_id
  WHERE NOT c.is_anonymous
  UNION
  SELECT aq.artwork_id, 'party', aq.party_id
  FROM artwork_acquisition aq
  JOIN party p ON p.party_id = aq.party_id
  WHERE p.party_kind IN ('person', 'collection')      -- <- your DECISION
),
hop1 AS (
  SELECT DISTINCT e2.artwork_id
  FROM edges e1
  JOIN edges e2 ON e2.entity_kind = e1.entity_kind
               AND e2.entity_id   = e1.entity_id
  WHERE e1.artwork_id = (SELECT artwork_id FROM anchor)
    AND e2.artwork_id <> e1.artwork_id
),
hop2 AS (
  SELECT DISTINCT e2.artwork_id
  FROM hop1 h
  JOIN edges e1 ON e1.artwork_id  = h.artwork_id
  JOIN edges e2 ON e2.entity_kind = e1.entity_kind
               AND e2.entity_id   = e1.entity_id
)
SELECT
  (SELECT count(*) FROM hop1) AS hop1_works,
  (SELECT count(*) FROM hop2
     WHERE artwork_id NOT IN (SELECT artwork_id FROM hop1)
       AND artwork_id <> (SELECT artwork_id FROM anchor)) AS hop2_new_works,
  (SELECT count(*) FROM artwork) AS collection_size;
