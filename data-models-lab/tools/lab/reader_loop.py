"""Availability during a schema change: run Q1 at a fixed rate until told to stop.

    python -I tools/lab/reader_loop.py <event> pg_doc,pg_core,mongo,neo4j

Each reader is a thread with its own connection that issues one Q1 read every
PERIOD seconds (a closed loop: a read that blocks delays the next one, and its
latency is the block). Each read is tagged with the phase scripts/ledger-event.sh
writes to logs/ledger/<event>.phase (baseline / applying / after), so no clock is
shared across containers. Stops when logs/ledger/<event>.stop appears; writes
logs/ledger/<event>.json: per reader and phase, reads, median and slowest
latency, failures (with their first messages), and reads that returned nothing.

The statements are the stores' own Q1 for the Met anchor (object 45434):
  pg_doc   q1_jsonb_read_model.sql: the JSONB document (reads core.artwork too)
  pg_core  q1_one_artwork.sql Q1b: the document assembled from core.*
  mongo    q1_one_artwork.js m1: find_one on artworks
  neo4j    q1_one_artwork.cypher: the assembled document (its last statement)
"""

import json
import os
import pathlib
import statistics
import sys
import threading
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from protocol import statements  # noqa: E402

PERIOD = 0.1
LEDGER = pathlib.Path("logs/ledger")


def pg(sql):
    import psycopg

    def connect():
        c = psycopg.connect(autocommit=True)
        c.execute("SET search_path = core, raw, public")
        return c
    return connect, lambda c: c.execute(sql).fetchall()


def readers():
    doc = [s for s in statements("queries/postgres/q1_jsonb_read_model.sql", "--") if s.upper().startswith("SELECT")][-1]
    core = [s for s in statements("queries/postgres/q1_one_artwork.sql", "--") if s.upper().startswith("WITH")][-1]
    cy = statements("queries/neo4j/q1_one_artwork.cypher", "//")[-1]

    def mongo():
        from pymongo import MongoClient
        return (lambda: MongoClient(os.environ["MONGO_URI"], serverSelectionTimeoutMS=2000).museum,
                lambda db: [d] if (d := db.artworks.find_one({"source.id": "met", "source.object_id": "45434"})) else [])

    def neo4j():
        from neo4j import GraphDatabase
        return (lambda: GraphDatabase.driver(os.environ["NEO4J_URI"], auth=("neo4j", os.environ["NEO4J_PASSWORD"])),
                lambda d: d.execute_query(cy, database_="neo4j").records)
    return {"pg_doc": lambda: pg(doc), "pg_core": lambda: pg(core), "mongo": mongo, "neo4j": neo4j}


def run(name, make, phase_file, stop_file, out):
    connect, read = make()
    conn, reads = None, []
    while not stop_file.exists():
        t0 = time.monotonic()
        phase = phase_file.read_text().strip()
        try:
            conn = connect() if conn is None else conn
            rows = read(conn)
            reads.append((phase, (time.monotonic() - t0) * 1000, None, len(rows) == 0))
        except Exception as e:  # noqa: BLE001  (a failed read is the measurement)
            reads.append((phase, (time.monotonic() - t0) * 1000, f"{type(e).__name__}: {str(e)[:160]}", False))
            conn = None
        time.sleep(max(0.0, PERIOD - (time.monotonic() - t0)))
    out[name] = reads


def summary(reads):
    s = {}
    for phase in ("baseline", "applying", "after"):
        r = [x for x in reads if x[0] == phase]
        ok = [ms for _, ms, err, _ in r if err is None]
        errs = [err for _, _, err, _ in r if err]
        s[phase] = {"reads": len(r), "median_ms": round(statistics.median(ok), 2) if ok else None,
                    "slowest_ms": round(max(ms for _, ms, _, _ in r), 1) if r else None,
                    "over_1s": sum(1 for _, ms, _, _ in r if ms > 1000), "failed": len(errs),
                    "empty": sum(1 for x in r if x[3]), "first_errors": sorted(set(errs))[:3]}
    return s


def main():
    event, names = sys.argv[1], sys.argv[2].split(",")
    phase_file, stop_file = LEDGER / f"{event}.phase", LEDGER / f"{event}.stop"
    makers, out = readers(), {}
    threads = [threading.Thread(target=run, args=(n, makers[n], phase_file, stop_file, out)) for n in names]
    for t in threads:
        t.start()
    (LEDGER / f"{event}.ready").touch()
    for t in threads:
        t.join()
    result = {"event": event, "period_s": PERIOD, "readers": {n: summary(out[n]) for n in names}}
    (LEDGER / f"{event}.json").write_text(json.dumps(result, indent=1) + "\n")
    for n in names:
        a = result["readers"][n]["applying"]
        print(f"{event} {n}: applying {a['reads']} reads, median {a['median_ms']} ms, slowest {a['slowest_ms']} ms, "
              f"{a['over_1s']} over 1 s, {a['failed']} failed, {a['empty']} empty")


if __name__ == "__main__":
    main()
