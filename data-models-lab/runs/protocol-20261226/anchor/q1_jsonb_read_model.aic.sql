-- =====================================================================
-- Q1c. Everything about one artwork, from the JSONB read model
--   (the absorption test: q1_one_artwork.js's document, inside Postgres)
-- Definition: the anchor's row in core.artwork_doc (migration 005, built by
--   `make project-artwork_doc`), the same document as Mongo's `artworks`. The anchor is
--   found by its source id (unique index on core.artwork), then read by
--   primary key: two index lookups, against Mongo's one.
-- Anchor: Great Wave, Havemeyer impression (object 111442, JP1847)
--
-- PREDICTIONS (fill in BEFORE running)
--   time against Q1b (ms):                ?
--   time against m1 (ms):                 ?
--   rows examined:                        ?
--
-- RESULT
--   time (cold / warm):
--   rows examined:
--   what surprised me:
-- =====================================================================
\timing on
SET search_path = core, public;

SELECT d.doc
FROM artwork_doc d
WHERE d.artwork_id = (SELECT artwork_id FROM artwork
                      WHERE source_id = 'aic' AND source_object_id = '111442');
