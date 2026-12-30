-- The store: one table of envelopes. Postgres never looks inside the payload.
-- One partition per schema version, so that one version can be emptied alone.
CREATE TABLE trip_records (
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

CREATE TABLE trip_records_1 PARTITION OF trip_records FOR VALUES IN (1);
CREATE TABLE trip_records_2 PARTITION OF trip_records FOR VALUES IN (2);
