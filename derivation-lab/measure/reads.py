"""Q1 to Q3 under protocol v1, profile A: 1 cold run, 100 warm, then EXPLAIN (ANALYZE, BUFFERS) apart.

    reads.py cold  NAME QUERY    one run; the caller has just restarted Postgres
    reads.py warm  NAME QUERY [RUNS]

Time is perf_counter around sending the query and reading every row, on a
connection that is already open. The replayed clock stands at the window start.
"""

import datetime as dt
import json
import pathlib
import sys
import time

import psycopg

QUERIES = {"q1": "q1_in_progress", "q2": "q2_last_30_days", "q3": "q3_full_history"}
FROM_VIEW = {"q2": "q2_from_view"}
START = dt.datetime(2026, 10, 1, 18)


def text(q, now, view=False):
    return pathlib.Path(f"/lab/queries/{(FROM_VIEW if view else QUERIES)[q]}.sql").read_text().replace(":'now'", f"'{now:%Y-%m-%d %H:%M:%S}'").rstrip().rstrip(";")


SERIAL = "-c max_parallel_workers_per_gather=0"     # a setting of the reader's connection only


def run(q, now, options="", view=False):
    sql = text(q, now, view)
    with psycopg.connect(autocommit=True, options=options) as conn:
        t = time.perf_counter()
        rows = conn.execute(sql).fetchall()
        return round((time.perf_counter() - t) * 1000, 2), len(rows)


def explain(q, now, options="", view=False):
    with psycopg.connect(autocommit=True, options=options) as conn:
        sql = text(q, now, view)
        plan = conn.execute(f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {sql}").fetchone()[0][0]
    top = plan["Plan"]
    return {"shared_hit": top["Shared Hit Blocks"], "shared_read": top["Shared Read Blocks"],
            "temp_read": top["Temp Read Blocks"], "temp_written": top["Temp Written Blocks"], "plan": plan}


def main():
    mode, name, q = sys.argv[1:4]
    path = pathlib.Path("/lab/results") / name / "reads.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    out = json.loads(path.read_text()) if path.exists() else {}
    if mode == "cold":
        ms, n = run(q, START)
        out[q] = {"cold_ms": ms, "rows": n}
        print(f"{name} {q}: cold {ms:,.0f} ms", flush=True)
    else:
        runs = int(sys.argv[4]) if len(sys.argv) > 4 else 100
        out[q] = {**out.get(q, {}), "warm_ms": [run(q, START)[0] for _ in range(runs)], "explain": explain(q, START)}
        print(f"{name} {q}: {runs} warm runs, median {sorted(out[q]['warm_ms'])[runs // 2]:,.0f} ms", flush=True)
    path.write_text(json.dumps(out) + "\n")


if __name__ == "__main__":
    main()
