-- =====================================================================
-- data-models-lab · Relational model v1, migration 004: the title is two attributes
--
-- Brief 05b, D5. artwork.title held the Met's packed `original|English` cell
-- (9,579 rows, docs/backlog.md). The schema now has, for every source:
--   title_display   the title to show (renamed from title)
--   title_original  the original-language title, NULL when the source gives none
-- The reader rules are per source and live in each <source>_to_core.py; this
-- migration applies the Met's to the rows already loaded: split at the first
-- `|`, original before it, display after it (a 3- or 4-part cell keeps its
-- inner `|` in title_display). Chicago's title becomes title_display as it is.
-- Parentheses are not parsed (they carry dates, dimensions, alternate names).
--
-- A rename is the breaking change: every reader of `title` fails until fixed
-- (reports/EVOLUTION-LEDGER.md records which, and the fix).
-- =====================================================================

SET search_path = core;

ALTER TABLE artwork RENAME COLUMN title TO title_display;
ALTER TABLE artwork ADD COLUMN title_original text;

UPDATE artwork
SET title_original = nullif(btrim(split_part(title_display, '|', 1)), ''),
    title_display  = nullif(btrim(substr(title_display, strpos(title_display, '|') + 1)), '')
WHERE source_id = 'met' AND strpos(title_display, '|') > 0;
