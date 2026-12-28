"""The measured size of an in-progress row and a finished row, and the fillfactor they imply.

October's trips go into a temporary table twice, as they look when they start
and when they end; pageinspect reads the tuple lengths. Everything is rolled back.
"""

import sys

sys.path.append("/lab/ingest")
import psycopg  # noqa: E402
import trips  # noqa: E402

PAGE, PAGE_HEADER, LINE_POINTER = 8192, 24, 4


def sizes(cur, df, start_only):
    cur.execute("CREATE TEMP TABLE probe (LIKE core.trips INCLUDING DEFAULTS) ON COMMIT DROP")
    cols = ["trip_id", *trips.START_COLS, *([] if start_only else trips.END_COLS)]
    with cur.copy(f"COPY probe ({', '.join(cols)}) FROM STDIN (FORMAT csv)") as c:
        c.write(df.select(cols).write_csv(include_header=False).encode())
    # A tuple takes its length rounded up to 8 bytes.
    r = cur.execute("""SELECT count(*), avg(l), percentile_disc(array[.05, .5, .95]) WITHIN GROUP (ORDER BY l), max(l)
                       FROM (SELECT (i.lp_len + 7) / 8 * 8 AS l
                             FROM generate_series(0, pg_relation_size('probe') / 8192 - 1) p,
                                  heap_page_items(get_raw_page('probe', p::int)) i WHERE i.lp_len > 0) x""").fetchone()
    cur.execute("DROP TABLE probe")
    return r[0], float(r[1]), r[2], r[3]


def main():
    df, _ = trips.prepared(trips.LIVE)
    df = df.gather_every(20)      # every 20th trip of the month
    with psycopg.connect() as conn:
        cur = conn.cursor()
        cur.execute("CREATE EXTENSION IF NOT EXISTS pageinspect")
        n, a, qa, ma = sizes(cur, df, True)
        _, b, qb, mb = sizes(cur, df, False)
        conn.rollback()
    room = PAGE - PAGE_HEADER
    print(f"{n:,} October trips, bytes per row on the page (8-byte aligned)")
    print(f"  in progress: mean {a:.1f}, p5/p50/p95 {qa}, max {ma}")
    print(f"  finished:    mean {b:.1f}, p5/p50/p95 {qb}, max {mb}")
    # At the worst moment the page holds every finished row, each behind a redirect
    # pointer, plus the old version of the last trip to end.
    fit = int((room - a) // (b + 2 * LINE_POINTER))
    used = PAGE_HEADER + fit * (a + LINE_POINTER)
    print(f"  finished rows that fit: ({room} - {a:.1f}) / ({b:.1f} + {2 * LINE_POINTER}) = {fit}")
    print(f"  the page may be filled with {fit} in-progress rows: {PAGE_HEADER} + {fit} x ({a:.1f} + {LINE_POINTER}) = {used:.0f} bytes = {100 * used / PAGE:.1f}% of {PAGE}")


if __name__ == "__main__":
    main()
