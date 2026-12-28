"""Create core.trips and bulk-load the older months as finished trips.

    load_history.py FILLFACTOR [MONTHS]    MONTHS: only the last N history months (tests)

One transaction, one COPY per month in pickup order, WITH FREEZE: the pages are
written frozen and all-visible, so a later VACUUM skips them. Without it,
VACUUM would advertise the few free bytes at the end of every history page, and
October's inserts would land there instead of on new pages. The primary key is
built after the load.
"""

import pathlib
import sys
import time

sys.path.append("/lab/ingest")
import psycopg  # noqa: E402
import trips  # noqa: E402


def main():
    ff = int(sys.argv[1])
    months = trips.HISTORY[-int(sys.argv[2]):] if len(sys.argv) > 2 and sys.argv[2] else trips.HISTORY
    if not 10 <= ff <= 100:
        sys.exit("FILLFACTOR must be between 10 and 100")
    t0 = time.perf_counter()
    next_id, cents = 1, 0
    with psycopg.connect() as conn:
        cur = conn.cursor()
        cur.execute(pathlib.Path("/lab/postgres/schema.sql").read_text().replace("{fillfactor}", str(ff)))
        for m in months:
            df, fares = trips.prepared(m)
            cents += fares
            trips.copy_rows(cur, df.with_columns(trips.pl.col("trip_id") + next_id - 1), ", FREEZE")
            next_id += df.height
            print(f"{m}: {df.height:,} trips, {time.perf_counter() - t0:.0f} s", flush=True)
        cur.execute("ALTER TABLE core.trips ADD PRIMARY KEY (trip_id)")
    with psycopg.connect(autocommit=True) as conn:
        conn.execute("VACUUM (ANALYZE) core.trips")
        n, fare = conn.execute("SELECT count(*), (sum(fare_amount) * 100)::bigint FROM core.trips").fetchone()
        if (n, fare) != (next_id - 1, cents):
            sys.exit(f"loaded {n:,} trips with {fare} cents of fares, the source has {next_id - 1:,} and {cents}")
        conn.execute("""INSERT INTO core.load_state (fillfactor, months, history_rows, max_trip_id, heap_bytes, pk_bytes)
                        SELECT %s, %s, %s, %s, pg_relation_size('core.trips'), pg_relation_size('core.trips_pkey')""",
                     (ff, len(months), n, n))
        heap, pk = conn.execute("SELECT heap_bytes, pk_bytes FROM core.load_state").fetchone()
        conn.execute("CHECKPOINT")
    print(f"fillfactor {ff}: {n:,} trips match the source on count and total fare; "
          f"table {heap / 1e6:,.0f} MB, primary key {pk / 1e6:,.0f} MB, {time.perf_counter() - t0:.0f} s")


if __name__ == "__main__":
    main()
