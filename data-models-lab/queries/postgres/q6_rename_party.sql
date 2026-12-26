-- =====================================================================
-- Q6 (Postgres side of q6_rename_party.js and q6_rename_party.cypher). Every change is reverted.
--   (a) Attribute change: rename "Mrs. H. O. Havemeyer" to
--       "Louisine Waldron Havemeyer". One row: no other table copies the
--       name (artwork_acquisition holds party_id).
--   (b) Identity merge, in one transaction: keep the larger party's id
--       ("Mrs. H. O. Havemeyer", 2,210 rows), repoint the one
--       artwork_acquisition row of "Louisine W. Havemeyer", remove that
--       party, and rename the survivor "Louisine W. Havemeyer".
--   (b') The naive direction (keep the smaller id, repoint 2,210 rows),
--       measured, then rolled back.
--
-- PREDICTIONS (fill in BEFORE running)
--   (a) rows updated, time (ms):    ?
--   (b) rows changed, time (ms):    ?
--   (b') rows changed, time (ms):   ?
--
-- RESULT
--   (a) rows updated, time (cold / warm):
--   (b) rows changed, time (cold / warm):
--   (b') rows changed, time (cold / warm):
-- =====================================================================
\timing on
SET search_path = core, public;

-- (a) attribute change, then back
UPDATE party SET name = 'Louisine Waldron Havemeyer' WHERE name = 'Mrs. H. O. Havemeyer' AND party_kind = 'person';
UPDATE party SET name = 'Mrs. H. O. Havemeyer' WHERE name = 'Louisine Waldron Havemeyer' AND party_kind = 'person';

-- what (b) erases, kept to revert it
CREATE TEMP TABLE m6_big AS SELECT * FROM party WHERE name = 'Mrs. H. O. Havemeyer' AND party_kind = 'person';
CREATE TEMP TABLE m6_small AS SELECT * FROM party WHERE name = 'Louisine W. Havemeyer' AND party_kind = 'person';
CREATE TEMP TABLE m6_moved AS SELECT artwork_id, seq FROM artwork_acquisition WHERE party_id = (SELECT party_id FROM m6_small);

-- (b) merge into the larger party
BEGIN;
UPDATE artwork_acquisition SET party_id = (SELECT party_id FROM m6_big) WHERE party_id = (SELECT party_id FROM m6_small);
DELETE FROM party WHERE party_id = (SELECT party_id FROM m6_small);
UPDATE party SET name = 'Louisine W. Havemeyer' WHERE party_id = (SELECT party_id FROM m6_big);
COMMIT;

-- revert (b)
BEGIN;
UPDATE party SET name = 'Mrs. H. O. Havemeyer' WHERE party_id = (SELECT party_id FROM m6_big);
INSERT INTO party SELECT * FROM m6_small;
UPDATE artwork_acquisition aq SET party_id = (SELECT party_id FROM m6_small)
  FROM m6_moved m WHERE aq.artwork_id = m.artwork_id AND aq.seq = m.seq;
COMMIT;

-- (b') the naive direction: keep the smaller id, then roll back
BEGIN;
UPDATE artwork_acquisition SET party_id = (SELECT party_id FROM m6_small) WHERE party_id = (SELECT party_id FROM m6_big);
-- since brief 05b a Chicago provenance event cites the larger party; the foreign key refuses the delete without this
-- (reports/EVOLUTION-LEDGER.md, the rerun)
UPDATE provenance_event SET party_id = (SELECT party_id FROM m6_small) WHERE party_id = (SELECT party_id FROM m6_big);
DELETE FROM party WHERE party_id = (SELECT party_id FROM m6_big);
ROLLBACK;

-- back to the starting state?
SELECT p.name, count(aq.*) AS acquisition_rows
FROM party p LEFT JOIN artwork_acquisition aq USING (party_id)
WHERE p.party_kind = 'person' AND p.name IN ('Mrs. H. O. Havemeyer', 'Louisine W. Havemeyer', 'Louisine Waldron Havemeyer')
GROUP BY p.name ORDER BY p.name;
