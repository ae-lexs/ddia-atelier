-- =====================================================================
-- data-models-lab · Relational model v1 (Postgres)
-- Domain: museum collections (The Met now, Art Institute of Chicago in phase 2)
--
-- Layering:
--   raw.*   schema-on-read landing zone, every column text, untouched source
--   core.*  schema-on-write model below, derived from raw.* by an ingest step
--
-- Notes:
--   * Met fields come from the Met API docs and Open Access CSV.
--   * Chicago fields are mentioned from memory; verify against reports/PROFILE.md
--     before phase 2.
-- =====================================================================

CREATE SCHEMA IF NOT EXISTS core;
SET search_path = core;

-- ---------------------------------------------------------------------
-- 0. Sources: which museum a record came from
-- ---------------------------------------------------------------------
CREATE TABLE source (
    source_id   text PRIMARY KEY,            -- 'met', 'aic'
    name        text NOT NULL,
    license     text NOT NULL                -- 'CC0' (aic description field excluded: CC BY)
);

-- ---------------------------------------------------------------------
-- 1. Artwork: the aggregate root. Only facts determined by the work alone.
-- ---------------------------------------------------------------------
CREATE TABLE artwork (
    artwork_id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    source_id           text NOT NULL REFERENCES source,
    source_object_id    text NOT NULL,       -- Met objectID, AIC artwork id
    accession_number    text,                -- NOT unique (Met docs say so)

    title               text,
    object_name         text,                -- 'Painting', 'Vase'
    classification      text,                -- 'Paintings', 'Prints'
    department          text,                -- per-museum vocabulary, kept as label

    -- Kept as text on purpose: human-written, displayed, never computed on
    medium_display      text,                -- 'Oil on canvas'
    dimensions_display  text,                -- '17 x 24 in. (43.2 x 61 cm)'
    date_display        text,                -- 'modeled 1881, cast 1922'

    -- Machine-readable twin of date_display; negative = BCE
    begin_year          integer,
    end_year            integer,

    -- Labels: low cardinality, no attributes of their own -> columns, not tables
    culture             text,
    period              text,
    dynasty             text,
    reign               text,

    credit_line         text,                -- system of record for acquisition (see §4)
    accession_year      integer,
    is_public_domain    boolean,

    UNIQUE (source_id, source_object_id),
    CHECK (begin_year IS NULL OR end_year IS NULL OR begin_year <= end_year)
);

-- ---------------------------------------------------------------------
-- 2. Constituent: a person or organization (artist, foundry, publisher...)
-- ---------------------------------------------------------------------
CREATE TABLE constituent (
    constituent_id  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    display_name    text NOT NULL,           -- 'Vincent van Gogh'
    alpha_sort      text,                    -- 'Gogh, Vincent van'
    nationality     text,
    birth_year      integer,
    death_year      integer,
    bio_display     text,                    -- 'Dutch, Zundert 1853–1890 Auvers-sur-Oise'
    gender          text,                    -- Met records female only; NULL ≠ male
    ulan_uri        text UNIQUE,             -- Getty ULAN: cross-museum identity
    wikidata_uri    text UNIQUE,
    CHECK (birth_year IS NULL OR death_year IS NULL OR birth_year <= death_year)
);

-- Identity crosswalk: one real person, many source IDs.
-- This is what lets Met's and Chicago's Van Gogh become one row.
CREATE TABLE constituent_source_id (
    constituent_id          uuid NOT NULL REFERENCES constituent ON DELETE CASCADE,
    source_id               text NOT NULL REFERENCES source,
    source_constituent_id   text NOT NULL,   -- Met constituentID, AIC agent id
    PRIMARY KEY (source_id, source_constituent_id)
);

