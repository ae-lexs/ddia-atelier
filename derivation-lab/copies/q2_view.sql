-- The dashboard's copy: Q2's answer, stored. A view can't take a parameter, so
-- the replayed clock comes from a one-row table, set just before each refresh.
CREATE TABLE core.replay_clock (now timestamp NOT NULL);
INSERT INTO core.replay_clock VALUES ('{now}');
CREATE MATERIALIZED VIEW core.q2_by_hour_zone AS
SELECT date_trunc('hour', pickup_at) AS pickup_hour, pickup_zone,
       count(*) AS trips, sum(fare_amount) AS revenue, avg(dropoff_at - pickup_at) AS avg_duration
FROM core.trips
WHERE pickup_at > (SELECT now FROM core.replay_clock) - interval '30 days'
  AND pickup_at <= (SELECT now FROM core.replay_clock)
GROUP BY 1, 2;
-- REFRESH ... CONCURRENTLY needs a unique index; without it a refresh blocks the readers.
CREATE UNIQUE INDEX q2_by_hour_zone_key ON core.q2_by_hour_zone (pickup_hour, pickup_zone);
ANALYZE core.q2_by_hour_zone;
