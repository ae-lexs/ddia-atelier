"""What each form costs to write and to read: one month, protocol v1, profile A.

    python -m measure.costs write WRITER SESSION
    python -m measure.costs read WRITER READER SESSION

The caller has just restarted Postgres. The first run is cold, then WARM more.
Time is wall time around the lab's own writer or reader service, with its six
worker processes already started: every row of the month encoded, stored and
committed, or every record read, decoded and summed. The services open one
connection per slice of 200,000 rows, inside the clock, in every cell alike.
Before each write, and outside the clock, the partition is emptied and a
checkpoint is made. Writes runs/<RUN>/costs/.
"""

import json
import multiprocessing
import os
import pathlib
import statistics
import sys
import time

import psycopg

from measure.steps import STORED
from service import reader, source, writer

MONTH = source.MONTHS[1]
WARM = int(os.environ.get("WARM") or 10)
OUT = pathlib.Path("runs") / os.environ["RUN"] / "costs"


def ready(_):
    time.sleep(0.2)         # long enough for every worker to take one


def pool_of(service, schema):
    os.environ["SCHEMA"] = schema
    pool = multiprocessing.get_context("spawn").Pool(service.WORKERS, service.start)
    pool.map(ready, range(service.WORKERS * 2), chunksize=1)
    return pool


def timed(f):
    t = time.perf_counter()
    result = f()
    return round(time.perf_counter() - t, 3), result


def main():
    what, stored, *rest = sys.argv[1:]
    schema, session = (stored, *rest) if what == "write" else rest
    number, n = STORED[stored], source.height(MONTH)
    slices = [s for s in source.slices(writer.SLICE) if s[0] == MONTH]
    seconds, seen, disk = [], set(), None
    with psycopg.connect(autocommit=True) as conn, pool_of(writer if what == "write" else reader, schema) as pool:
        for _ in range(1 + WARM):
            if what == "write":
                conn.execute(f"TRUNCATE trip_records_{number}")
                conn.execute("CHECKPOINT")
                s, result = timed(lambda: sum(pool.imap_unordered(writer.write, slices)))
            else:
                s, days = timed(lambda: list(pool.imap_unordered(reader.read, [(number, *x) for x in slices])))
                result = tuple(sum(v[i] for part in days for v in part.values()) for i in range(5))
            seconds.append(s)
            seen.add(result)
        if what == "write":
            conn.execute(f"VACUUM ANALYZE trip_records_{number}")
            disk = conn.execute(f"SELECT pg_total_relation_size('trip_records_{number}')").fetchone()[0]
    (result,) = seen        # every run gives the same counts
    if (result if what == "write" else result[0]) != n:
        raise SystemExit(f"{result} records, not {n}")
    OUT.mkdir(parents=True, exist_ok=True)
    name = f"{what}-{stored}" + ("" if what == "write" else f"-reader-{schema}")
    data = {"what": what, "writer": stored, "reader": None if what == "write" else schema, "session": int(session), "month": MONTH, "records": n,
            "result": result, "cold_s": seconds[0], "warm_s": seconds[1:], "disk_bytes": disk}
    (OUT / f"session-{session}-{name}.json").write_text(json.dumps(data) + "\n")
    print(f"session {session} {name}: cold {seconds[0]:.2f} s, warm median {statistics.median(seconds[1:]):.2f} s, max {max(seconds[1:]):.2f} s", flush=True)


if __name__ == "__main__":
    main()
