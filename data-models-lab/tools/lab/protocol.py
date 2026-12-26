"""One query file, 1 cold run and 10 warm runs, server-side time: Postgres or Neo4j.

    python -I tools/lab/protocol.py postgres queries/q1_one_artwork.sql
    python -I tools/lab/protocol.py neo4j queries/cypher/c1_one_artwork.cypher

scripts/run-protocol.sh restarts the database container before each file, so
run 1 is cold. Writes logs/protocol/<store>/<file>.json: for every statement,
its time and work in each run, and its result rows from the first run.
(Mongo has the same protocol inside each queries/mongo/m*.js.)

Postgres: each statement runs as EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON);
  time is "Execution Time", work is the rows read by table and index scans.
  BEGIN / COMMIT / ROLLBACK run as they are. Each run uses a new connection,
  so temporary tables start afresh. Result rows come from one more plain run
  of the file, after the timed ones, untimed.
Neo4j: each statement runs as PROFILE; time is the server's
  result_available_after + result_consumed_after, work is the db hits summed
  over the profile tree.
"""

import json
import os
import pathlib
import re
import sys

RUNS = 11
SCANS = {"Seq Scan", "Index Scan", "Index Only Scan", "Bitmap Heap Scan"}
TXN = re.compile(r"(BEGIN|COMMIT|ROLLBACK)\b", re.I)


def sql_statements(path):
    body = "\n".join(l for l in pathlib.Path(path).read_text().splitlines()
                     if not l.lstrip().startswith(("--", "\\")) and l.strip())
    return [s.strip().rstrip(";") for s in body.split(";\n") if s.strip().rstrip(";")]


def cypher_statements(path):
    body = "\n".join(l for l in pathlib.Path(path).read_text().splitlines()
                     if not l.lstrip().startswith("//") and l.strip())
    return [s.strip().rstrip(";") for s in body.split(";\n") if s.strip().rstrip(";")]


def rows_examined(plan):
    rows = 0

    def walk(n):
        nonlocal rows
        if n["Node Type"] in SCANS:
            rows += (n["Actual Rows"] + n.get("Rows Removed by Filter", 0)
                     + n.get("Rows Removed by Index Recheck", 0)) * n["Actual Loops"]
        for c in n.get("Plans", []):
            walk(c)

    walk(plan["Plan"])
    return round(rows)


def jsonable(v):
    return v if isinstance(v, (int, float, str, bool, type(None))) else str(v)


def postgres(path):
    import psycopg
    stmts = sql_statements(path)
    out = [{"statement": s, "runs": []} for s in stmts]
    for _ in range(RUNS):
        with psycopg.connect(autocommit=True) as conn:
            for i, s in enumerate(stmts):
                if TXN.match(s) or s.upper().startswith("SET "):
                    conn.execute(s)
                    out[i]["runs"].append(None)
                    continue
                plan = conn.execute(f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {s}").fetchone()[0][0]
                out[i]["runs"].append({"ms": plan["Execution Time"], "work": rows_examined(plan),
                                       "blocks": plan["Plan"]["Shared Hit Blocks"] + plan["Plan"]["Shared Read Blocks"]})
    with psycopg.connect(autocommit=True) as conn:
        for i, s in enumerate(stmts):
            cur = conn.execute(s)
            if cur.description:
                cols = [d.name for d in cur.description]
                out[i]["result"] = [dict(zip(cols, map(jsonable, r))) for r in cur.fetchall()[:100]]
                out[i]["rows"] = cur.rowcount
    return out


def dbhits(p):
    return (p.get("dbHits", 0) or 0) + sum(dbhits(c) for c in p.get("children", []))


def neo4j(path):
    from neo4j import GraphDatabase
    stmts = cypher_statements(path)
    out = [{"statement": s, "runs": []} for s in stmts]
    driver = GraphDatabase.driver(os.environ["NEO4J_URI"], auth=("neo4j", os.environ["NEO4J_PASSWORD"]),
                                  notifications_min_severity="OFF")   # c5 names a type that does not exist, on purpose
    for k in range(RUNS):
        with driver.session() as session:
            for i, s in enumerate(stmts):
                res = session.run("PROFILE " + s)
                records = [r.data() for r in res]
                summary = res.consume()
                out[i]["runs"].append({"ms": summary.result_available_after + summary.result_consumed_after,
                                       "work": dbhits(summary.profile or {})})
                if k == 0:
                    out[i]["result"] = json.loads(json.dumps(records[:100], default=str))
                    out[i]["rows"] = len(records)
    driver.close()
    return out


def main():
    store, path = sys.argv[1], sys.argv[2]
    result = {"store": store, "file": path, "runs": RUNS,
              "statements": {"postgres": postgres, "neo4j": neo4j}[store](path)}
    dest = pathlib.Path("logs/protocol") / store / (pathlib.Path(path).name + ".json")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n")
    print(f"{path}: {len(result['statements'])} statements x {RUNS} runs -> {dest}")


if __name__ == "__main__":
    main()
