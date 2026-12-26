-- =====================================================================
-- Build core.artwork_doc from core.*: one jsonb document per artwork, the
-- shape of the Mongo `artworks` document (projection/core_to_mongo.py), from Q1b's
-- assembly (queries/postgres/q1_one_artwork.sql). Truncate and rebuild, one
-- transaction. Run with `make project-artwork_doc`.
-- =====================================================================
\timing on
SET search_path = core;
BEGIN;
TRUNCATE artwork_doc;

-- every place's path, from the place up to its root
CREATE TEMP TABLE place_path ON COMMIT DROP AS
WITH RECURSIVE up AS (
  SELECT place_id AS start_id, place_id, name, parent_place_id, 0 AS depth FROM place
  UNION ALL
  SELECT u.start_id, p.place_id, p.name, p.parent_place_id, u.depth + 1
  FROM up u JOIN place p ON p.place_id = u.parent_place_id
)
SELECT start_id AS place_id, jsonb_agg(name ORDER BY depth) AS path, jsonb_agg(place_id ORDER BY depth) AS keys
FROM up GROUP BY start_id;

INSERT INTO artwork_doc (artwork_id, doc)
SELECT a.artwork_id, jsonb_build_object(
  '_id', a.artwork_id,
  'source', jsonb_build_object('id', a.source_id, 'object_id', a.source_object_id, 'accession_number', a.accession_number),
  'title', jsonb_build_object(
      'display', a.title_display,          -- migration 004 (D5): the reader rule split the title in core
      'original', a.title_original,
      'english',  CASE WHEN a.title_original IS NOT NULL THEN a.title_display END),
  'object_name', a.object_name,
  'classification', (SELECT coalesce(jsonb_agg(t.label ORDER BY t.label), '[]')
                     FROM artwork_term at JOIN term t USING (term_id)
                     WHERE at.artwork_id = a.artwork_id AND at.term_kind = 'classification'),
  'department', a.department, 'medium', a.medium_display, 'dimensions', a.dimensions_display,
  'date', jsonb_build_object('display', a.date_display, 'begin', a.begin_year, 'end', a.end_year),
  'culture', a.culture, 'period', a.period, 'dynasty', a.dynasty, 'reign', a.reign,
  'credit_line', a.credit_line, 'accession_year', a.accession_year, 'is_public_domain', a.is_public_domain,
  'constituents', (SELECT coalesce(jsonb_agg(jsonb_build_object(
                      'key', c.constituent_id, 'name', c.display_name, 'role', ac.role, 'qualifier', ac.attribution_qualifier,
                      'nationality', c.nationality, 'born', c.birth_year, 'died', c.death_year,
                      'identity_basis', c.identity_basis, 'is_anonymous', c.is_anonymous, 'order', ac.display_order)
                    ORDER BY ac.display_order, c.display_name, ac.role), '[]')
                   FROM artwork_constituent ac JOIN constituent c USING (constituent_id)
                   WHERE ac.artwork_id = a.artwork_id),
  'acquisition', (SELECT coalesce(jsonb_agg(jsonb_build_object(
                     'seq', aq.seq, 'party_key', p.party_id, 'party', p.name, 'party_kind', p.party_kind,
                     'mode', aq.mode, 'year', aq.year) ORDER BY aq.seq), '[]')
                  FROM artwork_acquisition aq JOIN party p USING (party_id)
                  WHERE aq.artwork_id = a.artwork_id),
  'places', (SELECT coalesce(jsonb_agg(jsonb_build_object('relation', ap.relation, 'path', pp.path, 'keys', pp.keys)
                ORDER BY ap.relation, ap.place_id), '[]')
             FROM artwork_place ap JOIN place_path pp USING (place_id)
             WHERE ap.artwork_id = a.artwork_id),
  'terms', (SELECT coalesce(jsonb_agg(jsonb_build_object('key', t.term_id, 'label', t.label, 'kind', at.term_kind, 'aat', t.aat_uri)
               ORDER BY at.term_kind, t.label), '[]')
            FROM artwork_term at JOIN term t USING (term_id)
            WHERE at.artwork_id = a.artwork_id),
  'provenance', (SELECT coalesce(jsonb_agg(jsonb_build_object(   -- D7: one-to-few and ordered, embedded
                    'seq', pe.seq, 'owner_text', pe.owner_text, 'start_year', pe.start_year, 'end_year', pe.end_year,
                    'party_key', pe.party_id) ORDER BY pe.seq), '[]')
                 FROM provenance_event pe WHERE pe.artwork_id = a.artwork_id))
  || coalesce(a.extra, '{}')   -- D6: a source's extra fields as plain top-level fields (the ingest rejects a clash)
FROM artwork a;
COMMIT;
ANALYZE artwork_doc;

SELECT count(*) AS documents,
       pg_size_pretty(pg_table_size('artwork_doc'))   AS table_with_toast,
       pg_size_pretty(pg_relation_size('artwork_doc')) AS heap,
       pg_size_pretty(pg_indexes_size('artwork_doc'))  AS indexes,
       round(avg(pg_column_size(doc)))                 AS avg_doc_bytes_stored,
       round(avg(octet_length(doc::text)))             AS avg_doc_bytes_as_text
FROM artwork_doc;
