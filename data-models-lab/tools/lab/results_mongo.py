"""Write queries/RESULTS-mongo.md: the document model measured next to Postgres.

Reads the output `scripts/run-queries.sh mongo` keeps in logs/queries/mongo/
(RESULT lines printed by each queries/mongo/m*.js, psql output of the m6 SQL),
the Postgres timings in logs/queries/postgres/, and logs/mongo-load.json. It
also asks both stores two things directly:
  * sizes: $collStats and $bsonSize in Mongo; pg_table_size and
    pg_indexes_size over core.* in Postgres;
  * rows examined in Postgres: EXPLAIN (ANALYZE, BUFFERS) of the same SQL
    statements, unedited, read from queries/q*.sql.
"""

import json
import os
import pathlib
import re
import sys

import psycopg
from pymongo import MongoClient

sys.path.append(str(pathlib.Path(__file__).parent))
from results_postgres import blocks  # noqa: E402

MLOGS, PLOGS = pathlib.Path("logs/queries/mongo"), pathlib.Path("logs/queries/postgres")
OUT = pathlib.Path("queries/RESULTS-mongo.md")
CORE = ["source", "artwork", "constituent", "constituent_source_id", "artwork_constituent", "place", "artwork_place", "party",
        "artwork_acquisition", "provenance_event", "term", "artwork_term"]
SCANS = {"Seq Scan", "Index Scan", "Index Only Scan", "Bitmap Heap Scan"}

# question -> (SQL file, statement indexes), (JS file, RESULT steps)
QUESTIONS = [
    ("Q1 one artwork", ("q1_one_artwork.sql", [2]), ("m1_one_artwork.js", ["m1 one document"], None)),
    ("Q2 same donor", ("q2_same_donor.sql", [1]), ("m2_same_donor.js", ["m2 works per shared party"], None)),
    ("Q3 two hops: global edge set vs one pipeline", ("q3_two_hops.sql", [1]), ("m3_two_hops.js", ["m3a one pipeline ($lookup)"], "(a)")),
    ("Q3 two hops: local frontier vs application-side", ("q3_two_hops_local.sql", [0]),
     ("m3_two_hops.js", ["m3b application-side (3 queries)"], "(b)")),
    ("Q4 per period (a-d)", ("q4_per_period.sql", [0, 1, 2, 3]),
     ("m4_per_period.js", ["m4a coverage", "m4b top 30 periods", "m4c Edo spellings", "m4d works per century"], None)),
    ("Q5 provenance (a-b)", ("q5_provenance.sql", [0, 1]),
     ("m5_provenance.js", ["m5a provenance chain of the anchor", "m5b works with provenance per source"], None)),
]


def statements(path):
    """The SQL statements of a file, psql meta-commands and comment lines dropped."""
    body = "\n".join(l for l in pathlib.Path(path).read_text().splitlines()
                     if not l.lstrip().startswith(("--", "\\")) and l.strip())
    return [s.strip() for s in body.split(";\n") if s.strip() and not s.strip().upper().startswith("SET ")]


def sql_lines(stmt):
    return len([l for l in stmt.splitlines() if l.strip() and not l.lstrip().startswith("--")])


def js_lines(path, block=None):
    """Non-blank, non-comment lines between `// --- query` and `// --- end query` markers;
    with block (e.g. "(a)"), only the markers named `// --- query (a) ---`."""
    n, inside = 0, False
    for l in pathlib.Path(path).read_text().splitlines():
        s = l.strip()
        if s.startswith("// --- query"):
            inside = block is None or block in s
        elif s.startswith("// --- end query"):
            inside = False
        elif inside and s and not s.startswith("//"):
            n += 1
    return n


def examined(plan):
    """(rows read by table and index scans, shared blocks hit + read) of an EXPLAIN ANALYZE plan."""
    rows = 0

    def walk(n):
        nonlocal rows
        if n["Node Type"] in SCANS:
            rows += (n["Actual Rows"] + n.get("Rows Removed by Filter", 0)
                     + n.get("Rows Removed by Index Recheck", 0)) * n["Actual Loops"]
        for c in n.get("Plans", []):
            walk(c)

    walk(plan["Plan"])
    return round(rows), plan["Plan"]["Shared Hit Blocks"] + plan["Plan"]["Shared Read Blocks"]


