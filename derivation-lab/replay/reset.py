"""Return core.trips to its state after load-history: same rows, same size, same statistics.

October's rows sit after every history page, so deleting them leaves empty pages
at the end, which VACUUM gives back. The primary key is rebuilt, because its
emptied pages stay in the file otherwise.
"""

import sys
import time

import psycopg


def main():
    t0 = time.perf_counter()
    with psycopg.connect(autocommit=True) as conn:
        q = lambda sql, *a: conn.execute(sql, a or None)
        max_id, rows, heap, pk = q("SELECT max_trip_id, history_rows, heap_bytes, pk_bytes FROM core.load_state").fetchone()
        ff = q("SELECT fillfactor FROM core.load_state").fetchone()[0]
        q(f"ALTER TABLE core.trips SET (fillfactor = {ff})")      # a window may have lowered it for live trips
        q("DROP INDEX IF EXISTS core.trips_in_progress")          # brief 02's dispatcher index
        q("DROP INDEX IF EXISTS core.trips_written_at")           # the Parquet copy's index
        q("DROP INDEX IF EXISTS core.trips_pickup_at")            # Q2's index
        q("DROP MATERIALIZED VIEW IF EXISTS core.q2_by_hour_zone")
        q("DROP TABLE IF EXISTS core.replay_clock")
        gone = q("DELETE FROM core.trips WHERE trip_id > %s", max_id).rowcount
        # VACUUM stops shrinking the file when another session, an autovacuum for
        # one, asks for the table meanwhile. Then try again; the check below decides.
        for _ in range(5):
            q("VACUUM (TRUNCATE ON, INDEX_CLEANUP ON) core.trips")
            if q("SELECT pg_relation_size('core.trips')").fetchone()[0] - heap < 1000 * 8192:
                break
            time.sleep(2)
        q("REINDEX TABLE core.trips")
        q("ANALYZE core.trips")
        q("CHECKPOINT")
        q("SELECT pg_stat_reset_single_table_counters('core.trips'::regclass)")
        n, h, p = q("SELECT count(*), pg_relation_size('core.trips'), pg_relation_size('core.trips_pkey') FROM core.trips").fetchone()
    spare = (h - heap) // 8192
    print(f"reset: {gone:,} replayed trips deleted, {n:,} history trips left, table {h / 1e6:,.0f} MB, primary key {p / 1e6:,.0f} MB, {time.perf_counter() - t0:.0f} s")
    if n != rows or p != pk:
        sys.exit(f"not the loaded state: expected {rows:,} rows and a {pk:,}-byte primary key, got {n:,} and {p:,}")
    if spare >= 1000 or spare < 0:
        sys.exit(f"not the loaded state: the table has {spare:+,} pages")
    if spare:
        print(f"  {spare} empty pages remain: VACUUM doesn't truncate fewer than 1,000")


if __name__ == "__main__":
    main()
