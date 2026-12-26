"""Write queries/RESULTS-all.md: every query, three stores, one protocol.

Reads what scripts/run-protocol.sh leaves in logs/protocol/: one JSON per
Postgres and Neo4j file (tools/lab/protocol.py), one mongosh output per Mongo
file (RESULT lines, 11 passes each), and environment.txt. Checks every count
against the numbers the relational phase was closed on; exits 1 on a mismatch.

Warm statistics are over the 10 warm runs: median, p95 (linear interpolation
between order statistics, `statistics.quantiles(method="inclusive")`) and max.
A row that spans several statements (Q4a-d, the merges) sums them per run first.
"""

import json
import pathlib
import re
import statistics

LOG = pathlib.Path("logs/protocol")
OUT = pathlib.Path("queries/RESULTS-all.md")
TXN = re.compile(r"(BEGIN|COMMIT|ROLLBACK|SET)\b", re.I)


def load_json(store, name):
    return json.loads((LOG / store / f"{name}.json").read_text())


def mongo_runs(name):
    """step -> [RESULT dicts, one per pass, in order]"""
    out = {}
    for line in (LOG / "mongo" / f"{name}.txt").read_text().splitlines():
        if line.startswith("RESULT "):
            r = json.loads(line[7:])
            out.setdefault(r["step"], []).append(r)
    return out


def summarize(runs):
    """runs: per-run times (run 0 cold). -> cold, median, p95, max of the warm runs."""
    warm = sorted(runs[1:])
    p95 = statistics.quantiles(warm, n=20, method="inclusive")[18] if len(warm) > 1 else warm[0]
    return runs[0], statistics.median(warm), p95, warm[-1]


def fmt(x, d=1):
    return "" if x is None else f"{x:,.{d}f}" if isinstance(x, float) else f"{x:,}"


# --- the three stores, as rows of (label, per-run times, work, result) --------------------------

def pg_rows(name, idxs):
    d = load_json("postgres", name)
    sts = [d["statements"][i] for i in idxs]
    times = [sum(s["runs"][k]["ms"] for s in sts) for k in range(d["runs"])]
    return times, sum(s["runs"][1]["work"] for s in sts), [s.get("result") for s in sts]


def neo_rows(name, idxs):
    d = load_json("neo4j", name)
    sts = [d["statements"][i] for i in idxs]
    times = [sum(s["runs"][k]["ms"] for s in sts) for k in range(d["runs"])]
    return times, sum(s["runs"][1]["work"] for s in sts), [s.get("result") for s in sts]


def mongo_rows(name, steps, wall=False):
    m = mongo_runs(name)
    n = len(m[steps[0]])
    key = "wall_ms" if wall else "executionTimeMillis"
    times = [sum(m[s][k][key] for s in steps) for k in range(n)]
    docs = sum(m[s][1].get("totalDocsExamined", 0) for s in steps)
    keys = sum(m[s][1].get("totalKeysExamined", 0) for s in steps)
    return times, (docs, keys), [m[s][0]["result"] for s in steps]


# --- lines of query code ------------------------------------------------------------------------

def sql_lines(name, idxs):
    d = load_json("postgres", name)
    return sum(len([l for l in d["statements"][i]["statement"].splitlines() if l.strip() and not l.lstrip().startswith("--")])
               for i in idxs)


def cypher_lines(name, idxs):
    d = load_json("neo4j", name)
    return sum(len([l for l in d["statements"][i]["statement"].splitlines() if l.strip() and not l.lstrip().startswith("//")])
               for i in idxs)


def js_lines(name, block=None):
    n, inside = 0, False
    for l in (pathlib.Path("queries/mongo") / name).read_text().splitlines():
        s = l.strip()
        if s.startswith("// --- query"):
            inside = block is None or block in s
        elif s.startswith("// --- end query"):
            inside = False
        elif inside and s and not s.startswith("//") and ".explain(" not in s:   # the measurement, not the query
            n += 1
    return n


