-- Q2. Reader: the operations dashboard. Freshness budget: minutes.
-- Trips, revenue (fares) and average duration by pickup hour and zone, over the
-- last 30 replayed days. :'now' is the replayed clock, set by the harness.
SELECT date_trunc('hour', pickup_at) AS pickup_hour, pickup_zone,
       count(*) AS trips, sum(fare_amount) AS revenue, avg(dropoff_at - pickup_at) AS avg_duration
FROM core.trips
WHERE pickup_at > :'now'::timestamp - interval '30 days' AND pickup_at <= :'now'::timestamp
GROUP BY pickup_hour, pickup_zone
ORDER BY pickup_hour, pickup_zone;
