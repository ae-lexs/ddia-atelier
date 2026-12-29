"""The Parquet copy of finished trips, written and read by DuckDB.

A finished trip never changes again, so an export only adds a file. A file's
name ends in the position it reaches: every finished trip written before that
moment is in this file or an earlier one. Publishing is one rename, so the data
and the position can't disagree after a crash.

written_at is the start of the writing transaction, not its commit. A trip can
therefore appear in the table behind a position already passed. An export stops
at the start of the oldest transaction still open, so nothing can.
"""

import datetime as dt
import os
import pathlib
import shutil

ROOT = pathlib.Path("/copy")
THREADS = 3     # what a Postgres scan gets here: one process and two parallel workers
# The export finds its rows by written_at. Candidates; the choice is in docs/method.md.
INDEXES = {"none": None,
           "brin": "CREATE INDEX trips_written_at ON core.trips USING brin (written_at) WITH (autosummarize = on)",
           "btree": "CREATE INDEX trips_written_at ON core.trips (written_at) WHERE dropoff_at IS NOT NULL",
           "recent": "CREATE INDEX trips_written_at ON core.trips (written_at) WHERE dropoff_at IS NOT NULL AND written_at > '{since}'"}
# A transaction's start time is set a moment before other sessions can see it.
MARGIN = "100 milliseconds"
OLDEST_OPEN = f"""SELECT least(now(), min(xact_start)) - interval '{MARGIN}' FROM pg_stat_activity
                  WHERE backend_type = 'client backend' AND pid <> pg_backend_pid()"""


def stamp(t):
    return t.astimezone(dt.timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")


def connect():
    import duckdb
    c = duckdb.connect()
    c.execute(f"SET threads = {THREADS}")
    c.execute("SET TimeZone = 'UTC'")
    c.execute("LOAD postgres")
    c.execute("ATTACH '' AS pg (TYPE postgres, READ_ONLY)")
    return c


def folder(name):
    return ROOT / name


def position(name):
    """The last file's position, or None if there is no copy yet."""
    files = sorted(p.stem.split("-")[1] for p in folder(name).glob("trips-*.parquet"))
    return dt.datetime.strptime(files[-1], "%Y%m%dT%H%M%S.%fZ").replace(tzinfo=dt.timezone.utc) if files else None


def write(duck, since, until, path):
    after = f"AND written_at >= '{since.isoformat()}'" if since else ""
    sql = f"SELECT * FROM core.trips WHERE dropoff_at IS NOT NULL {after} AND written_at < '{until.isoformat()}'".replace("'", "''")
    return duck.execute(f"COPY (FROM postgres_query('pg', '{sql}')) TO '{path}' (FORMAT parquet)").fetchone()[0]


def export(conn, duck, name):
    """Everything finished since the last position: (rows, bytes, position)."""
    since = position(name)
    until = conn.execute(OLDEST_OPEN).fetchone()[0]     # before the export's own snapshot is taken
    if since and until <= since:
        return 0, 0, since
    tmp = folder(name) / "next.tmp"
    rows = write(duck, since, until, tmp)
    size = tmp.stat().st_size
    os.replace(tmp, folder(name) / f"trips-{stamp(until)}.parquet")
    return rows, size, until


def create(conn, duck, name):
    """The whole copy, from the table alone."""
    if folder(name).exists():
        shutil.rmtree(folder(name))
    folder(name).mkdir(parents=True)
    return export(conn, duck, name)


def text(q, now, name):
    import reads
    return reads.text(q, now).replace("core.trips", f"read_parquet('{folder(name)}/trips-*.parquet')")


def reconcile(conn, duck, name):
    """Finished trips and their fares, in the copy and in the table."""
    files = f"read_parquet('{folder(name)}/trips-*.parquet')"
    n, ids, cents = duck.execute(f"SELECT count(*), count(DISTINCT trip_id), (sum(fare_amount) * 100)::BIGINT FROM {files}").fetchone()
    want = conn.execute("SELECT count(*), count(*), (sum(fare_amount) * 100)::bigint FROM core.trips WHERE dropoff_at IS NOT NULL").fetchone()
    return {"copy": [n, ids, cents], "table": list(want), "ok": (n, ids, cents) == want}


def skipped(conn, marks):
    """How many trips an export up to now() would have skipped: written before each
    export began, but not yet committed when it looked. marks: (now, snapshot)."""
    return [conn.execute("SELECT count(*) FROM core.trips WHERE dropoff_at IS NOT NULL AND written_at < %s AND written_at > %s::timestamptz - interval '10 minutes' "
                         "AND NOT pg_visible_in_snapshot(xmin::text::xid8, %s::pg_snapshot)", (t, t, snap)).fetchone()[0] for t, snap in marks]
