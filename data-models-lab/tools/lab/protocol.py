"""One query file, one store: 11 timing runs, then one profiling run.

    python -I tools/lab/protocol.py postgres queries/postgres/q1_one_artwork.sql
    python -I tools/lab/protocol.py mongo    queries/mongo/q1_one_artwork.js
    python -I tools/lab/protocol.py neo4j    queries/neo4j/q1_one_artwork.cypher

scripts/run-protocol.sh restarts the database container before each file, so
run 1 is cold. Writes logs/protocol/<store>/<file>.json: for every unit (a SQL
or Cypher statement, a Mongo step), its time in each run, its work, and its
result rows from the first run.

Timing is the same for all three stores: this harness, the store's Python
driver, and time.perf_counter() around sending the query and reading every
result row. No instrumentation: Postgres runs the plain statement, Mongo the
plain find / aggregate / update, Neo4j the plain Cypher (no PROFILE). The
connection is opened before the clock starts.
  Postgres: a new connection per run (q6_rename_party.sql uses temporary tables).
  Mongo:    the operations the .js file printed in LAB_SPEC mode
            (logs/protocol/mongo/<file>.spec), replayed with pymongo. m3b runs
            twice: its three finds with the keys precomputed, and end to end,
            the finds plus the client work that derives the next keys.
  Neo4j:    one session per run; each statement in its own auto-commit transaction.

The profiling run comes after the timing runs and measures work only:
  Postgres: EXPLAIN (ANALYZE, BUFFERS), rows read by table and index scans.
  Mongo:    the explain command (executionStats), documents and keys examined.
  Neo4j:    PROFILE, db hits summed over the plan.
"""

import json
import os
import pathlib
import re
import sys
import time

RUNS = 11
SCANS = {"Seq Scan", "Index Scan", "Index Only Scan", "Bitmap Heap Scan"}
PLAIN = re.compile(r"(BEGIN|COMMIT|ROLLBACK|SET)\b", re.I)   # profiled as they are, not EXPLAINed


def statements(path, comment):
    body = "\n".join(l for l in pathlib.Path(path).read_text().splitlines()
                     if not l.lstrip().startswith((comment, "\\")) and l.strip())
    return [s.strip().rstrip(";") for s in body.split(";\n") if s.strip().rstrip(";")]


def clock(fn):
    t = time.perf_counter()
    out = fn()
    return out, (time.perf_counter() - t) * 1000


def jsonable(rows):
    return json.loads(json.dumps(rows[:100], default=str))


# --- Postgres ---------------------------------------------------------------------------------

def rows_examined(plan):
    def walk(n):
        own = 0
        if n["Node Type"] in SCANS:
            own = (n["Actual Rows"] + n.get("Rows Removed by Filter", 0)
                   + n.get("Rows Removed by Index Recheck", 0)) * n["Actual Loops"]
        return own + sum(walk(c) for c in n.get("Plans", []))
    return round(walk(plan["Plan"]))


