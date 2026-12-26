"""Write reports/RESULTS-all.md: every query, three stores, one protocol.

Reads what scripts/run-protocol.sh leaves in logs/protocol/: one JSON per query
file and store (tools/lab/protocol.py) and environment.txt. Checks every count
against reports/expected-counts.json (per source; a check's expected value is the
sum over sources); exits 1 on a mismatch.

Warm statistics are over the 10 warm runs: median, p95 (linear interpolation
between order statistics, `statistics.quantiles(method="inclusive")`) and max.
A row that spans several units (Q4a-d, the merge's transaction) sums them per run first.
"""

import json
import pathlib
import re
import statistics

LOG = pathlib.Path("logs/protocol")
OUT = pathlib.Path("reports/RESULTS-all.md")
TXN = re.compile(r"(BEGIN|COMMIT|ROLLBACK)\b", re.I)


def units(store, name):
    return json.loads((LOG / store / f"{name}.json").read_text())["units"]


def pick(store, name, refs):
    """refs: unit indexes (Postgres, Neo4j) or step names (Mongo)."""
    us = units(store, name)
    return [us[r] if isinstance(r, int) else next(u for u in us if u["text"] == r) for r in refs]


EXPECTED = json.loads(pathlib.Path("reports/expected-counts.json").read_text())
SOURCE_NAME = {"met": "Met", "aic": "Chicago"}


def E(key):
    """A check's expected value: the key summed over every source in reports/expected-counts.json."""
    vals = [s[key] for s in EXPECTED["sources"].values() if key in s]
    if not vals:
        raise SystemExit(f"reports/expected-counts.json: no source defines {key}")
    if len(vals) > 1 and key in EXPECTED["not_additive"]:
        raise SystemExit(f"reports/expected-counts.json: {key} doesn't add across sources; set its expected total by hand")
    return sum(vals)


def summarize(ms):
    """ms: per-run times, run 0 cold -> cold, median, p95, max of the warm runs."""
    warm = sorted(ms[1:])
    return ms[0], statistics.median(warm), statistics.quantiles(warm, n=20, method="inclusive")[18], warm[-1]


def times(us):
    return [sum(u["ms"][k] for u in us) for k in range(len(us[0]["ms"]))]


def work(us):
    w = {}
    for u in us:
        for k, v in (u.get("work") or {}).items():
            w[k] = w.get(k, 0) + v
    return " / ".join(f"{v:,}" for v in w.values())


def source(store, name):
    """The query file: a Chicago-anchor copy (<file>.aic.<ext>) is made by scripts/run-protocol.sh."""
    return pathlib.Path("logs/protocol/anchor" if ".aic." in name else f"queries/{store}") / name


def lines(store, name, refs, block=None):
    if store == "mongo":   # the lines between the file's query markers
        n, inside = 0, False
        for l in source(store, name).read_text().splitlines():
            s = l.strip()
            if s.startswith("// --- query"):
                inside = block is None or block in s
            elif s.startswith("// --- end query"):
                inside = False
            elif inside and s and not s.startswith("//") and ".explain(" not in s:   # the measurement, not the query
                n += 1
        return n
    mark = "--" if store == "postgres" else "//"
    return sum(len([l for l in u["text"].splitlines() if l.strip() and not l.lstrip().startswith(mark)])
               for u in pick(store, name, refs) if not TXN.match(u["text"]))


def gib(b):
    return "none" if b == "0" else f"{int(b) / 2**30:.0f} GiB"


def f1(x):
    return f"{x:,.1f}"


