"""The reader service: the finance report, trips and money per day.

The day is the envelope's time. "Not recorded" is counted apart from zero, for
the congestion surcharge. Only a payload that can't be parsed is an error;
the reader has no other checks.
"""

import collections
import csv
import multiprocessing
import os
import pathlib
import sys
import time

import psycopg

from service import few, reports, source, versions

WORKERS, SLICE = 6, 200_000
FIELDS = ["day", "trips", "total_cents", "surcharge_cents", "surcharge_not_recorded", "parse_errors"]
code = None


def start():
    global code
    code = versions.current()


def envelopes(cur, stored, lo, hi, table="trip_records"):
    """(record id, day, payload) of the stored schema version, for a range of record ids."""
    with cur.copy(f"COPY (SELECT record_id, true_at_ny_local::date, payload FROM {table} WHERE schema_version = {int(stored)} "
                  f"AND record_id BETWEEN '{lo}' AND '{hi}') TO STDOUT") as copy:
        for line in copy:
            rid, day, payload = bytes(line).decode().rstrip("\n").split("\t")
            yield rid, day, bytes.fromhex(payload[3:])


def add(days, day, payload, code):
    d = days[day]
    d[0] += 1
    try:
        total, _, surcharge = code.decode(payload)
    except Exception:
        d[4] += 1
        return
    d[1] += total or 0
    if surcharge is None:
        d[3] += 1
    else:
        d[2] += surcharge


def read(job):
    stored, month, offset, size = job
    days = collections.defaultdict(lambda: [0] * 5)
    with psycopg.connect() as conn, conn.cursor() as cur:
        for _, day, payload in envelopes(cur, stored, f"{month}/{offset + 1:07}", f"{month}/{offset + size:07}"):
            add(days, day, payload, code)
    return dict(days)


def report(stored):
    """{day: [trips, total, surcharge, surcharge not recorded, parse errors]}, money in cents."""
    days = collections.defaultdict(lambda: [0] * 5)
    with multiprocessing.get_context("spawn").Pool(WORKERS, start) as pool:
        for part in pool.imap_unordered(read, [(stored, *s) for s in source.slices(SLICE)]):
            for day, values in part.items():
                days[day] = [a + b for a, b in zip(days[day], values)]
    return dict(sorted(days.items()))


def serve():
    """A reader that keeps running: it reports its version, and reads the walkthrough's records again and again."""
    code, name = versions.current(), os.environ.get("NAME") or "finance-report"
    if os.environ.get("REPORT") != "off":
        reports.start("reader", name, code)
    while True:
        with psycopg.connect(autocommit=True) as conn:
            reports.schema(conn)
            _, total, _, wrong = few.read(conn, code)
        print(f"{name} on {os.environ['SCHEMA']}: total ${total / 100:,.2f}, {wrong} records wrong", flush=True)
        time.sleep(reports.INTERVAL)


def main():
    if sys.argv[1:] == ["serve"]:
        return serve()
    reports.start("reader", os.environ.get("NAME") or "finance-report", versions.current())
    stored = int(os.environ.get("STORED", "1"))
    t = time.perf_counter()
    days = report(stored)
    out = pathlib.Path(f"results/report-stored-{stored}-reader-{os.environ['SCHEMA']}.csv")
    out.parent.mkdir(exist_ok=True)
    with out.open("w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(FIELDS)
        w.writerows([d, *v] for d, v in days.items())
    print(f"read {sum(v[0] for v in days.values()):,} records over {len(days)} days in {time.perf_counter() - t:.0f} s: {out}")


if __name__ == "__main__":
    main()