def postgres(path):
    import psycopg
    units = [{"text": s, "ms": []} for s in statements(path, "--")]
    for k in range(RUNS):
        with psycopg.connect(autocommit=True) as conn:
            for u in units:
                def run():
                    cur = conn.execute(u["text"])
                    return ([d.name for d in cur.description], cur.fetchall()) if cur.description else None
                out, ms = clock(run)
                u["ms"].append(ms)
                if k == 0 and out:
                    cols, rows = out
                    u["rows"], u["result"] = len(rows), jsonable([dict(zip(cols, r)) for r in rows])
    with psycopg.connect(autocommit=True) as conn:   # profiling
        for u in units:
            if PLAIN.match(u["text"]):
                conn.execute(u["text"])
                continue
            plan = conn.execute(f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {u['text']}").fetchone()[0][0]
            u["work"] = {"rows": rows_examined(plan)}
    return units


# --- Mongo ------------------------------------------------------------------------------------

def mongo_explain(db, o):
    coll, a, kw, name = o["coll"], o["args"], o["kw"], o["op"]
    if name in ("find", "find_one"):
        cmd = {"find": coll, "filter": a[0], **({"projection": a[1]} if len(a) > 1 else {}),
               **({"limit": 1} if name == "find_one" else {})}
    elif name == "aggregate":
        cmd = {"aggregate": coll, "pipeline": a[0], "cursor": {}}
    elif name in ("update_one", "update_many"):
        cmd = {"update": coll, "updates": [{"q": a[0], "u": a[1], "multi": name == "update_many",
                                             **({"arrayFilters": kw["array_filters"]} if "array_filters" in kw else {})}]}
    elif name == "delete_one":
        cmd = {"delete": coll, "deletes": [{"q": a[0], "limit": 1}]}
    else:
        return None   # insert_one has no explain
    return db.command({"explain": cmd, "verbosity": "executionStats"})


def examined(ex):
    docs = keys = 0

    def walk(o):
        nonlocal docs, keys
        if isinstance(o, dict):
            docs += o.get("totalDocsExamined", 0)
            keys += o.get("totalKeysExamined", 0)
            o = list(o.values())
        if isinstance(o, list):
            for v in o:
                walk(v)
    walk(ex)
    return docs, keys


def m3b_end_to_end(db, ops):
    """m3b as the application runs it, mirroring (b) in q3_two_hops.js: find the
    anchor, derive its edges, find the works sharing them, derive theirs, find again."""
    anchor_q, edge_proj = ops[0]["args"]

    def by_edges(docs):
        c, p = set(), set()
        for d in docs:
            c.update(x["key"] for x in d["constituents"] if not x.get("is_anonymous"))
            p.update(x["party_key"] for x in d["acquisition"] if x["party_kind"] in ("person", "collection"))
        return {"$or": [{"constituents.key": {"$in": list(c)}}, {"acquisition.party_key": {"$in": list(p)}}]}

    anchor = db.artworks.find_one(anchor_q, edge_proj)
    hop1 = list(db.artworks.find(by_edges([anchor]), edge_proj))
    hop1ids = {d["_id"] for d in hop1}
    hop2 = list(db.artworks.find(by_edges(hop1), {"_id": 1}))
    return {"hop1_works": len(hop1ids - {anchor["_id"]}), "hop2_new_works": sum(d["_id"] not in hop1ids for d in hop2)}


def mongo(path):
    from bson import json_util
    from pymongo import MongoClient
    spec = pathlib.Path("logs/protocol/mongo") / (pathlib.Path(path).name + ".spec")
    units = [dict(json_util.loads(l[5:]), ms=[]) for l in spec.read_text().splitlines() if l.startswith("SPEC ")]
    for u in list(units):   # m3b twice: its round trips with the keys known, and end to end
        if u["step"].startswith("m3b"):
            u["step"] = "m3b round trips only (3 queries, keys precomputed)"
            units.append({"step": "m3b end to end (3 queries + client work)", "ops": u["ops"], "proc": m3b_end_to_end, "ms": []})
    client = MongoClient(os.environ["MONGO_URI"])
    client.admin.command("ping")
    db = client.museum
    for k in range(RUNS):
        for u in units:
            def run():
                if "proc" in u:
                    return [u["proc"](db, u["ops"])]
                outs = []
                for o in u["ops"]:
                    r = getattr(db[o["coll"]], o["op"])(*o["args"], **o["kw"])
                    outs.append(list(r) if o["op"] in ("find", "aggregate") else r)
                return outs
            outs, ms = clock(run)
            u["ms"].append(ms)
            if k == 0:
                last = outs[-1]
                if "proc" in u:
                    u["result"] = [last]
                elif u["step"].startswith("m3b"):   # the client-side answer from the three finds
                    hop1 = {d["_id"] for d in outs[1]}
                    u["result"] = [{"hop1_works": len(hop1 - {outs[0]["_id"]}),
                                    "hop2_new_works": len({d["_id"] for d in outs[2]} - hop1)}]
                elif isinstance(last, list):
                    u["result"] = jsonable(last)
                elif isinstance(last, dict):
                    u["result"] = jsonable([last])
                else:
                    u["result"] = [{"matched": getattr(last, "matched_count", None),
                                    "modified": getattr(last, "modified_count", None)}]
                u["rows"] = len(last) if isinstance(last, list) else 1
    for u in units:   # profiling
        docs = keys = 0
        for o in u["ops"]:
            ex = mongo_explain(db, o)
            if ex:
                d, kk = examined(ex)
                docs, keys = docs + d, keys + kk
        u["work"] = {"docs": docs, "keys": keys}
    client.close()
    return [{"text": u["step"], "ms": u["ms"], "work": u["work"], "result": u.get("result"), "rows": u.get("rows")}
            for u in units]


# --- Neo4j ------------------------------------------------------------------------------------

def dbhits(p):
    return (p.get("dbHits", 0) or 0) + sum(dbhits(c) for c in p.get("children", []))


def neo4j(path):
    from neo4j import GraphDatabase
    units = [{"text": s, "ms": []} for s in statements(path, "//")]
    driver = GraphDatabase.driver(os.environ["NEO4J_URI"], auth=("neo4j", os.environ["NEO4J_PASSWORD"]),
                                  notifications_min_severity="OFF")   # c5 names a type that does not exist, on purpose
    driver.verify_connectivity()
    for k in range(RUNS):
        with driver.session() as session:
            for u in units:
                def run():
                    res = session.run(u["text"])
                    records = [r.data() for r in res]
                    res.consume()
                    return records
                records, ms = clock(run)
                u["ms"].append(ms)
                if k == 0:
                    u["rows"], u["result"] = len(records), jsonable(records)
    with driver.session() as session:   # profiling
        for u in units:
            res = session.run("PROFILE " + u["text"])
            list(res)
            u["work"] = {"db_hits": dbhits(res.consume().profile or {})}
    driver.close()
    return units


def main():
    store, path = sys.argv[1], sys.argv[2]
    units = {"postgres": postgres, "mongo": mongo, "neo4j": neo4j}[store](path)
    dest = pathlib.Path("logs/protocol") / store / (pathlib.Path(path).name + ".json")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps({"store": store, "file": path, "runs": RUNS, "units": units}, indent=1, ensure_ascii=False) + "\n")
    print(f"{path}: {len(units)} units x {RUNS} runs + 1 profiling run -> {dest}")


if __name__ == "__main__":
    main()
