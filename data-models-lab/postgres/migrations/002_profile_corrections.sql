-- =====================================================================
-- data-models-lab · Relational model v1, migration 002: profile corrections
--
-- 001 is kept as written; this migration records what reports/PROFILE.md and the
-- step-3 check showed the data to be (decisions A–D, 2026-12-25).
-- Findings: docs/findings/met-constituent-id-spike.md, reports/INGEST-met.md "Profile vs schema".
-- =====================================================================

SET search_path = core;

-- ---------------------------------------------------------------------
-- A. Constituent identity. The CSV's Constituent ID is not an identity:
--    identity is a hierarchy of evidence (anonymous label, ULAN, Wikidata,
--    normalized name + bio), and the ingest's key enforces uniqueness.
-- ---------------------------------------------------------------------
ALTER TABLE constituent
    ADD COLUMN identity_basis text NOT NULL
        CHECK (identity_basis IN ('ulan', 'wikidata', 'name_bio', 'anonymous')),
    ADD COLUMN is_anonymous boolean NOT NULL DEFAULT false;

-- One ULAN URI can sit on several constituents (an anonymous label shares one).
ALTER TABLE constituent
    DROP CONSTRAINT constituent_ulan_uri_key,
    DROP CONSTRAINT constituent_wikidata_uri_key;
CREATE INDEX ON constituent (ulan_uri);
CREATE INDEX ON constituent (wikidata_uri);

-- constituent_source_id stays empty for the Met (see the spike findings).
ALTER TABLE artwork ADD COLUMN source_constituent_ids_raw text;
COMMENT ON COLUMN artwork.source_constituent_ids_raw IS
    'The CSV Constituent ID exactly as written, for audit only. Not an identity: '
    'multi-artist rows join the IDs with no delimiter. See docs/findings/met-constituent-id-spike.md.';

-- ---------------------------------------------------------------------
-- B. Places: top-level places have a NULL parent, and NULLs are distinct
--    by default, so the 001 constraint did not deduplicate them.
-- ---------------------------------------------------------------------
ALTER TABLE place
    DROP CONSTRAINT place_parent_place_id_name_place_type_key,
    ADD CONSTRAINT place_parent_place_id_name_place_type_key
        UNIQUE NULLS NOT DISTINCT (parent_place_id, name, place_type);

-- ---------------------------------------------------------------------
-- C. Terms: the authority is coarser than the museum (Female Nudes and
--    Male Nudes share one AAT URI), so identity is the normalized label.
-- ---------------------------------------------------------------------
ALTER TABLE term
    DROP CONSTRAINT term_aat_uri_key,
    ADD CONSTRAINT term_label_key UNIQUE (label);
CREATE INDEX ON term (aat_uri);

COMMENT ON COLUMN artwork.classification IS
    'Raw display text from the source; may hold several |-separated values. '
    'Each value is also loaded as an artwork_term with term_kind = ''classification''.';
