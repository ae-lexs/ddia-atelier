"""Q2 and the view's refresh with and without the index on pickup_at, on the idle
table a window has just left.

    pickup_cpu.py NAME     writes results/NAME/pickup-cpu.json

With, without, with, without: a full scan here runs at two speeds that this lab
hasn't explained, so one block of each could show the speed, not the index. CPU
is Postgres's whole container, less its idle use, plus this process.
"""

import datetime as dt
import json
import pathlib
import resource
import statistics as st
import sys
import time

sys.path += ["/lab/measure", "/lab/copies"]
import psycopg
import reads
import view

CREATE = "CREATE INDEX trips_pickup_at ON core.trips USING brin (pickup_at)"


def main():
    folder = pathlib.Path("/lab/results") / sys.argv[1]
    d = json.loads((folder / "window.json").read_text())
    now = dt.datetime.fromisoformat(d["replay_to"])
    clocks = [now - dt.timedelta(seconds=240 * d["rate"]), now]       # refreshes four minutes apart
    conn = psycopg.connect(autocommit=True)
    server = lambda: int(conn.execute("SELECT split_part(split_part(pg_read_file('/sys/fs/cgroup/cpu.stat'), E'\\n', 1), ' ', 2)").fetchone()[0]) / 1e6

    def client():
        r = resource.getrusage(resource.RUSAGE_SELF)
        return r.ru_utime + r.ru_stime
    a = server()
    time.sleep(3)
    idle = (server() - a) / 3
    out = {"idle_cores": idle, "table_pages": conn.execute("SELECT pg_relation_size('core.trips') / 8192").fetchone()[0], "runs": {}, "plans": {}}

    def measure(what, n, f):
        f(0)        # one untimed run
        for i in range(n):
            s, c, t = server(), client(), time.perf_counter()
            f(i + 1)
            took = time.perf_counter() - t
            c = client() - c
            out["runs"].setdefault(what, []).append({"ms": round(took * 1000, 1), "server_cpu_s": round(max(0, server() - s - idle * took), 4), "client_cpu_s": round(c, 4)})

    view.create(conn, now)
    for block in range(4):
        with_index = block % 2 == 0
        if block:
            conn.execute(CREATE if with_index else "DROP INDEX core.trips_pickup_at")
        label = "with" if with_index else "without"
        measure(f"q2 {label}", 10, lambda i: reads.run("q2", now))
        measure(f"refresh {label}", 4, lambda i: view.refresh(conn, clocks[i % 2]))
        x = reads.explain("q2", now)
        nodes, stack = [], [x["plan"]["Plan"]]
        while stack:
            p = stack.pop()
            nodes.append(p["Node Type"] + (f" ({p['Index Name']})" if "Index Name" in p else ""))
            stack += p.get("Plans", [])
        out["plans"][label] = {"nodes": nodes, "pages": x["shared_hit"] + x["shared_read"]}
    for k, r in out["runs"].items():
        cpu = [x["server_cpu_s"] + x["client_cpu_s"] for x in r]
        print(f"{k}: {len(r)} runs, median {st.median(x['ms'] for x in r):,.0f} ms ({min(x['ms'] for x in r):,.0f} to {max(x['ms'] for x in r):,.0f}), {st.median(cpu):.2f} CPU-s ({min(cpu):.2f} to {max(cpu):.2f})")
    print(json.dumps(out["plans"]), out["table_pages"])
    (folder / "pickup-cpu.json").write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