# question -> per store: (file, unit refs[, JS block]) or None
QUESTIONS = [
    ("Q1 one artwork", ("q1_one_artwork.sql", [3]), ("q1_one_artwork.js", ["m1 one document"]), ("q1_one_artwork.cypher", [2])),
    ("Q1 from the JSONB read model (absorption)", ("q1_jsonb_read_model.sql", [1]), None, None),
    ("Q2 same donor", ("q2_same_donor.sql", [2]), ("q2_same_donor.js", ["m2 works per shared party"]), ("q2_same_donor.cypher", [0])),
    ("Q3 declarative", ("q3_two_hops.sql", [2]), ("q3_two_hops.js", ["m3a one pipeline ($lookup)"], "(a)"),
     ("q3_two_hops.cypher", [0])),
    ("Q3 hand-planned", ("q3_two_hops_local.sql", [1]), ("q3_two_hops.js", ["m3b end to end (3 queries + client work)"], "(b)"), None),
    ("Q3 hand-planned, Mongo round trips only", None, ("q3_two_hops.js", ["m3b round trips only (3 queries, keys precomputed)"], "(b)"), None),
    ("Q3 depth k = 1..3", ("q3_depth_sweep.sql", [1]), None, ("q3_depth_sweep.cypher", [0])),
    ("Q4 per period (a-d)", ("q4_per_period.sql", [1, 2, 3, 4]),
     ("q4_per_period.js", ["m4a coverage", "m4b top 30 periods", "m4c Edo spellings", "m4d works per century"]),
     ("q4_per_period.cypher", [0, 1, 2, 3])),
    ("Q5 provenance (a-b)", ("q5_provenance.sql", [1, 2]),
     ("q5_provenance.js", ["m5a provenance chain of the anchor", "m5b works with provenance per source"]),
     ("q5_provenance.cypher", [0, 1])),
    # The Chicago anchor (aic 111442): the same files, anchor literal substituted by the harness
    ("Q1 one artwork, Chicago anchor", ("q1_one_artwork.aic.sql", [3]), ("q1_one_artwork.aic.js", ["m1 one document"]),
     ("q1_one_artwork.aic.cypher", [2])),
    ("Q1 from the JSONB read model, Chicago anchor", ("q1_jsonb_read_model.aic.sql", [1]), None, None),
    ("Q5 provenance (a-b), Chicago anchor", ("q5_provenance.aic.sql", [1, 2]),
     ("q5_provenance.aic.js", ["m5a provenance chain of the anchor", "m5b works with provenance per source"]),
     ("q5_provenance.aic.cypher", [0, 1])),
    ("Rename a party", ("q6_rename_party.sql", [1]), ("q6_rename_party.js", ["m6a rename"], "(a)"), ("q6_rename_party.cypher", [0])),
    ("Rename, with every JSONB copy, one transaction (absorption)", ("q6_rename_with_doc.sql", [1, 2, 3, 4]), None, None),
    ("Merge, keeping the larger party", ("q6_rename_party.sql", [6, 7, 8, 9, 10]), ("q6_rename_party.js", ["m6b merge"], "(b)"),
     ("q6_rename_party.cypher", [2])),
    ("Merge, keeping the smaller party (Postgres rolled back, Mongo reverted)", ("q6_rename_party.sql", [16, 17, 18, 19, 20]),
     ("q6_rename_party.js", ["m6b' merge, keeping the smaller"], "(b')"), None),
]
STORES = ("postgres", "mongo", "neo4j")
DIRS = {"postgres": "../queries/postgres/", "mongo": "../queries/mongo/", "neo4j": "../queries/neo4j/"}
WORK = {"postgres": "rows", "mongo": "docs / keys", "neo4j": "db hits"}