# question -> (Postgres file, statement indexes) | (Mongo file, steps, wall?, JS block) | (Neo4j file, statement indexes)
# Statement indexes count every statement of the file, SET included (protocol.py keeps them in order).
QUESTIONS = [
    ("Q1 one artwork", ("q1_one_artwork.sql", [3]), ("m1_one_artwork.js", ["m1 one document"], False, None),
     ("c1_one_artwork.cypher", [2])),
    ("Q2 same donor", ("q2_same_donor.sql", [2]), ("m2_same_donor.js", ["m2 works per shared party"], False, None),
     ("c2_same_donor.cypher", [0])),
    ("Q3 declarative (SQL edge view, one pipeline, one pattern)", ("q3_two_hops.sql", [2]),
     ("m3_two_hops.js", ["m3a one pipeline ($lookup)"], False, "(a)"), ("c3_two_hops.cypher", [0])),
    ("Q3 hand-planned (SQL local frontier, app-side, same pattern)", ("q3_two_hops_local.sql", [1]),
     ("m3_two_hops.js", ["m3b application-side (3 queries)"], True, "(b)"), ("c3_two_hops.cypher", [0])),
    ("Q3 depth k = 1..3", ("q3_depth_sweep.sql", [1]), None, ("c3_depth_sweep.cypher", [0])),
    ("Q4 per period (a-d)", ("q4_per_period.sql", [1, 2, 3, 4]),
     ("m4_per_period.js", ["m4a coverage", "m4b top 30 periods", "m4c Edo spellings", "m4d works per century"], False, None),
     ("c4_per_period.cypher", [0, 1, 2, 3])),
    ("Q5 provenance (a-b)", ("q5_provenance.sql", [1, 2]),
     ("m5_provenance.js", ["m5a provenance chain of the anchor", "m5b works with provenance per source"], False, None),
     ("c5_provenance.cypher", [0, 1])),
    ("Rename a party", ("m6_rename_party.sql", [1]), ("m6_rename_party.js", ["m6a rename"], True, "(a)"),
     ("c6_rename_party.cypher", [0])),
    ("Merge, keeping the larger party", ("m6_rename_party.sql", [7, 8, 9]), ("m6_rename_party.js", ["m6b merge"], True, "(b)"),
     ("c6_rename_party.cypher", [2])),
]
LINKS = {"postgres": "", "mongo": "mongo/", "neo4j": "cypher/"}


