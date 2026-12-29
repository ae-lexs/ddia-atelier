# Walk through every option by hand

Build each option in ADR-001's table yourself, one at a time, and watch the query change. Nothing here is a measured result: it is one session on an idle table.

About 30 minutes, once the trips are loaded. On a clean clone, first run `make up`, `make fetch-data` and `make load-history`.

**What it changes:** `make reset-replay`, in steps 0 and 8, deletes October's replayed trips and drops the lab's indexes and view. May to September stay loaded, and `runs/` and `reports/` aren't touched.

## What was built

| In the ADR | What it is | Where it is defined |
|---|---|---|
| Dispatcher index | `trips_in_progress`: an index on `pickup_zone`, only for trips with no drop-off | `replay/replay.py`, `--dispatcher-index` |
| Pickup index | `trips_pickup_at`: a tiny BRIN index on `pickup_at` | `replay/replay.py`, `--pickup-index` |
| More `work_mem` | A setting on the dashboard's connection. Nothing is stored | `replay/replay.py`, `--dashboard-work-mem` |
| View | `core.q2_by_hour_zone`: the dashboard's answer, stored as a table | `copies/q2_view.sql` |
| Parquet copy | Finished trips in files outside Postgres, read by DuckDB | `copies/parquet.py` |

"Both indexes" means the first two. The chosen design is both indexes plus the view:

```mermaid
flowchart LR
    W["Live trips<br/>insert, then update"] --> T[("core.trips<br/>source of truth")]
    T --- I1["trips_in_progress<br/>kept inside every write"]
    T --- I2["trips_pickup_at<br/>kept inside every write"]
    I2 -- "finds the last 30 days" --> V[("q2_by_hour_zone<br/>rebuilt on a schedule")]
    T --> V
    I1 --> D["Dispatcher, Q1"]
    V --> B["Dashboard, Q2"]
    T --> A["Analyst, Q3"]
```

## 0. Start from a clean table

Run nothing else in the lab meanwhile. From `derivation-lab/`:

```sh
make up
make reset-replay
docker compose run --rm -T tools python -I replay/replay.py --name walkthrough --rate 2000 --minutes 1 --seed-only
make psql
```

The third command stops the city at 18:00 on 1 October, with trips still in progress. Only the primary key exists now. In `psql`:

```sql
\timing on
\set now '2026-10-01 18:00'
\di+ core.*
```

`\di+ core.*` lists the indexes with their sizes. Run it again whenever you want to see what exists.

## 1. The dispatcher, with no index

```sql
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT pickup_zone, count(*) AS trips
FROM core.trips
WHERE dropoff_at IS NULL
GROUP BY pickup_zone
ORDER BY trips DESC, pickup_zone;
```

**Look for** `Seq Scan` and `Rows Removed by Filter`: it reads the whole table to find 3,650 trips.

## 2. Add the dispatcher index

```sql
CREATE INDEX trips_in_progress ON core.trips (pickup_zone) WHERE dropoff_at IS NULL;
ANALYZE core.trips;
```

Run step 1's query again.

**Look for** `trips_in_progress` in the plan, and how few buffers it needs.
**Who pays:** every trip that ends. Its update can no longer take the cheap path ([UPDATE-PATH.md](UPDATE-PATH.md)).

## 3. The dashboard, with no help

```sql
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT date_trunc('hour', pickup_at) AS pickup_hour, pickup_zone,
       count(*) AS trips, sum(fare_amount) AS revenue, avg(dropoff_at - pickup_at) AS avg_duration
FROM core.trips
WHERE pickup_at > :'now'::timestamp - interval '30 days' AND pickup_at <= :'now'::timestamp
GROUP BY pickup_hour, pickup_zone
ORDER BY pickup_hour, pickup_zone;
```

**Look for** the sequential scan again. It reads five months to keep one.

## 4. Add the pickup index

```sql
CREATE INDEX trips_pickup_at ON core.trips USING brin (pickup_at);
ANALYZE core.trips;
```

Run step 3's query again.

**Look for** `Bitmap Heap Scan`, and compare the time on that line with the total. Finding the trips is now cheap; grouping and sorting them is what's left.
**Compare the sizes** with `\di+ core.*`: this index is tiny because it only keeps the earliest and latest pickup of each block of pages.

This is the ADR's "both indexes".

## 5. More memory for the sort

```sql
SET work_mem = '512MB';
```

Run step 3's query again, then `RESET work_mem;`.

**Look for** what happens to `Disk:` and to the parallel workers. Try `64MB` too: more memory isn't always faster.

## 6. The view

```sql
CREATE MATERIALIZED VIEW core.q2_by_hour_zone AS
SELECT date_trunc('hour', pickup_at) AS pickup_hour, pickup_zone,
       count(*) AS trips, sum(fare_amount) AS revenue, avg(dropoff_at - pickup_at) AS avg_duration
FROM core.trips
WHERE pickup_at > timestamp '2026-10-01 18:00' - interval '30 days' AND pickup_at <= timestamp '2026-10-01 18:00'
GROUP BY 1, 2;
CREATE UNIQUE INDEX q2_by_hour_zone_key ON core.q2_by_hour_zone (pickup_hour, pickup_zone);
```

Read it, as the dashboard does:

```sql
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT * FROM core.q2_by_hour_zone ORDER BY pickup_hour, pickup_zone;
SELECT * FROM core.q2_by_hour_zone LIMIT 5;
```

Now make it stale. This ends the trip that has been in progress longest, then undoes it. The `UPDATE` can take several seconds, because finding that trip is slow; it isn't stuck.

