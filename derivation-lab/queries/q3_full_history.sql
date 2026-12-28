-- Q3. Reader: the analyst. Freshness budget: minutes.
-- Tipping on short, toll-free card trips with company, by month, over the whole
-- table. The filters are on columns nobody would index.
SELECT date_trunc('month', pickup_at) AS month,
       count(*) AS trips, avg(tip_amount / fare_amount) AS avg_tip_share, avg(total_amount) AS avg_total
FROM core.trips
WHERE payment_type = 1 AND passenger_count >= 2 AND trip_distance BETWEEN 1 AND 5
  AND tolls_amount = 0 AND fare_amount > 0
GROUP BY month
ORDER BY month;
