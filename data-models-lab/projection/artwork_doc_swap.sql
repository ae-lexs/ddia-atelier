-- =====================================================================
-- Cut over to the shadow build (ADR-002): core.artwork_doc_new, built and checked
-- beside the live table, takes its name in one short transaction, then the old
-- table is dropped. The pattern of gh-ost and pgroll: build aside, swap names.
-- Readers that query core.artwork_doc by name wait only for the renames.
-- =====================================================================
\timing on
\set ON_ERROR_STOP on
SET search_path = core;

-- the shadow must carry the live table's indexes (migration 005), same definitions
SELECT count(*) AS index_definitions_differing FROM (
  (SELECT replace(indexdef, 'artwork_doc_new', 'artwork_doc') FROM pg_indexes WHERE schemaname = 'core' AND tablename = 'artwork_doc_new'
   EXCEPT SELECT indexdef FROM pg_indexes WHERE schemaname = 'core' AND tablename = 'artwork_doc')
  UNION ALL
  (SELECT indexdef FROM pg_indexes WHERE schemaname = 'core' AND tablename = 'artwork_doc'
   EXCEPT SELECT replace(indexdef, 'artwork_doc_new', 'artwork_doc') FROM pg_indexes WHERE schemaname = 'core' AND tablename = 'artwork_doc_new')
) d \gset
SELECT :index_definitions_differing = 0 AS indexes_match \gset
\if :indexes_match
\else
  DO $$ BEGIN RAISE EXCEPTION 'artwork_doc_new does not carry the live table''s indexes: not swapping'; END $$;
\endif

BEGIN;
SET LOCAL lock_timeout = '2s';   -- never queue readers behind a rename that is itself waiting
ALTER TABLE artwork_doc RENAME TO artwork_doc_old;
ALTER INDEX artwork_doc_pkey RENAME TO artwork_doc_old_pkey;
ALTER INDEX artwork_doc_acquisition_idx RENAME TO artwork_doc_old_acquisition_idx;
ALTER TABLE artwork_doc_new RENAME TO artwork_doc;
ALTER INDEX artwork_doc_new_pkey RENAME TO artwork_doc_pkey;
ALTER INDEX artwork_doc_new_acquisition_idx RENAME TO artwork_doc_acquisition_idx;
COMMIT;

DROP TABLE artwork_doc_old;
