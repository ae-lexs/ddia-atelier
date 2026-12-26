-- =====================================================================
-- Q1. Everything about one artwork
-- Definition: the page you first drew. The artwork's own columns, plus its
--   constituents (with role), terms, acquisition parties, and places
--   (as full paths, e.g. "Tokyo, Japan").
-- Anchor: Great Wave, Havemeyer impression (object 111442, JP1847)
--
-- PREDICTIONS (fill in BEFORE running)
--   tables touched:                       12
--   rows from the NAIVE flat join (Q1a):  10
--   time for Q1b (ms):                    15ms
--   hardest part to write:                ?
--
-- RESULT
--   Q1a rows:
--   Q1b execution time (cold / warm):
--   Q1b shared hit / read buffers:
--   what surprised me:
-- =====================================================================
\timing on
SET search_path = core, raw, public;

-- ---------------------------------------------------------------------
-- Q1a. The naive way: join every link table at once. Count the rows.
-- ---------------------------------------------------------------------
SELECT count(*) AS naive_rows
FROM artwork a
LEFT JOIN artwork_constituent ac ON ac.artwork_id = a.artwork_id
LEFT JOIN artwork_term        at ON at.artwork_id = a.artwork_id
LEFT JOIN artwork_place       ap ON ap.artwork_id = a.artwork_id
LEFT JOIN artwork_acquisition aq ON aq.artwork_id = a.artwork_id
WHERE a.source_id = 'aic' AND a.source_object_id = '111442';

-- How many rows each link table contributes. Multiply them and compare with Q1a.
SELECT
  (SELECT count(*) FROM artwork_constituent WHERE artwork_id = a.artwork_id) AS constituents,
  (SELECT count(*) FROM artwork_term        WHERE artwork_id = a.artwork_id) AS terms,
  (SELECT count(*) FROM artwork_place       WHERE artwork_id = a.artwork_id) AS places,
  (SELECT count(*) FROM artwork_acquisition WHERE artwork_id = a.artwork_id) AS acquisitions
FROM artwork a
WHERE a.source_id = 'aic' AND a.source_object_id = '111442';

-- ---------------------------------------------------------------------
-- Q1b. The correct way: aggregate each link table separately, then
--      assemble one JSON document. (The document model, rebuilt at read time.)
-- ---------------------------------------------------------------------
WITH RECURSIVE
anchor AS (
  SELECT * FROM artwork
  WHERE source_id = 'aic' AND source_object_id = '111442'
),
place_up AS (          -- walk each linked place up to the root
  SELECT ap.relation, ap.place_id AS start_id,
         pl.place_id, pl.name, pl.parent_place_id, 0 AS depth
  FROM artwork_place ap
  JOIN place pl ON pl.place_id = ap.place_id
  WHERE ap.artwork_id = (SELECT artwork_id FROM anchor)
  UNION ALL
  SELECT u.relation, u.start_id,
         pl.place_id, pl.name, pl.parent_place_id, u.depth + 1
  FROM place_up u
  JOIN place pl ON pl.place_id = u.parent_place_id
),
place_paths AS (
  SELECT relation, start_id, string_agg(name, ', ' ORDER BY depth) AS path
  FROM place_up
  GROUP BY relation, start_id
)
SELECT jsonb_pretty(jsonb_build_object(
  'artwork', to_jsonb(a),
  'constituents', (
      SELECT jsonb_agg(jsonb_build_object(
               'name', c.display_name, 'role', ac.role,
               'qualifier', ac.attribution_qualifier,
               'nationality', c.nationality,
               'born', c.birth_year, 'died', c.death_year,
               'identity_basis', c.identity_basis)
             ORDER BY ac.display_order)
      FROM artwork_constituent ac
      JOIN constituent c ON c.constituent_id = ac.constituent_id
      WHERE ac.artwork_id = a.artwork_id),
  'terms', (
      SELECT jsonb_agg(jsonb_build_object(
               'label', t.label, 'kind', at.term_kind, 'aat', t.aat_uri)
             ORDER BY at.term_kind, t.label)
      FROM artwork_term at
      JOIN term t ON t.term_id = at.term_id
      WHERE at.artwork_id = a.artwork_id),
  'acquisition', (
      SELECT jsonb_agg(jsonb_build_object(
               'seq', aq.seq, 'party', p.name, 'party_kind', p.party_kind,
               'mode', aq.mode, 'year', aq.year)
             ORDER BY aq.seq)
      FROM artwork_acquisition aq
      JOIN party p ON p.party_id = aq.party_id
      WHERE aq.artwork_id = a.artwork_id),
  'places', (
      SELECT jsonb_agg(jsonb_build_object('relation', relation, 'path', path))
      FROM place_paths)
)) AS document
FROM anchor a;
