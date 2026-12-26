-- =====================================================================
-- Q5. The chain of owners of one artwork (provenance)
-- PHASE 2: the Met has no provenance field, so this returns 0 rows today.
-- Run it anyway: an empty result is the finding ("the model can ask a
-- question the data can't answer"). In phase 2, switch the anchor to a
-- Chicago work.
--
-- PREDICTIONS (fill in BEFORE running, for phase 2)
--   joins:                                  ?
--   chain length for a typical painting:    ?
--   % of owners resolved to a party:        ?
--
-- RESULT
--   Met (today):
--   Chicago (phase 2):
--   what surprised me:
-- =====================================================================
\timing on
SET search_path = core, raw, public;

-- Q5a. Provenance chain for the anchor, in order
SELECT pe.seq, pe.start_year, pe.end_year,
       coalesce(p.name, '(unresolved)') AS owner,
       pe.owner_text
FROM artwork a
JOIN provenance_event pe ON pe.artwork_id = a.artwork_id
LEFT JOIN party p        ON p.party_id    = pe.party_id
WHERE a.source_id = 'aic' AND a.source_object_id = '111442'   -- phase 2: source_id = 'aic'
ORDER BY pe.seq;

-- Q5b. Sanity check: how much provenance exists at all, per source?
SELECT a.source_id, count(DISTINCT pe.artwork_id) AS works_with_provenance
FROM artwork a
LEFT JOIN provenance_event pe ON pe.artwork_id = a.artwork_id
GROUP BY a.source_id;
