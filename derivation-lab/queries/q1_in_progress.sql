-- Q1. Reader: the dispatcher. Freshness budget: seconds.
-- Trips in progress now, by pickup zone.
SELECT pickup_zone, count(*) AS trips
FROM core.trips
WHERE dropoff_at IS NULL
GROUP BY pickup_zone
ORDER BY trips DESC, pickup_zone;
