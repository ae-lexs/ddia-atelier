-- =====================================================================
-- data-models-lab · Relational model v1, migration 007: a schema-on-read extension
--
-- Brief 05b, D6. artwork.extra holds a source's fields that no question reads
-- (for Chicago, the fields PROFILE-aic.md §8 found no home for), as one jsonb
-- object per artwork. None is promoted to a column. Postgres checks that it is
-- valid JSON and nothing else: names, types and presence are left to code.
-- Nullable, no default: adding it rewrites nothing.
-- =====================================================================

SET search_path = core;

ALTER TABLE artwork ADD COLUMN extra jsonb;
