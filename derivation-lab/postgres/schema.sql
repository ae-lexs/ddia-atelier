-- The source of truth: one row per trip. {fillfactor} is filled in by
-- ingest/load_history.py. The primary key is added after the bulk load and is
-- the only index.
CREATE SCHEMA IF NOT EXISTS core;
DROP TABLE IF EXISTS core.trips;
CREATE TABLE core.trips (
    -- known when the trip starts: written by the INSERT
    trip_id               bigint      NOT NULL,   -- surrogate, assigned in pickup order
    pickup_at             timestamp   NOT NULL,   -- New York local time, as published
    written_at            timestamptz NOT NULL DEFAULT now(),   -- wall clock of the last write
    vendor_id             smallint    NOT NULL,
    pickup_zone           smallint    NOT NULL,
    passenger_count       smallint,               -- assumed known at the start
    request_source        text,
    -- known when it ends: NULL until the UPDATE. In progress = dropoff_at IS NULL
    dropoff_at            timestamp,
    dropoff_zone          smallint,
    rate_code             smallint,
    payment_type          smallint,
    store_and_fwd         boolean,
    trip_distance         numeric(9,2),
    fare_amount           numeric(10,2),
    extra                 numeric(10,2),
    mta_tax               numeric(10,2),
    tip_amount            numeric(10,2),
    tolls_amount          numeric(10,2),
    improvement_surcharge numeric(10,2),
    total_amount          numeric(10,2),
    congestion_surcharge  numeric(10,2),
    airport_fee           numeric(10,2),
    cbd_congestion_fee    numeric(10,2)
) WITH (fillfactor = {fillfactor});

-- What load-history left behind, so reset-replay can return to it.
DROP TABLE IF EXISTS core.load_state;
CREATE TABLE core.load_state (
    fillfactor int, months int, history_rows bigint, max_trip_id bigint,
    heap_bytes bigint, pk_bytes bigint, loaded_at timestamptz DEFAULT now()
);
