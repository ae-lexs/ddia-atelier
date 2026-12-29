"""Q2 on the idle table at several values of work_mem, set on its connection only.

    work_mem.py NAME RUNS MB [MB ...]     writes results/NAME/work-mem.json

Two rounds, the second in reverse order, RUNS / 2 runs of each value in each.
Memory is reported twice: what EXPLAIN says the sorts and hash tables used, and
the growth of the Postgres container's anonymous memory while the query runs.
"""

import datetime as dt
import json
import pathlib
import statistics as st
import sys
import threading
import time

sys.path.append("/lab/measure")
import psycopg
import reads

conn = psycopg.connect(autocommit=True)
stat = lambda f: conn.execute("SELECT pg_read_file(%s)", (f"/sys/fs/cgroup/{f}",)).fetchone()[0]
cpu = lambda: int(stat("cpu.stat").split()[1]) / 1e6
anon = lambda: int(stat("memory.stat").split()[1])


def used(plan):
    """kB held by each sort and hash table, leader and workers added up, and whether it spilled."""
    out, stack = [], [plan]
    while stack:
        n = stack.pop()
        stack += n.get("Plans", [])
        parts = [n, *n.get("Workers", [])]
        if n["Node Type"] == "Sort":
            mem = [p["Sort Space Used"] for p in parts if p.get("Sort Space Type") == "Memory"]
            disk = [p["Sort Space Used"] for p in parts if p.get("Sort Space Type") == "Disk"]
        elif "Peak Memory Usage" in n:
            mem, disk = [p.get("Peak Memory Usage", 0) for p in parts], [p.get("Disk Usage", 0) for p in parts]
        else:
            continue
        out.append({"node": n["Node Type"], "strategy": n.get("Strategy"), "processes": len(mem) + len(disk) if n["Node Type"] == "Sort" else len(mem), "memory_kb": sum(mem), "disk_kb": sum(disk)})
    return out


def main():
    folder, runs, values = pathlib.Path("/lab/results") / sys.argv[1], int(sys.argv[2]), [int(x) for x in sys.argv[3:]]
    folder.mkdir(parents=True, exist_ok=True)
    w = folder / "window.json"
    now = dt.datetime.fromisoformat(json.loads(w.read_text())["replay_to"]) if w.exists() else reads.START
    a, t = cpu(), time.perf_counter()
    time.sleep(3)
    idle = (cpu() - a) / (time.perf_counter() - t)
    out = {mb: {"runs": []} for mb in values}
    for order in (values, values[::-1]):
        for mb in order:
            options = f"-c work_mem={mb}MB"
            reads.run("q2", now, options)       # untimed
            for _ in range(runs // 2):
                a, t = cpu(), time.perf_counter()
                ms, _n = reads.run("q2", now, options)
                out[mb]["runs"].append({"ms": ms, "server_cpu_s": round(cpu() - a - idle * (time.perf_counter() - t), 3)})
    for mb in values:
        before, got = anon(), []
        th = threading.Thread(target=lambda: got.append(reads.explain("q2", now, f"-c work_mem={mb}MB")))
        th.start()
        peak = before
        while th.is_alive():
            peak = max(peak, anon())
            time.sleep(.005)
        th.join()
        plan = got[0]["plan"]["Plan"]
        out[mb] |= {"plan": used(plan), "container_growth_mb": round((peak - before) / 1e6, 1), "temp_blocks_written": got[0]["temp_written"]}
        ms = [r["ms"] for r in out[mb]["runs"]]
        print(f"{mb} MB: median {st.median(ms):,.0f} ms ({min(ms):,.0f} to {max(ms):,.0f}), {st.median(r['server_cpu_s'] for r in out[mb]['runs']):.2f} CPU-s; container +{out[mb]['container_growth_mb']} MB; "
              + "; ".join(f"{u['node']} {u['strategy'] or ''} {u['processes']}p mem {u['memory_kb'] / 1024:.0f} MB disk {u['disk_kb'] / 1024:.0f} MB" for u in out[mb]["plan"]), flush=True)
    (folder / "work-mem.json").write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
