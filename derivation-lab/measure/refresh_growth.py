"""One refresh of the dashboard's view on an idle table with N months of history.

    refresh_growth.py RUN MONTHS     adds to results/RUN/refresh-growth.json

The view always covers the last 30 days, so only the history behind it grows.
"""

import datetime as dt
import json
import pathlib
import sys
import time

sys.path += ["/lab/measure", "/lab/copies"]
import psycopg
import reads
import view


def main():
    path, months = pathlib.Path("/lab/results") / sys.argv[1] / "refresh-growth.json", sys.argv[2]
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = psycopg.connect(autocommit=True)
    cpu = lambda: int(conn.execute("SELECT split_part(split_part(pg_read_file('/sys/fs/cgroup/cpu.stat'), E'\\n', 1), ' ', 2)").fetchone()[0]) / 1e6
    earlier = reads.START - dt.timedelta(hours=33)
    view.create(conn, reads.START)
    runs = []
    for i in range(8):
        a, t = cpu(), time.perf_counter()
        view.refresh(conn, reads.START if i % 2 else earlier)
        runs.append({"ms": round((time.perf_counter() - t) * 1000, 1), "cpu_s": round(cpu() - a, 3)})
    rows, mb = conn.execute("SELECT count(*), pg_relation_size('core.trips') / 1e6 FROM core.trips").fetchone()
    out = json.loads(path.read_text()) if path.exists() else {}
    out[months] = {"rows": rows, "table_mb": float(mb), "runs": runs[2:]}      # the first two warm the cache
    path.write_text(json.dumps(out, indent=1) + "\n")
    print(f"{months} months:", runs)


if __name__ == "__main__":
    main()
