-- =====================================================================
-- data-models-lab · Relational model v1, migration 006: identity across sources
--
-- Brief 05b, D2. A second source's agents either merge into an existing
-- constituent (name, birth year and death year all equal, and exactly one
-- candidate) or become constituents of their own, keyed by the source's id.
--   identity_basis gains 'name_dates' and 'source_key'. A merged agent keeps
--     the existing constituent and its basis; a new one is 'source_key'.
--   constituent_source_id (empty since 001) is the crosswalk: one row per
--     source agent, merged or not. match_basis says how it was matched.
-- Re-adding the CHECK revalidates every constituent under the table's lock.
-- =====================================================================

SET search_path = core;

ALTER TABLE constituent DROP CONSTRAINT constituent_identity_basis_check;
ALTER TABLE constituent ADD CONSTRAINT constituent_identity_basis_check
    CHECK (identity_basis IN ('ulan', 'wikidata', 'name_bio', 'anonymous', 'name_dates', 'source_key'));

ALTER TABLE constituent_source_id
    ADD COLUMN match_basis text NOT NULL
        CHECK (match_basis IN ('ulan', 'wikidata', 'name_bio', 'anonymous', 'name_dates', 'source_key'));
CREATE INDEX ON constituent_source_id (constituent_id);