def mongo_results():
    out = {}
    for f in sorted(MLOGS.glob("m*.js.txt")):
        for line in f.read_text().splitlines():
            if line.startswith("RESULT "):
                r = json.loads(line[7:])
                out[(f.name[:-4], r["step"], r["run"])] = r
    return out


def m6_sql(run):
    """[(tag, ms)] of the m6 SQL file, in order."""
    lines = (MLOGS / f"m6_rename_party.sql.{run}.txt").read_text().splitlines()
    out, tag = [], None
    for l in lines:
        if re.match(r"(SET|UPDATE|DELETE|INSERT|SELECT|BEGIN|COMMIT|ROLLBACK)\b", l):
            tag = l
        elif l.startswith("Time:") and tag:
            out.append((tag, float(l.split()[1])))
            tag = None
    return out


def table(w, header, rows):
    w.append("| " + " | ".join(header) + " |")
    w.append("|" + "---|" * len(header))
    for r in rows:
        w.append("| " + " | ".join(str(x).replace("|", "\\|") for x in r) + " |")
    w.append("")


def main():
    mres = mongo_results()
    load = json.loads(pathlib.Path("logs/mongo-load.json").read_text())
    db = MongoClient(os.environ["MONGO_URI"])["museum"]
    w = ["# Results: the questions on the document model (MongoDB), next to Postgres", "",
         "Generated by `make results-mongo` (`scripts/run-queries.sh mongo`, then `tools/lab/results_mongo.py`). "
         "Each `queries/mongo/m*.js` ran once with `make mongo-query`, right after restarting the Mongo container, and does "
         "two passes itself: **cold** (the first, on an empty WiredTiger cache) and **warm** (immediately after). The Docker "
         "VM's page cache is not dropped. **ms** is wall time measured in mongosh around the query (round trip included, as "
         "psql's `\\timing` is); **exec ms**, **docs** and **keys** are `explain(\"executionStats\")`'s executionTimeMillis, "
         "totalDocsExamined and totalKeysExamined, summed over the explain tree (`$lookup` stages report their own). "
         "Postgres times are from `logs/queries/postgres/` (see `RESULTS-postgres.md`); its rows examined come from a "
         "separate `EXPLAIN (ANALYZE, BUFFERS)` of the same statements, warm.", ""]

    # --- which logs ran before the latest load
    loaded = pathlib.Path("logs/mongo-load.json").stat().st_mtime
    stale = sorted(f.name[:-4] for f in MLOGS.glob("m*.js.txt") if f.stat().st_mtime < loaded)
    if stale:
        w += ["**Not rerun after the latest `make mongo-load`:** " + ", ".join(f"`{n}`" for n in stale)
              + ". Their numbers are from the run before that load; `make results-mongo` reruns everything.", ""]

    # --- sizes
    w += ["## Sizes", ""]
    rows = []
    for c in ("artworks", "constituents", "parties"):
        s = next(db[c].aggregate([{"$collStats": {"storageStats": {}}}]))["storageStats"]
        rows.append([f"`{c}`", f"{s['count']:,}", f"{s['avgObjSize']:,}", f"{s['size'] / 2**20:,.1f}",
                     f"{s['storageSize'] / 2**20:,.1f}", f"{s['totalIndexSize'] / 2**20:,.1f}"])
    table(w, ["Collection", "Documents", "Avg BSON bytes", "Data MiB (uncompressed)", "Storage MiB (compressed)", "Index MiB"], rows)
    big = next(db.artworks.aggregate([{"$project": {"s": {"$bsonSize": "$$ROOT"}, "o": "$source.object_id"}},
                                      {"$sort": {"s": -1}}, {"$limit": 1}]))
    w += [f"Largest `artworks` document: {big['s']:,} bytes (met/{big['o']}). Titles split on a `|`: "
          f"{load['titles_with_pipe']:,}. `make mongo-load`: {load['load_s']} s to load, {load['index_s']} s to index.", ""]
    with psycopg.connect() as conn:
        conn.execute("SET search_path = core, raw, public")   # as the query files set it
        rows, tot = [], [0, 0]
        for t in CORE:
            n, heap, idx = conn.execute(f"SELECT (SELECT count(*) FROM core.{t}), pg_table_size('core.{t}'), "
                                        f"pg_indexes_size('core.{t}')").fetchone()
            tot[0] += heap
            tot[1] += idx
            rows.append([f"`core.{t}`", f"{n:,}", f"{heap / 2**20:,.1f}", f"{idx / 2**20:,.1f}"])
        rows.append(["**core schema**", "", f"**{tot[0] / 2**20:,.1f}**", f"**{tot[1] / 2**20:,.1f}**"])
        table(w, ["Postgres table", "Rows", "Table MiB (heap + TOAST)", "Index MiB"], rows)

        # --- per-step Mongo results
        w += ["## Every Mongo measurement", ""]
        rows = []
        for (f, step, run), r in mres.items():
            if run == "-":
                continue
            res = json.dumps(r.get("result"), ensure_ascii=False)
            rows.append([f"`{f}`", step, run, r.get("wall_ms"), r.get("executionTimeMillis"), f"{r.get('totalDocsExamined', 0):,}",
                         f"{r.get('totalKeysExamined', 0):,}", res if len(res) < 260 else res[:257] + "..."])
        table(w, ["File", "Step", "Pass", "ms", "exec ms", "docs", "keys", "Result"], rows)

        # --- the comparison
        w += ["## One row per question", "",
              "Time is summed over the statements or pipelines of the row. Postgres rows examined: rows read by table and "
              "index scans (returned plus removed by filter, times loops); blocks: shared buffers hit + read. Lines of query "
              "code: non-blank, non-comment lines of the SQL statements; of the mongosh code between `// --- query` markers "
              "(the timing harness and explain calls excluded).", ""]
        rows = []
        for label, (sf, idxs), (jf, steps, block) in QUESTIONS:
            cold, warm = (blocks((PLOGS / f"{sf}.{run}.txt").read_text()) for run in ("cold", "warm"))
            stmts = statements(f"queries/{sf}")
            ex = [examined(conn.execute(f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {stmts[i]}").fetchone()[0][0]) for i in idxs]
            m = [[mres[(jf, s, run)] for s in steps] for run in ("cold", "warm")]
            rows.append([label, f"{sum(cold[i][3] for i in idxs):,.1f}", f"{sum(warm[i][3] for i in idxs):,.1f}",
                         f"{sum(r[0] for r in ex):,}", f"{sum(r[1] for r in ex):,}", sum(sql_lines(stmts[i]) for i in idxs),
                         f"{sum(r['wall_ms'] for r in m[0]):,.1f}", f"{sum(r['wall_ms'] for r in m[1]):,.1f}",
                         f"{sum(r['totalDocsExamined'] for r in m[1]):,}", f"{sum(r['totalKeysExamined'] for r in m[1]):,}",
                         js_lines(f"queries/mongo/{jf}", block)])
        table(w, ["Question", "PG cold ms", "PG warm ms", "PG rows examined", "PG blocks", "SQL lines",
                  "Mongo cold ms", "Mongo warm ms", "Mongo docs", "Mongo keys", "JS lines"], rows)

    # --- m6
    w += ["## M6: one fact changed", ""]
    pg = {run: m6_sql(run) for run in ("cold", "warm")}
    tags = [t for t, _ in pg["warm"]]
    expect = ["SET", "UPDATE 1", "UPDATE 1", "SELECT 1", "SELECT 1", "SELECT 1", "BEGIN", "UPDATE 1", "DELETE 1", "UPDATE 1",
              "COMMIT", "BEGIN", "UPDATE 1", "INSERT 0 1", "UPDATE 1", "COMMIT", "BEGIN", "UPDATE 2210", "DELETE 1", "ROLLBACK"]
    assert tags[:len(expect)] == expect, f"m6 SQL output changed shape: {tags}"
    span = lambda run, a, b: f"{sum(ms for _, ms in pg[run][a:b + 1]):,.1f}"
    mm = lambda step, run: mres[("m6_rename_party.js", step, run)]
    ra, rb = mm("m6a rename", "warm")["result"], mm("m6b merge", "warm")["result"]
    rows = [
        ["(a) rename to \"Louisine Waldron Havemeyer\"", "Postgres", "1 party row updated", span("cold", 1, 1), span("warm", 1, 1)],
        ["", "Mongo", f"parties {ra['parties']['modified']}; artworks matched {ra['artworks']['matched']:,}, "
         f"modified {ra['artworks']['modified']:,}", mm("m6a rename", "cold")["wall_ms"], mm("m6a rename", "warm")["wall_ms"]],
        ["(b) merge into the larger party, one transaction", "Postgres",
         "1 artwork_acquisition row repointed, 1 party removed, 1 party renamed", span("cold", 6, 10), span("warm", 6, 10)],
        ["", "Mongo", f"parties: {rb['parties_removed']} removed, {rb['parties']['modified']} renamed; artworks matched "
         f"{rb['artworks']['matched']:,}, modified {rb['artworks']['modified']:,}", mm("m6b merge", "cold")["wall_ms"],
         mm("m6b merge", "warm")["wall_ms"]],
        ["(b') naive merge (keep the smaller id), rolled back", "Postgres",
         "2,210 artwork_acquisition rows repointed, 1 party removed", span("cold", 16, 19), span("warm", 16, 19)],
    ]
    table(w, ["Change", "Store", "Rows / documents changed", "Cold ms", "Warm ms"], rows)
    at = mres[("m6_rename_party.js", "m6 atomicity", "-")]["result"]
    rv = mres[("m6_rename_party.js", "m6 reverted", "-")]["result"]
    w += [f"Mongo topology: {at['topology']}. `updateMany`: {at['updateMany']}. Opening a multi-document transaction: "
          f"{at['transaction']}.", "",
          f"Reverted: Mongo state before and after the file identical: {'yes' if rv['identical'] else 'NO'}. "
          "Postgres after the file, acquisition rows per party: "
          + "; ".join(f"{r[0]} {r[1]}" for r in blocks((MLOGS / "m6_rename_party.sql.warm.txt").read_text())[-1][1]) + ".", ""]

    # --- checks
    g = lambda f, s, run="warm": mres[(f, s, run)]["result"]
    m2 = {r["party"]: r["works"] for r in g("m2_same_donor.js", "m2 works per shared party")}
    checks = [
        ("artworks documents", 504013, load["artworks"]), ("titles with a pipe", 9579, load["titles_with_pipe"]),
        ("title.english not null", 9579, db.artworks.count_documents({"title.english": {"$ne": None}})),
        ("M2 H. O. Havemeyer Collection", 2285, m2.get("H. O. Havemeyer Collection")),
        ("M2 Mrs. H. O. Havemeyer", 2209, m2.get("Mrs. H. O. Havemeyer")),
        ("M3a hop 1", 2689, g("m3_two_hops.js", "m3a one pipeline ($lookup)")["hop1_works"]),
        ("M3a hop 2", 18739, g("m3_two_hops.js", "m3a one pipeline ($lookup)")["hop2_new_works"]),
        ("M3b hop 1", 2689, g("m3_two_hops.js", "m3b application-side (3 queries)")["hop1_works"]),
        ("M3b hop 2", 18739, g("m3_two_hops.js", "m3b application-side (3 queries)")["hop2_new_works"]),
        ("M4 works with a period", 91589, g("m4_per_period.js", "m4a coverage")["with_period"]),
        ("M4 distinct periods", 1933, g("m4_per_period.js", "m4a coverage")["distinct_periods"]),
        ("M4 Edo variants (rows)", 71, g("m4_per_period.js", "m4c Edo spellings")["rows"]),
        ("M4 centuries (rows)", 96, g("m4_per_period.js", "m4d works per century")["rows"]),
        ("M5 Met works with provenance", 0, {r["source_id"]: r["works_with_provenance"]
                                              for r in g("m5_provenance.js", "m5b works with provenance per source")}.get("met")),
        ("M6 reverted (1 = yes)", 1, int(rv["identical"])),
    ]
    w += ["## Checks against Postgres", ""]
    table(w, ["Check", "Expected", "Got", ""], [[l, f"{e:,}", f"{v:,}", "match" if e == v else "MISMATCH"] for l, e, v in checks])
    OUT.write_text("\n".join(w))
    bad = [c for c in checks if c[1] != c[2]]
    print(f"wrote {OUT}; {len(checks) - len(bad)} of {len(checks)} checks match")
    raise SystemExit(1 if bad else 0)


if __name__ == "__main__":
    main()
