-- =====================================================================
-- data-models-lab · Relational model v1, migration 005: the JSONB read model
--
-- The absorption test (ADR-001 §6): the catalogue page as one jsonb document
-- per artwork, inside Postgres, with the same shape as the Mongo `artworks`
-- document. Derived from core.* by projection/core_to_artwork_doc.sql
-- (`make project-artwork_doc`); nothing else writes it. 004 is reserved for the title split.
--
-- The GIN index on the acquisition array plays the part of Mongo's
-- {acquisition.party_key: 1} index: the rename (q6c) finds every copy of a
-- party through it.
-- =====================================================================

SET search_path = core;

CREATE TABLE artwork_doc (
    artwork_id uuid  PRIMARY KEY,
    doc        jsonb NOT NULL
);

CREATE INDEX artwork_doc_acquisition_idx ON artwork_doc USING gin ((doc -> 'acquisition') jsonb_path_ops);