```sql
SELECT sum(trips) AS trips, count(avg_duration) AS groups_with_a_duration, sum(revenue) AS revenue FROM core.q2_by_hour_zone;
BEGIN;
UPDATE core.trips SET dropoff_at = pickup_at + interval '20 minutes', fare_amount = 1000
WHERE trip_id = (SELECT min(trip_id) FROM core.trips WHERE dropoff_at IS NULL);
SELECT sum(revenue) AS revenue FROM core.q2_by_hour_zone;
ROLLBACK;
```

**Look for** the revenue that didn't change: the table moved on and the view didn't. Then pay for the refresh:

```sql
REFRESH MATERIALIZED VIEW CONCURRENTLY core.q2_by_hour_zone;
```

**Who pays:** whoever runs the schedule, on every refresh, read or not. The lab's version is `copies/q2_view.sql`. It takes the time from a one-row table, because a view can't take a parameter.

This is the chosen design: both indexes and the view.

## 7. The Parquet copy

Leave `psql` with `\q`. This exports every finished trip, then asks Q2 and Q3 of the files:

```sh
docker compose run --rm -T tools python - <<'PY'
import datetime, sys, time
sys.path[:0] = ["copies", "measure"]
import psycopg, parquet
now = datetime.datetime(2026, 10, 1, 18)
with psycopg.connect(autocommit=True) as conn:
    duck = parquet.connect()
    t = time.perf_counter()
    rows, size, _ = parquet.create(conn, duck, "walkthrough")
    print(f"export: {rows:,} trips, {size / 1e6:,.0f} MB, {time.perf_counter() - t:.1f} s")
    for q in ("q2", "q3"):
        t = time.perf_counter()
        n = len(duck.execute(parquet.text(q, now, "walkthrough")).fetchall())
        print(f"{q}: {n:,} rows, {time.perf_counter() - t:.2f} s")
    print(parquet.reconcile(conn, duck, "walkthrough"))
PY
```

**Look for** `'ok': True`: the copy and the table hold the same trips and fares. Nothing but that comparison would tell you if one were missing.

### Explore the files in DuckDB's own shell (optional)

DuckDB also has a shell, much like `psql`. This downloads it into a throwaway container, about 24 MB, and opens it:

```sh
docker compose run --rm -it tools uv tool run --from duckdb-cli==2.0.1 duckdb
```

Point it at the files. Nothing is loaded: this is a plain view, so every question reads the files.

```sql
.timer on
CREATE VIEW trips AS FROM read_parquet('/copy/walkthrough/trips-*.parquet');
SELECT count(*) FROM trips;
```

**Look for** the time. It counts 18 million trips in milliseconds, because each Parquet file stores its own row counts.

How much space does each column take?

```sql
SELECT path_in_schema AS column_name, round(sum(total_compressed_size) / 1e6, 1) AS mb
FROM parquet_metadata('/copy/walkthrough/trips-*.parquet')
GROUP BY column_name
ORDER BY mb DESC;
```

**Look for** `written_at` at the bottom and `trip_id` near the top. The history was loaded in bulk, so `written_at` repeats and costs almost nothing. Every `trip_id` is different.

The analyst's question, Q3, without one of its averages:

```sql
SELECT date_trunc('month', pickup_at) AS month,
       count(*) AS trips, avg(tip_amount / fare_amount) AS avg_tip_share
FROM trips
WHERE payment_type = 1 AND passenger_count >= 2 AND trip_distance BETWEEN 1 AND 5
  AND tolls_amount = 0 AND fare_amount > 0
GROUP BY month
ORDER BY month;
```

**Run it twice.** In a new shell, the first run can take 10 seconds or more. The cause isn't known yet.
**Look for** `real` and `user` + `sys` on the second run: the time you waited, and the time all the cores worked. Then add up the sizes of the 7 columns it uses. DuckDB can skip the other 16.
**Who pays:** the machine's other users, for the cores; and anyone who wants one whole trip, which is spread over 23 columns.

A question nobody planned for, the busiest hours:

```sql
SELECT hour(pickup_at) AS hour, count(*) AS trips, bar(count(*), 0, 1500000, 40) AS chart
FROM trips
GROUP BY hour
ORDER BY hour;
```

Leave with `.quit`.

## 8. Put everything back

```sh
make reset-replay
```

It drops both indexes and the view, and deletes October's trips. The next measured window rebuilds what it needs. The Parquet files stay in the lab's Docker volume, in `/copy/walkthrough`; running step 7 again replaces them.

## References

- PostgreSQL, partial indexes. <https://www.postgresql.org/docs/current/indexes-partial.html>
- PostgreSQL, BRIN indexes. <https://www.postgresql.org/docs/current/brin.html>
- PostgreSQL, `REFRESH MATERIALIZED VIEW`. <https://www.postgresql.org/docs/current/sql-refreshmaterializedview.html>
- DuckDB, command-line client. <https://duckdb.org/docs/stable/clients/cli/overview>
- DuckDB, reading Parquet files. <https://duckdb.org/docs/stable/data/parquet/overview>

## Changelog

- **2026-12-29**: Step 7: run the analyst's question twice, because the first run can be slow.
- **2026-12-29**: Step 7 continues in DuckDB's own shell.
- **2026-12-29**: Time, first commands and what it changes, at the top; References.
- **2026-12-29**: Trips in progress corrected to 3,650; a note about the slow `UPDATE`.
- **2026-12-29**: Added.
