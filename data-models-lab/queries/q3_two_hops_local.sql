-- =====================================================================
-- Q3 (local variant). Same question and same decisions as q3_two_hops.sql,
-- rewritten so every hop starts from the previous frontier and uses indexes.
--
-- Purpose: separate the cost of the QUERY SHAPE (q3_two_hops.sql builds a
-- global edge set, so its cost scales with the whole collection) from the
-- cost of the MODEL (any relational traversal). Counts must match q3b exactly.
--
-- PREDICTIONS (fill in BEFORE running)
--   time vs q3b (2,044 ms):  ?
--   counts identical?         yes / no
--
-- RESULT
--   hop1 / hop2 counts:
--   execution time (cold / warm):
--   shared hit / read buffers:
--   what this says about who plans the traversal:
-- =====================================================================
\timing on
SET search_path = core, raw, public;

WITH
anchor AS (
  SELECT artwork_id FROM artwork
  WHERE source_id = 'met' AND source_object_id = '45434'
),
-- entities of the anchor (hop 0 -> entity)
e0 AS (
  SELECT 'c' AS k, ac.constituent_id AS id
  FROM artwork_constituent ac
  JOIN constituent c ON c.constituent_id = ac.constituent_id
  WHERE ac.artwork_id = (SELECT artwork_id FROM anchor) AND NOT c.is_anonymous
  UNION
  SELECT 'p', aq.party_id
  FROM artwork_acquisition aq
  JOIN party p ON p.party_id = aq.party_id
  WHERE aq.artwork_id = (SELECT artwork_id FROM anchor)
    AND p.party_kind IN ('person', 'collection')      -- <- your DECISION
),
-- entity -> artworks (hop 1)
hop1 AS (
  SELECT ac.artwork_id FROM e0 JOIN artwork_constituent ac ON e0.k = 'c' AND ac.constituent_id = e0.id
  UNION
  SELECT aq.artwork_id FROM e0 JOIN artwork_acquisition aq ON e0.k = 'p' AND aq.party_id = e0.id
),
-- hop-1 artworks -> their entities
e1 AS (
  SELECT 'c' AS k, ac.constituent_id AS id
  FROM hop1 h
  JOIN artwork_constituent ac ON ac.artwork_id = h.artwork_id
  JOIN constituent c          ON c.constituent_id = ac.constituent_id
  WHERE NOT c.is_anonymous
  UNION
  SELECT 'p', aq.party_id
  FROM hop1 h
  JOIN artwork_acquisition aq ON aq.artwork_id = h.artwork_id
  JOIN party p                ON p.party_id = aq.party_id
  WHERE p.party_kind IN ('person', 'collection')      -- <- your DECISION
),
-- entity -> artworks (hop 2)
hop2 AS (
  SELECT ac.artwork_id FROM e1 JOIN artwork_constituent ac ON e1.k = 'c' AND ac.constituent_id = e1.id
  UNION
  SELECT aq.artwork_id FROM e1 JOIN artwork_acquisition aq ON e1.k = 'p' AND aq.party_id = e1.id
)
SELECT
  (SELECT count(*) FROM hop1 WHERE artwork_id <> (SELECT artwork_id FROM anchor)) AS hop1_works,
  (SELECT count(*) FROM hop2
     WHERE artwork_id NOT IN (SELECT artwork_id FROM hop1)) AS hop2_new_works,
  (SELECT count(*) FROM e1) AS hop1_entities;
