"""The writer service: one envelope per source row, in the version SCHEMA names.

Replaces whatever that schema version already holds.
"""

import multiprocessing
import os
import time

import psycopg

from service import reports, source, versions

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


def write_all(slices=None, keep=False):
    """Every source row, or only some slices, in the version SCHEMA names. Returns the number written.
    `keep` adds to what that version already holds."""
    number = versions.current().number
    with psycopg.connect(autocommit=True) as conn:
        reports.schema(conn)
        if not keep:
            conn.execute(f"TRUNCATE trip_records_{number}")
        with multiprocessing.get_context("spawn").Pool(WORKERS, start) as pool:
            n = sum(pool.imap_unordered(write, slices or source.slices(SLICE)))
        conn.execute(f"VACUUM ANALYZE trip_records_{number}")
    return n


def main():
    source.check_pins()
    reports.start("writer", os.environ.get("NAME") or "trip-writer", versions.current())
    t = time.perf_counter()
    print(f"wrote {write_all():,} records with version {os.environ['SCHEMA']} in {time.perf_counter() - t:.0f} s")


if __name__ == "__main__":
    main()
