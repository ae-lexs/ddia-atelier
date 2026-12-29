-- Q2 from its materialized view (copies/q2_view.sql).
SELECT pickup_hour, pickup_zone, trips, revenue, avg_duration
FROM core.q2_by_hour_zone
ORDER BY pickup_hour, pickup_zone;
