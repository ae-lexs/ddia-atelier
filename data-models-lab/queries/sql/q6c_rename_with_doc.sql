-- =====================================================================
-- Q6c. The rename of q6 (a), with the JSONB read model kept in step
--   (the absorption test's write side; compare m6_rename_party.js (a))
-- Definition: rename "Mrs. H. O. Havemeyer" to "Louisine Waldron Havemeyer"
--   in core.party AND in every copy of the name in core.artwork_doc, in one
--   transaction. The copies are found through the GIN index on
--   doc -> 'acquisition'. Then reverted the same way.
--
-- PREDICTIONS (fill in BEFORE running)
--   artwork_doc rows rewritten:     ?
--   time (ms):                      ?
--   against Mongo's 2,210 documents (17.2 ms):  ?
--
-- RESULT
--   rows rewritten, time (cold / warm):
--   what surprised me:
-- =====================================================================
\timing on
SET search_path = core, public;

-- (a) the rename, the fact and its copies together
BEGIN;
UPDATE party SET name = 'Louisine Waldron Havemeyer'
WHERE name = 'Mrs. H. O. Havemeyer' AND party_kind = 'person';
UPDATE artwork_doc d
SET doc = jsonb_set(d.doc, '{acquisition}',
      (SELECT jsonb_agg(CASE WHEN e ->> 'party_key' = p.party_id::text
                             THEN jsonb_set(e, '{party}', to_jsonb(p.name)) ELSE e END ORDER BY i)
       FROM jsonb_array_elements(d.doc -> 'acquisition') WITH ORDINALITY AS x(e, i)))
FROM party p
WHERE p.name = 'Louisine Waldron Havemeyer' AND p.party_kind = 'person'
  AND d.doc -> 'acquisition' @> jsonb_build_array(jsonb_build_object('party_key', p.party_id));
COMMIT;

-- revert, the same way
BEGIN;
UPDATE party SET name = 'Mrs. H. O. Havemeyer'
WHERE name = 'Louisine Waldron Havemeyer' AND party_kind = 'person';
UPDATE artwork_doc d
SET doc = jsonb_set(d.doc, '{acquisition}',
      (SELECT jsonb_agg(CASE WHEN e ->> 'party_key' = p.party_id::text
                             THEN jsonb_set(e, '{party}', to_jsonb(p.name)) ELSE e END ORDER BY i)
       FROM jsonb_array_elements(d.doc -> 'acquisition') WITH ORDINALITY AS x(e, i)))
FROM party p
WHERE p.name = 'Mrs. H. O. Havemeyer' AND p.party_kind = 'person'
  AND d.doc -> 'acquisition' @> jsonb_build_array(jsonb_build_object('party_key', p.party_id));
COMMIT;

-- reverted: the party and every copy carry the old name again
SELECT (SELECT count(*) FROM party WHERE name = 'Mrs. H. O. Havemeyer' AND party_kind = 'person') AS parties,
       (SELECT count(*) FROM artwork_doc
        WHERE doc -> 'acquisition' @> '[{"party": "Mrs. H. O. Havemeyer"}]') AS docs_with_old_name,
       (SELECT count(*) FROM artwork_doc
        WHERE doc -> 'acquisition' @> '[{"party": "Louisine Waldron Havemeyer"}]') AS docs_with_new_name;
