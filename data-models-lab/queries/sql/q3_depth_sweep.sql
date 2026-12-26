-- =====================================================================
-- Q3 depth sweep. New works reached at k = 1, 2, 3 hops from the anchor:
-- q3_two_hops_local.sql's frontier, extended by one more entity/artwork
-- CTE pair (e2, hop3). Same edges and decisions. Companion:
-- queries/cypher/c3_depth_sweep.cypher. k = 1 and k = 2 must equal 2,689
-- and 18,739; k = 3 must equal the Cypher.
-- Anchor: Great Wave, Havemeyer impression (object 45434, JP1847)
--
-- PREDICTIONS (fill in BEFORE running)
--   new works at k = 3:              ?
--   time at k = 3 vs k = 2:          ?
--   counts identical to Cypher?      yes / no
--
-- RESULT
--   new works at k = 1 / 2 / 3:
--   execution time (cold / warm):
--   rows examined:
--   what surprised me:
-- =====================================================================
\timing on
SET search_path = core, raw, public;

WITH
anchor AS (
  SELECT artwork_id FROM artwork
  WHERE source_id = 'met' AND source_object_id = '45434'
),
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
    AND p.party_kind IN ('person', 'collection')
),
hop1 AS (
  SELECT ac.artwork_id FROM e0 JOIN artwork_constituent ac ON e0.k = 'c' AND ac.constituent_id = e0.id
  UNION
  SELECT aq.artwork_id FROM e0 JOIN artwork_acquisition aq ON e0.k = 'p' AND aq.party_id = e0.id
),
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
  WHERE p.party_kind IN ('person', 'collection')
),
hop2 AS (
  SELECT ac.artwork_id FROM e1 JOIN artwork_constituent ac ON e1.k = 'c' AND ac.constituent_id = e1.id
  UNION
  SELECT aq.artwork_id FROM e1 JOIN artwork_acquisition aq ON e1.k = 'p' AND aq.party_id = e1.id
),
e2 AS (
  SELECT 'c' AS k, ac.constituent_id AS id
  FROM hop2 h
  JOIN artwork_constituent ac ON ac.artwork_id = h.artwork_id
  JOIN constituent c          ON c.constituent_id = ac.constituent_id
  WHERE NOT c.is_anonymous
  UNION
  SELECT 'p', aq.party_id
  FROM hop2 h
  JOIN artwork_acquisition aq ON aq.artwork_id = h.artwork_id
  JOIN party p                ON p.party_id = aq.party_id
  WHERE p.party_kind IN ('person', 'collection')
),
hop3 AS (
  SELECT ac.artwork_id FROM e2 JOIN artwork_constituent ac ON e2.k = 'c' AND ac.constituent_id = e2.id
  UNION
  SELECT aq.artwork_id FROM e2 JOIN artwork_acquisition aq ON e2.k = 'p' AND aq.party_id = e2.id
)
SELECT
  (SELECT count(*) FROM hop1 WHERE artwork_id <> (SELECT artwork_id FROM anchor)) AS k1_new_works,
  (SELECT count(*) FROM hop2 WHERE artwork_id NOT IN (SELECT artwork_id FROM hop1)) AS k2_new_works,
  (SELECT count(*) FROM hop3 WHERE artwork_id NOT IN (SELECT artwork_id FROM hop2)) AS k3_new_works;
