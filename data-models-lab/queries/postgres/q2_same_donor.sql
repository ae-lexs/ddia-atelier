-- =====================================================================
-- Q2. Works that came from the same donor as this one
-- Anchor: Great Wave, Havemeyer impression (object 45434, JP1847)
--   credit line: "H. O. Havemeyer Collection, Bequest of Mrs. H. O. Havemeyer, 1929"
--
-- DECISION (make it before running Q2b, and write down why)
--   Does a FUND count as a donor?             yes / no
--   Does a named COLLECTION count as a donor? yes / no
--   Q2a shows which parties the parser found for the anchor. Are
--   "H. O. Havemeyer Collection" and "Mrs. H. O. Havemeyer" one donor or two?
--
-- PREDICTIONS (fill in BEFORE running)
--   joins:                6
--   works returned:       100
--   time (ms):            15ms
--   hardest part:         ?
--
-- RESULT
--   works returned (by party):
--   execution time (cold / warm):
--   shared hit / read buffers:
--   what surprised me:
-- =====================================================================
\timing on
SET search_path = core, raw, public;

-- Q2a. Which parties did the credit-line parser extract for the anchor?
SELECT aq.seq, aq.mode, aq.year, p.name, p.party_kind
FROM artwork a
JOIN artwork_acquisition aq ON aq.artwork_id = a.artwork_id
JOIN party p                ON p.party_id    = aq.party_id
WHERE a.source_id = 'met' AND a.source_object_id = '45434'
ORDER BY aq.seq;

-- Q2b. Works sharing any of those parties (edit the party_kind filter to match your DECISION)
WITH anchor AS (
  SELECT artwork_id FROM artwork
  WHERE source_id = 'met' AND source_object_id = '45434'
),
anchor_parties AS (
  SELECT DISTINCT aq.party_id
  FROM artwork_acquisition aq
  JOIN party p ON p.party_id = aq.party_id
  WHERE aq.artwork_id = (SELECT artwork_id FROM anchor)
    AND p.party_kind IN ('person', 'collection')      -- <- your DECISION
)
SELECT p.name, p.party_kind, count(DISTINCT aq.artwork_id) AS works
FROM anchor_parties ap
JOIN artwork_acquisition aq ON aq.party_id = ap.party_id
JOIN party p                ON p.party_id  = ap.party_id
WHERE aq.artwork_id <> (SELECT artwork_id FROM anchor)
GROUP BY p.name, p.party_kind
ORDER BY works DESC;

-- Q2c. The same set as a list, with a sample of 20 works
WITH anchor AS (
  SELECT artwork_id FROM artwork
  WHERE source_id = 'met' AND source_object_id = '45434'
),
anchor_parties AS (
  SELECT DISTINCT aq.party_id
  FROM artwork_acquisition aq
  JOIN party p ON p.party_id = aq.party_id
  WHERE aq.artwork_id = (SELECT artwork_id FROM anchor)
    AND p.party_kind IN ('person', 'collection')      -- <- your DECISION
)
SELECT DISTINCT a2.source_object_id, a2.classification,
       CASE WHEN a2.title_original IS NOT NULL THEN a2.title_display ELSE '' END AS english_title_if_packed,
       a2.title_display AS title   -- migration 004 renamed title (reports/EVOLUTION-LEDGER.md, D5)
FROM anchor_parties ap
JOIN artwork_acquisition aq ON aq.party_id   = ap.party_id
JOIN artwork a2             ON a2.artwork_id = aq.artwork_id
WHERE a2.artwork_id <> (SELECT artwork_id FROM anchor)
LIMIT 20;
