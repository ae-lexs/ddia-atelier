"""CPU-seconds per query on an idle server: Postgres's whole cgroup, so parallel
workers and I/O workers are counted, less what it uses when nothing runs.

    query_cpu.py NAME [serial]     adds "query_cpu" to results/NAME/query-cpu.json

Run on the table a window has just left. The dispatcher index, if there, is
also rebuilt and timed, from the table alone.
"""

import datetime as dt
import json
import pathlib
import statistics as st
import sys
import time

sys.path.append("/lab/measure")
import psycopg
import reads

RUNS = {"q1": 10, "q2": 5, "q3": 5}


def main():
    name, serial = sys.argv[1], "serial" in sys.argv
    folder = pathlib.Path("/lab/results") / name
    now = dt.datetime.fromisoformat(json.loads((folder / "window.json").read_text())["replay_to"])
    out = {"serial": serial}
    with psycopg.connect(autocommit=True) as conn:
        cpu = lambda: int(conn.execute("SELECT split_part(split_part(pg_read_file('/sys/fs/cgroup/cpu.stat'), E'\\n', 1), ' ', 2)").fetchone()[0]) / 1e6
        a = cpu()
        time.sleep(5)
        out["idle_cores"] = idle = (cpu() - a) / 5
        for q, n in RUNS.items():
            reads.run(q, now, reads.SERIAL if serial else "")
            got = []
            for _ in range(n):
                a, t = cpu(), time.perf_counter()
                ms, _rows = reads.run(q, now, reads.SERIAL if serial else "")
                got.append((ms, cpu() - a - idle * (time.perf_counter() - t)))
            out[q] = {"runs": n, "ms": round(st.median(x[0] for x in got), 1), "cpu_s": round(st.median(x[1] for x in got), 3)}
        size = conn.execute("SELECT pg_relation_size(to_regclass('core.trips_in_progress'))").fetchone()[0]
        if size is not None:
            t = time.perf_counter()
            conn.execute("REINDEX INDEX core.trips_in_progress")
            out["index"] = {"bytes": size, "rebuild_s": round(time.perf_counter() - t, 2),
                            "bytes_rebuilt": conn.execute("SELECT pg_relation_size('core.trips_in_progress')").fetchone()[0]}
    (folder / "query-cpu.json").write_text(json.dumps(out, indent=1) + "\n")
    print(name, json.dumps(out))


if __name__ == "__main__":
    main()
