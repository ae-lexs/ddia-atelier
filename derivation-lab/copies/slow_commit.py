"""Force the case the export must survive: a trip written before the export's
position but committed after it. Leaves two extra trips; run reset-replay next.

    slow_commit.py [OUT]
"""

import datetime as dt
import json
import pathlib
import sys

sys.path.append("/lab/copies")
import parquet
import psycopg

NAME = "slow-commit"


def main():
    main_, slow = psycopg.connect(autocommit=True), psycopg.connect()
    duck = parquet.connect()
    cols = [r[0] for r in main_.execute("SELECT attname FROM pg_attribute WHERE attrelid = 'core.trips'::regclass AND attnum > 0 ORDER BY attnum")]
    top = main_.execute("SELECT max(trip_id) FROM core.trips").fetchone()[0]
    rest = [c for c in cols if c not in ("trip_id", "written_at")]
    add = lambda conn, i: conn.execute(f"INSERT INTO core.trips (trip_id, {', '.join(rest)}) SELECT {top + i}, {', '.join(rest)} FROM core.trips WHERE trip_id = 1")
    folder = parquet.folder(NAME)
    folder.mkdir(parents=True, exist_ok=True)
    start = main_.execute("SELECT now()").fetchone()[0]
    parquet.write(duck, start, start, folder / f"trips-{parquet.stamp(start)}.parquet")     # an empty file: the position

    add(slow, 1)                                                    # written, not committed
    add(main_, 2)                                                   # written later, committed first
    # An export up to now() moves its position past the uncommitted trip.
    naive = lambda since: main_.execute("SELECT array_agg(trip_id - %s ORDER BY trip_id), now() FROM core.trips WHERE dropoff_at IS NOT NULL AND written_at >= %s AND written_at < now()", (top, since)).fetchone()
    n1, at = naive(start)
    g1 = parquet.export(main_, duck, NAME)[0]
    slow.commit()
    n2, _ = naive(at)
    main_.execute("SELECT pg_sleep(.3)")
    g2 = parquet.export(main_, duck, NAME)[0]
    ids = [r[0] - top for r in duck.execute(f"SELECT trip_id FROM read_parquet('{folder}/trips-*.parquet') WHERE written_at >= ? ORDER BY 1", [start]).fetchall()]
    out = {"up_to_now": {"first_export": n1 or [], "second_export": n2 or [], "skipped": sorted({1, 2} - set(n1 or []) - set(n2 or []))},
           "up_to_the_oldest_open_transaction": {"first_export_rows": g1, "second_export_rows": g2, "in_the_copy": ids, "skipped": sorted({1, 2} - set(ids))}}
    print(json.dumps(out))
    if len(sys.argv) > 1:
        pathlib.Path(sys.argv[1]).write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