def main():
    env = dict(l.split("=", 1) for l in (LOG / "environment.txt").read_text().splitlines() if "=" in l)
    wt = int(re.sub(r"\D", "", env["mongo_wiredtiger_cache_bytes"]))
    w = ["# Results: every question, three stores, one protocol", "",
         "Generated by `make results-all` (`scripts/run-protocol.sh`, then `tools/lab/results_all.py`). For every query file, "
         "the database container is restarted, then the file runs **1 cold** time and **10 warm** times. The Docker VM's page "
         "cache is not dropped, so cold means the database's own cache is empty, not the disk's.", "",
         "**Time** is server-side: Postgres `EXPLAIN (ANALYZE, BUFFERS)` Execution Time; Mongo `explain(\"executionStats\")` "
         "executionTimeMillis (the explain runs first in each pass, so the cold one is cold); Neo4j `PROFILE` "
         "result_available_after + result_consumed_after. Rows marked **(client wall)** have no server-side time: Mongo's "
         "application-side m3b (three round trips) and its writes (an explain of an update doesn't write). Postgres "
         "writes are timed by EXPLAIN ANALYZE too, which excludes COMMIT. **Work**: Postgres rows read by table and index "
         "scans; Mongo documents / keys examined; Neo4j db hits. All in the first warm run (they don't vary). Warm "
         "statistics: median, p95 (linear interpolation) and max of the 10 warm runs; with 10 runs, p95 sits between the "
         "9th and 10th value.", "",
         "## Machine and memory", "",
         f"- Docker VM: {int(env['docker_mem_bytes']) / 2**30:.1f} GiB of memory, {env['docker_cpus']} CPUs; nothing else "
         "was running in it.",
         "- Container memory limits: " + ", ".join(f"{s} {'none' if env[f'{s}_mem_limit_bytes'] == '0' else env[f'{s}_mem_limit_bytes']}"
                                                   for s in ("postgres", "mongo", "neo4j")) + ".",
         f"- Each store's own cache: Postgres `shared_buffers` {env['postgres_shared_buffers']}; Mongo WiredTiger cache "
         f"{wt / 2**30:.1f} GiB (its default); Neo4j page cache {env['neo4j_pagecache']}, heap {env['neo4j_heap_max']} "
         "(set in docker-compose.yml). The caches are not the same size.", ""]

    # --- the comparison
    w += ["## One row per question", "",
          "| Question | Postgres warm median / p95 ms | PG rows | SQL lines | Mongo warm median / p95 ms | Mongo docs / keys | JS lines "
          "| Neo4j warm median / p95 ms | Neo4j db hits | Cypher lines | Files |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    detail = []
    for label, (sf, si), mongo, (cf, ci) in QUESTIONS:
        pt, pw, _ = pg_rows(sf, si)
        nt, nw, _ = neo_rows(cf, ci)
        ps, ns = summarize(pt), summarize(nt)
        row = [label, f"{fmt(ps[1])} / {fmt(ps[2])}", fmt(pw), sql_lines(sf, si)]
        files = [f"[`{sf}`]({LINKS['postgres'] if not sf.startswith('m6') else 'mongo/'}{sf})"]
        if mongo:
            mf, steps, wall, block = mongo
            mt, (md, mk), _ = mongo_rows(mf, steps, wall)
            ms = summarize(mt)
            row += [f"{fmt(float(ms[1]))} / {fmt(float(ms[2]))}" + (" (client wall)" if wall else ""), f"{md:,} / {mk:,}",
                    js_lines(mf, block)]
            files.append(f"[`{mf}`](mongo/{mf})")
            detail.append((label, "Mongo" + (" (client wall)" if wall else ""), ms))
        else:
            row += ["not written", "", ""]
        row += [f"{fmt(float(ns[1]))} / {fmt(float(ns[2]))}", fmt(nw), cypher_lines(cf, ci)]
        files.append(f"[`{cf}`](cypher/{cf})")
        detail.append((label, "Postgres", ps))
        detail.append((label, "Neo4j", ns))
        w.append("| " + " | ".join(str(x) for x in row + [", ".join(files)]) + " |")
    w += ["", "Q3 hand-planned in Neo4j is the same file as Q3 declarative: the pattern is already the frontier walk. "
          "Mongo has no depth sweep (BRIEF-04 asks for Cypher and SQL only).", ""]

    w += ["## Cold, median, p95 and max, per store", "", "| Question | Store | Cold ms | Warm median | Warm p95 | Warm max |",
          "|---|---|---|---|---|---|"]
    order = {"Postgres": 0, "Mongo": 1, "Mongo (client wall)": 1, "Neo4j": 2}
    for label, store, (c, m, p, x) in sorted(detail, key=lambda d: ([q[0] for q in QUESTIONS].index(d[0]), order[d[1]])):
        w.append(f"| {label} | {store} | {fmt(float(c))} | {fmt(float(m))} | {fmt(float(p))} | {fmt(float(x))} |")
    w.append("")

    # --- every statement, every store
    w += ["## Every statement", ""]
    for store in ("postgres", "neo4j"):
        w += [f"### {store.capitalize()}", "", "| File | # | Statement (last line) | Cold | Median | p95 | Max | Work | Rows |",
              "|---|---|---|---|---|---|---|---|---|"]
        for f in sorted((LOG / store).glob("*.json")):
            d = json.loads(f.read_text())
            for i, s in enumerate(d["statements"]):
                if s["runs"][0] is None:
                    continue
                c, m, p, x = summarize([r["ms"] for r in s["runs"]])
                last = s["statement"].strip().splitlines()[-1][:70].replace("|", "\\|")
                w.append(f"| `{f.name[:-5]}` | {i} | `{last}` | {fmt(float(c))} | {fmt(float(m))} | {fmt(float(p))} | "
                         f"{fmt(float(x))} | {s['runs'][1]['work']:,} | {s.get('rows', '')} |")
        w.append("")
    w += ["### Mongo", "", "| File | Step | Cold exec ms | Median | p95 | Max | Median wall ms | Docs | Keys |", "|---|---|---|---|---|---|---|---|---|"]
    for f in sorted((LOG / "mongo").glob("m*.js.txt")):
        for step, rs in mongo_runs(f.name[:-4]).items():
            if rs[0]["run"] == "-" or "revert" in step:
                continue
            c, m, p, x = summarize([r["executionTimeMillis"] or 0 for r in rs])
            wall = statistics.median([r["wall_ms"] for r in rs[1:]])
            w.append(f"| `{f.name[:-4]}` | {step} | {fmt(float(c))} | {fmt(float(m))} | {fmt(float(p))} | {fmt(float(x))} | "
                     f"{fmt(float(wall))} | {rs[1].get('totalDocsExamined', 0):,} | {rs[1].get('totalKeysExamined', 0):,} |")
    w.append("")

    # --- checks
    pg = lambda f, i: load_json("postgres", f)["statements"][i]
    ne = lambda f, i: load_json("neo4j", f)["statements"][i]
    mg = lambda f, s: mongo_runs(f)[s][0]["result"]
    by = lambda rows, k, v: {r[k]: r[v] for r in rows}
    checks = [
        ("Q1 naive rows (Postgres)", 6, pg("q1_one_artwork.sql", 1)["result"][0]["naive_rows"]),
        ("Q1 naive rows (Neo4j, one OPTIONAL MATCH per type)", 6, ne("c1_one_artwork.cypher", 1)["result"][0]["naive_rows"]),
    ]
    for store, rows in (("Postgres", pg("q2_same_donor.sql", 2)["result"]), ("Neo4j", ne("c2_same_donor.cypher", 0)["result"])):
        checks += [(f"Q2 H. O. Havemeyer Collection ({store})", 2285, by(rows, "name", "works").get("H. O. Havemeyer Collection")),
                   (f"Q2 Mrs. H. O. Havemeyer ({store})", 2209, by(rows, "name", "works").get("Mrs. H. O. Havemeyer"))]
    m2 = by(mg("m2_same_donor.js", "m2 works per shared party"), "party", "works")
    checks += [("Q2 H. O. Havemeyer Collection (Mongo)", 2285, m2.get("H. O. Havemeyer Collection")),
               ("Q2 Mrs. H. O. Havemeyer (Mongo)", 2209, m2.get("Mrs. H. O. Havemeyer"))]
    for label, r in (("Postgres global", pg("q3_two_hops.sql", 2)["result"][0]), ("Postgres local", pg("q3_two_hops_local.sql", 1)["result"][0]),
                     ("Mongo pipeline", mg("m3_two_hops.js", "m3a one pipeline ($lookup)")),
                     ("Mongo app-side", mg("m3_two_hops.js", "m3b application-side (3 queries)")),
                     ("Neo4j", ne("c3_two_hops.cypher", 0)["result"][0])):
        checks += [(f"Q3 hop 1 ({label})", 2689, r["hop1_works"]), (f"Q3 hop 2 ({label})", 18739, r["hop2_new_works"])]
    sq, cy = pg("q3_depth_sweep.sql", 1)["result"][0], ne("c3_depth_sweep.cypher", 0)["result"][0]
    checks += [("Q3 k = 1 (Postgres)", 2689, sq["k1_new_works"]), ("Q3 k = 1 (Neo4j)", 2689, cy["k1_new_works"]),
               ("Q3 k = 2 (Postgres)", 18739, sq["k2_new_works"]), ("Q3 k = 2 (Neo4j)", 18739, cy["k2_new_works"]),
               ("Q3 k = 3 (Neo4j equals Postgres)", sq["k3_new_works"], cy["k3_new_works"])]
    m4a = mg("m4_per_period.js", "m4a coverage")
    for store, a, c_rows, d_rows in (
            ("Postgres", pg("q4_per_period.sql", 1)["result"][0], pg("q4_per_period.sql", 3)["rows"], pg("q4_per_period.sql", 4)["rows"]),
            ("Mongo", m4a, mg("m4_per_period.js", "m4c Edo spellings")["rows"], mg("m4_per_period.js", "m4d works per century")["rows"]),
            ("Neo4j", ne("c4_per_period.cypher", 0)["result"][0], ne("c4_per_period.cypher", 2)["rows"], ne("c4_per_period.cypher", 3)["rows"])):
        checks += [(f"Q4 works with a period ({store})", 91589, a["with_period"]), (f"Q4 distinct periods ({store})", 1933, a["distinct_periods"]),
                   (f"Q4 Edo spellings ({store})", 71, c_rows), (f"Q4 centuries ({store})", 96, d_rows)]
    checks += [("Q5 Met works with provenance (Postgres)", 0, by(pg("q5_provenance.sql", 2)["result"], "source_id", "works_with_provenance")["met"]),
               ("Q5 Met works with provenance (Mongo)", 0, by(mg("m5_provenance.js", "m5b works with provenance per source"), "source_id", "works_with_provenance")["met"]),
               ("Q5 Met works with provenance (Neo4j)", 0, by(ne("c5_provenance.cypher", 1)["result"], "source_id", "works_with_provenance")["met"])]
    pend = by(pg("m6_rename_party.sql", 20)["result"], "name", "acquisition_rows")
    nend = by(ne("c6_rename_party.cypher", 4)["result"], "name", "acquisition_relationships")
    mend = mongo_runs("m6_rename_party.js")["m6 reverted"][0]["result"]
    checks += [("Rename/merge reverted: Mrs. H. O. Havemeyer rows (Postgres)", 2210, pend.get("Mrs. H. O. Havemeyer")),
               ("Rename/merge reverted: Louisine W. Havemeyer rows (Postgres)", 1, pend.get("Louisine W. Havemeyer")),
               ("Rename/merge reverted: Mrs. H. O. Havemeyer relationships (Neo4j)", 2210, nend.get("Mrs. H. O. Havemeyer")),
               ("Rename/merge reverted: Louisine W. Havemeyer relationships (Neo4j)", 1, nend.get("Louisine W. Havemeyer")),
               ("Rename/merge reverted: state identical (Mongo, 1 = yes)", 1, int(mend["identical"]))]
    w += ["## Checks", "", "| Check | Expected | Got | |", "|---|---|---|---|"]
    w += [f"| {l} | {e:,} | {g:,} | {'match' if e == g else 'MISMATCH'} |" for l, e, g in checks]
    w.append("")
    OUT.write_text("\n".join(w))
    bad = [c for c in checks if c[1] != c[2]]
    print(f"wrote {OUT}; {len(checks) - len(bad)} of {len(checks)} checks match")
    for c in bad:
        print("MISMATCH", c)
    raise SystemExit(1 if bad else 0)


if __name__ == "__main__":
    main()
