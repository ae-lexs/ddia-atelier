"""The writer service: one envelope per source row, in the version SCHEMA names.

Replaces whatever that schema version already holds.
"""

import multiprocessing
import time

import psycopg

from service import source, versions

WORKERS, SLICE = 6, 200_000
code = None


def start():
    global code
    code = versions.current()


def lines(df, code):
    """COPY text lines: record id, schema version, time, payload."""
    for rid, total, fare, surcharge, vendor, payment, pickup, dropoff in df.iter_rows():
        payload = code.encode(total, fare, surcharge, vendor, payment, pickup, dropoff)
        yield f"{rid}\t{code.number}\t{dropoff}\t\\\\x{payload.hex()}\n"


def write(job, table="trip_records"):
    df = source.rows(*job)
    with psycopg.connect() as conn, conn.cursor() as cur:
        with cur.copy(f"COPY {table} (record_id, schema_version, true_at_ny_local, payload) FROM STDIN") as copy:
            copy.write("".join(lines(df, code)))
    return df.height


def main():
    source.check_pins()
    number = versions.current().number
    with psycopg.connect(autocommit=True) as conn:
        if not conn.execute("SELECT to_regclass('trip_records')").fetchone()[0]:
            conn.execute(open("postgres/schema.sql").read())
        conn.execute(f"TRUNCATE trip_records_{number}")
        t = time.perf_counter()
        with multiprocessing.get_context("spawn").Pool(WORKERS, start) as pool:
            n = sum(pool.imap_unordered(write, source.slices(SLICE)))
        print(f"wrote {n:,} records as schema version {number} in {time.perf_counter() - t:.0f} s")
        conn.execute(f"VACUUM ANALYZE trip_records_{number}")


if __name__ == "__main__":
    main()