-- M:N link. Attributes determined by the PAIR (work, person) live here.
CREATE TABLE artwork_constituent (
    artwork_id              uuid NOT NULL REFERENCES artwork ON DELETE CASCADE,
    constituent_id          uuid NOT NULL REFERENCES constituent,
    role                    text NOT NULL,   -- 'Artist', 'Founder', 'Publisher'
    attribution_qualifier   text,            -- 'Possibly by', 'Workshop of'
    role_suffix             text,            -- 'verso only'
    display_order           smallint NOT NULL DEFAULT 1,
    PRIMARY KEY (artwork_id, constituent_id, role)
);
CREATE INDEX ON artwork_constituent (constituent_id);   -- query both directions

-- ---------------------------------------------------------------------
-- 3. Place: a heterogeneous hierarchy (adjacency list = a graph in disguise)
-- ---------------------------------------------------------------------
CREATE TABLE place (
    place_id        uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name            text NOT NULL,
    place_type      text NOT NULL,           -- 'country','region','state','county','city','locale','site'
    parent_place_id uuid REFERENCES place,   -- 'within' edge; traversal needs WITH RECURSIVE
    UNIQUE (parent_place_id, name, place_type)
);

CREATE TABLE artwork_place (
    artwork_id  uuid NOT NULL REFERENCES artwork ON DELETE CASCADE,
    place_id    uuid NOT NULL REFERENCES place,
    relation    text NOT NULL,               -- 'Made in', 'From', 'Found in', 'Attributed to'
    PRIMARY KEY (artwork_id, place_id, relation)
);
CREATE INDEX ON artwork_place (place_id);

-- ---------------------------------------------------------------------
-- 4. Acquisition: parsed from credit_line. DERIVED data, re-derivable.
-- ---------------------------------------------------------------------
CREATE TABLE party (                         -- donors, funds, named collections
    party_id    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name        text NOT NULL,               -- 'H. O. Havemeyer', 'Rogers Fund'
    party_kind  text NOT NULL,               -- 'person','fund','collection','institution'
    constituent_id uuid REFERENCES constituent,   -- when a donor is also a known constituent
    UNIQUE (name, party_kind)
);

CREATE TABLE artwork_acquisition (
    artwork_id      uuid NOT NULL REFERENCES artwork ON DELETE CASCADE,
    seq             smallint NOT NULL,       -- position inside the credit line
    party_id        uuid NOT NULL REFERENCES party,
    mode            text NOT NULL,           -- 'gift','bequest','purchase','fund','collection','exchange'
    year            integer,
    parser_version  text NOT NULL,           -- reprocess when the parser improves
    PRIMARY KEY (artwork_id, seq)
);
CREATE INDEX ON artwork_acquisition (party_id);

-- ---------------------------------------------------------------------
-- 5. Terms: controlled vocabularies (Met tags -> Getty AAT; AIC styles, subjects)
-- ---------------------------------------------------------------------
CREATE TABLE term (
    term_id      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    label        text NOT NULL,
    aat_uri      text UNIQUE,                -- identity by authority, not by spelling
    wikidata_uri text
);

CREATE TABLE artwork_term (
    artwork_id  uuid NOT NULL REFERENCES artwork ON DELETE CASCADE,
    term_id     uuid NOT NULL REFERENCES term,
    term_kind   text NOT NULL,               -- 'subject','style','technique'
    PRIMARY KEY (artwork_id, term_id, term_kind)
);
CREATE INDEX ON artwork_term (term_id);

-- ---------------------------------------------------------------------
-- 6. Provenance (PHASE 2, Chicago only): an ORDERED one-to-many chain
--    Free text in the source; structure is our interpretation.
-- ---------------------------------------------------------------------
CREATE TABLE provenance_event (
    artwork_id  uuid NOT NULL REFERENCES artwork ON DELETE CASCADE,
    seq         smallint NOT NULL,           -- chain order; reorder = renumber (see DDIA refs 16–18)
    party_id    uuid REFERENCES party,       -- NULL when the owner can't be resolved
    owner_text  text NOT NULL,               -- the original fragment, always kept
    start_year  integer,
    end_year    integer,
    PRIMARY KEY (artwork_id, seq)
);
CREATE INDEX ON provenance_event (party_id);