def main():
    env = dict(l.split("=", 1) for l in (LOG / "environment.txt").read_text().splitlines() if "=" in l)
    wt = int(re.sub(r"\D", "", env["mongo_wiredtiger_cache_bytes"]))
    w = ["# Results: every question, three stores, one protocol", "",
         "Generated by `make results-all` (`scripts/run-protocol.sh`, then `tools/lab/results_all.py`). For every query file, "
         "the database container is restarted, then `tools/lab/protocol.py` runs the file **1 cold** time and **10 warm** "
         "times, then once more to profile it. The Docker VM's page cache is not dropped, so cold means the database's own "
         "cache is empty, not the disk's.", "",
         "**Time** is the same in all three stores: client wall time in one Python harness, `time.perf_counter()` around "
         "sending the query through the store's driver (psycopg, pymongo, the Neo4j driver) and reading every result row, "
         "with no instrumentation: plain SQL, plain find / aggregate / update, Cypher without PROFILE. The connection is "
         "open before the clock starts; writes include their commit. Mongo's operations are the ones each `.js` file "
         "prints with `LAB_SPEC=1`. m3b is timed twice: **end to end** (the three finds plus the client work that "
         "derives the next keys, in the harness's Python) and **round trips only** (the three finds, keys precomputed).", "",
         "**Work** comes from the separate profiling run: Postgres rows read by table and index scans "
         "(`EXPLAIN (ANALYZE, BUFFERS)`); Mongo documents / keys examined (the explain command, executionStats); Neo4j db "
         "hits (`PROFILE`). **Warm statistics:** median, p95 (linear interpolation; with 10 runs it sits between the 9th "
         "and 10th value) and max of the 10 warm runs.", "",
         "## Machine and memory", "",
         f"- Docker VM: {int(env['docker_mem_bytes']) / 2**30:.1f} GiB of memory, {env['docker_cpus']} CPUs.",
         "- Container memory limits: " + ", ".join(
             f"{s} {gib(env[s + '_mem_limit_bytes'])}" for s in STORES) + ".",
         f"- Each store's own cache: Postgres `shared_buffers` {env['postgres_shared_buffers']}; Mongo WiredTiger cache "
         f"{wt / 2**30:.1f} GiB (`--wiredTigerCacheSizeGB 1`); Neo4j page cache {env['neo4j_pagecache']}, heap "
         f"{env['neo4j_heap_initial']} initial and {env['neo4j_heap_max']} max (all set in compose.yaml). The three "
         "3 GiB limits add up to more than the VM; they are caps, and only one store is queried at a time.",
         "- **One budget, one structural difference.** Each store gets a 3 GiB container and a 1 GiB database cache. Postgres "
         "also reads through the OS page cache, inside the same container limit: `shared_buffers` sits in front of the "
         "kernel's cache, which holds the rest of the hot table and index files. Mongo and Neo4j read their files through "
         "the OS too, but size their own caches as the main one. The budget bounds this difference; it can't remove it.", ""]

    w += ["## One row per question", "", "Each cell: warm median / p95 ms · work · lines of query code.", "",
          "| Question | Postgres (rows) | Mongo (docs / keys) | Neo4j (db hits) | Files |", "|---|---|---|---|---|"]
    detail = []
    for label, *per in QUESTIONS:
        cells, files = [], []
        for store, q in zip(STORES, per):
            if q is None:
                cells.append("same as declarative" if store == "neo4j" and label.startswith("Q3 hand-planned") else "not written")
                continue
            name, refs, *block = q
            us = pick(store, name, refs)
            s = summarize(times(us))
            detail.append((label, store, s))
            cells.append(f"{f1(s[1])} / {f1(s[2])} · {work(us)} · {lines(store, name, refs, *block)}")
            orig = name.replace(".aic.", ".")
            files.append(f"[`{orig}`]({DIRS[store]}{orig})")
        w.append(f"| {label} | " + " | ".join(cells) + f" | {', '.join(dict.fromkeys(files))} |")
    w += ["", "Neo4j's Q3 pattern already is the frontier walk, so it has one Q3. Mongo has no depth sweep (BRIEF-04 asks "
          "for Cypher and SQL only). The smaller-party merge is rolled back in Postgres and reverted by hand in Mongo (a standalone server has no transaction); Neo4j's c6 doesn't write it.", ""]

    before = json.loads(pathlib.Path("reports/medians-before-aic.json").read_text())["medians"]
    w += ["## Before and after Chicago", "",
          "Warm medians, ms. **Before:** the Met alone (504,013 artworks, parser v0), from `reports/medians-before-aic.json` "
          "(the previous protocol run). **After:** this run, with Chicago loaded (644,393 artworks) and parser v1. The "
          "Chicago-anchor rows have no before.", "",
          "| Question | Store | Before | After | After / before |", "|---|---|---|---|---|"]
    for l, st, (c, m, p, x) in detail:
        b = before.get(l, {}).get(st)
        w.append(f"| {l} | {st.capitalize()} | {f1(b) if b is not None else '—'} | {f1(m)} | "
                 f"{f'{m / b:.2f}×' if b else '—'} |")
    w.append("")

    w += ["## Cold, median, p95 and max", "", "| Question | Store | Cold ms | Warm median | Warm p95 | Warm max |",
          "|---|---|---|---|---|---|"]
    w += [f"| {l} | {s.capitalize()} | {f1(c)} | {f1(m)} | {f1(p)} | {f1(x)} |" for l, s, (c, m, p, x) in detail]
    w.append("")

    w += ["## Every unit", "", "A unit is a SQL or Cypher statement, or a Mongo step (its operations together).", ""]
    for store in STORES:
        w += [f"### {store.capitalize()}", "", f"| File | # | Unit (last line) | Cold | Median | p95 | Max | Work ({WORK[store]}) | Rows |",
              "|---|---|---|---|---|---|---|---|---|"]
        for f in sorted((LOG / store).glob("*.json")):
            for i, u in enumerate(json.loads(f.read_text())["units"]):
                c, m, p, x = summarize(u["ms"])
                last = u["text"].strip().splitlines()[-1][:70].replace("|", "\\|")
                w.append(f"| `{f.name[:-5]}` | {i} | `{last}` | {f1(c)} | {f1(m)} | {f1(p)} | {f1(x)} | {work([u])} | "
                         f"{u.get('rows') if u.get('rows') is not None else ''} |")
        w.append("")

    # --- checks: every count, every store
    res = lambda store, name, ref: pick(store, name, [ref])[0]
    first = lambda store, name, ref: res(store, name, ref)["result"][0]
    nrows = lambda store, name, ref: res(store, name, ref)["rows"]
    by = lambda rows, k, v: {r[k]: r[v] for r in rows}
    checks = [("Q1 naive rows (Postgres)", E("q1_naive_rows"), first("postgres", "q1_one_artwork.sql", 1)["naive_rows"]),
              ("Q1 naive rows (Neo4j, one OPTIONAL MATCH per type)", E("q1_naive_rows"), first("neo4j", "q1_one_artwork.cypher", 1)["naive_rows"]),
              ("Q1 the document (Mongo)", E("q1_document"), nrows("mongo", "q1_one_artwork.js", "m1 one document"))]
    q2 = {"Postgres": by(res("postgres", "q2_same_donor.sql", 2)["result"], "name", "works"),
          "Mongo": {r["_id"]["party"]: r["works"] for r in res("mongo", "q2_same_donor.js", "m2 works per shared party")["result"]},
          "Neo4j": by(res("neo4j", "q2_same_donor.cypher", 0)["result"], "name", "works")}
    for s, d in q2.items():
        checks += [(f"Q2 H. O. Havemeyer Collection ({s})", E("q2_h_o_havemeyer_collection"), d.get("H. O. Havemeyer Collection")),
                   (f"Q2 Mrs. H. O. Havemeyer ({s})", E("q2_mrs_h_o_havemeyer"), d.get("Mrs. H. O. Havemeyer"))]
    for label, r in (("Postgres global", first("postgres", "q3_two_hops.sql", 2)),
                     ("Postgres local", first("postgres", "q3_two_hops_local.sql", 1)),
                     ("Mongo pipeline", first("mongo", "q3_two_hops.js", "m3a one pipeline ($lookup)")),
                     ("Mongo app-side, round trips", first("mongo", "q3_two_hops.js", "m3b round trips only (3 queries, keys precomputed)")),
                     ("Mongo app-side, end to end", first("mongo", "q3_two_hops.js", "m3b end to end (3 queries + client work)")),
                     ("Neo4j", first("neo4j", "q3_two_hops.cypher", 0))):
        checks += [(f"Q3 hop 1 ({label})", E("q3_hop1"), r["hop1_works"]), (f"Q3 hop 2 ({label})", E("q3_hop2"), r["hop2_new_works"])]
    sq, cy = first("postgres", "q3_depth_sweep.sql", 1), first("neo4j", "q3_depth_sweep.cypher", 0)
    checks += [("Q3 k = 1 (Postgres)", E("q3_hop1"), sq["k1_new_works"]), ("Q3 k = 1 (Neo4j)", E("q3_hop1"), cy["k1_new_works"]),
               ("Q3 k = 2 (Postgres)", E("q3_hop2"), sq["k2_new_works"]), ("Q3 k = 2 (Neo4j)", E("q3_hop2"), cy["k2_new_works"]),
               ("Q3 k = 3 new works (Neo4j equals Postgres)", sq["k3_new_works"], cy["k3_new_works"])]
    m = "q4_per_period.js"
    for s, a, c, d in (("Postgres", first("postgres", "q4_per_period.sql", 1), nrows("postgres", "q4_per_period.sql", 3),
                        nrows("postgres", "q4_per_period.sql", 4)),
                       ("Mongo", first("mongo", m, "m4a coverage"), nrows("mongo", m, "m4c Edo spellings"),
                        nrows("mongo", m, "m4d works per century")),
                       ("Neo4j", first("neo4j", "q4_per_period.cypher", 0), nrows("neo4j", "q4_per_period.cypher", 2),
                        nrows("neo4j", "q4_per_period.cypher", 3))):
        checks += [(f"Q4 works with a period ({s})", E("q4_with_period"), a["with_period"]), (f"Q4 distinct periods ({s})", E("q4_distinct_periods"), a["distinct_periods"]),
                   (f"Q4 Edo spellings ({s})", E("q4_edo_spellings"), c), (f"Q4 centuries ({s})", E("q4_centuries"), d)]
    q5 = {"Postgres": by(res("postgres", "q5_provenance.sql", 2)["result"], "source_id", "works_with_provenance"),
          "Mongo": by(res("mongo", "q5_provenance.js", "m5b works with provenance per source")["result"], "_id", "works_with_provenance"),
          "Neo4j": by(res("neo4j", "q5_provenance.cypher", 1)["result"], "source_id", "works_with_provenance")}
    for src in EXPECTED["sources"]:   # per source, not summed
        checks += [(f"Q5 {SOURCE_NAME.get(src, src)} works with provenance ({s})", EXPECTED["sources"][src]["q5_works_with_provenance"], d.get(src))
                   for s, d in q5.items()]
    q5a = {"Postgres": res("postgres", "q5_provenance.aic.sql", 1)["result"],
           "Mongo": res("mongo", "q5_provenance.aic.js", "m5a provenance chain of the anchor")["result"],
           "Neo4j": res("neo4j", "q5_provenance.aic.cypher", 0)["result"]}
    resolved = {"Postgres": lambda e: e["owner"] != "(unresolved)", "Mongo": lambda e: e.get("party_key") is not None,
                "Neo4j": lambda e: e["owner"] is not None}
    checks += [("Chicago anchor: Q1 naive rows (Postgres)", E("aic_anchor_q1_naive_rows"), first("postgres", "q1_one_artwork.aic.sql", 1)["naive_rows"]),
               ("Chicago anchor: Q1 naive rows (Neo4j, one OPTIONAL MATCH per type)", E("aic_anchor_q1_naive_rows"),
                first("neo4j", "q1_one_artwork.aic.cypher", 1)["naive_rows"]),
               ("Chicago anchor: Q1 the document (Mongo)", E("aic_anchor_q1_document"), nrows("mongo", "q1_one_artwork.aic.js", "m1 one document")),
               ("Chicago anchor: Q1 from the JSONB read model, one document (Postgres)", E("aic_anchor_q1_jsonb_document"),
                nrows("postgres", "q1_jsonb_read_model.aic.sql", 1))]
    for s, rows in q5a.items():
        checks += [(f"Chicago anchor: Q5 events in order ({s})", E("aic_anchor_q5_events"),
                    len(rows) if [e["seq"] for e in rows] == list(range(1, len(rows) + 1)) else -1),
                   (f"Chicago anchor: Q5 owners resolved to a party ({s})", E("aic_anchor_q5_resolved"), sum(map(resolved[s], rows)))]
    q6doc = first("postgres", "q6_rename_with_doc.sql", 9)
    checks += [("Q1 from the JSONB read model: one document (Postgres)", E("q1_jsonb_document"), nrows("postgres", "q1_jsonb_read_model.sql", 1)),
               ("q6_rename_with_doc reverted: documents with the old name (Postgres)", E("q6_docs_with_old_name"), q6doc["docs_with_old_name"]),
               ("q6_rename_with_doc reverted: documents with the new name (Postgres)", E("q6_docs_with_new_name"), q6doc["docs_with_new_name"])]
    pend = by(res("postgres", "q6_rename_party.sql", 21)["result"], "name", "acquisition_rows")
    nend = by(res("neo4j", "q6_rename_party.cypher", 4)["result"], "name", "acquisition_relationships")
    same = (LOG / "mongo" / "q6_rename_party.js.spec").read_text() == (LOG / "mongo" / "q6_after.spec").read_text()
    checks += [("Writes reverted: Mrs. H. O. Havemeyer rows (Postgres)", E("q6_mrs_havemeyer_rows"), pend.get("Mrs. H. O. Havemeyer")),
               ("Writes reverted: Louisine W. Havemeyer rows (Postgres)", E("q6_louisine_rows"), pend.get("Louisine W. Havemeyer")),
               ("Writes reverted: Mrs. H. O. Havemeyer relationships (Neo4j)", E("q6_mrs_havemeyer_rows"), nend.get("Mrs. H. O. Havemeyer")),
               ("Writes reverted: Louisine W. Havemeyer relationships (Neo4j)", E("q6_louisine_rows"), nend.get("Louisine W. Havemeyer")),
               ("Writes reverted: m6's operations recomputed after the runs are identical (Mongo, 1 = yes)", 1, int(same))]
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
