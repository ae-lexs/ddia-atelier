-- The store: one table of envelopes. Postgres never looks inside the payload.
-- One partition per schema version, so that one version can be emptied alone.
-- 1: version 1. 2: brief 01's variants, and the writer of both forms. 3: the writer of the new form only.
CREATE TABLE IF NOT EXISTS trip_records (
    record_id         text      NOT NULL,
    schema_version    smallint  NOT NULL,
    -- When the fact was true: the drop-off, when the charge is final.
    true_at_ny_local  timestamp NOT NULL,
    payload           bytea     NOT NULL,
    PRIMARY KEY (schema_version, record_id)
) PARTITION BY LIST (schema_version);

COMMENT ON COLUMN trip_records.record_id IS
    'A row in a pinned source file: month/position, from 1. Not a trip: one trip can be two rows.';
COMMENT ON COLUMN trip_records.true_at_ny_local IS
    'Drop-off, New York local time without a zone, as published by the TLC. Not UTC.';

CREATE TABLE IF NOT EXISTS trip_records_1 PARTITION OF trip_records FOR VALUES IN (1);
CREATE TABLE IF NOT EXISTS trip_records_2 PARTITION OF trip_records FOR VALUES IN (2);
CREATE TABLE IF NOT EXISTS trip_records_3 PARTITION OF trip_records FOR VALUES IN (3);

-- What each running service last said about itself. One row per running copy of a service.
CREATE TABLE IF NOT EXISTS service_reports (
    name         text        NOT NULL,
    instance     text        NOT NULL,
    role         text        NOT NULL CHECK (role IN ('reader', 'writer')),
    version      text        NOT NULL,
    -- The money fields this service reads or writes: 'old', 'new' or 'old and new'.
    forms        text        NOT NULL,
    reported_at  timestamptz NOT NULL,
    PRIMARY KEY (name, instance)
);

-- The walkthrough's store: the nine golden records, apart from trip_records.
CREATE TABLE IF NOT EXISTS few_records (
    record_id  text  PRIMARY KEY,
    writer     text  NOT NULL,
    payload    bytea NOT NULL
);
