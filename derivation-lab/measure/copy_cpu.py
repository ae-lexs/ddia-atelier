"""What a copy costs per use, on the idle table a window has just left.

    copy_cpu.py NAME     writes results/NAME/copy-cpu.json

CPU is Postgres's whole container (less its idle use) plus this process, where
DuckDB runs and where answers are fetched. Every run is kept, so ranges can be given.
"""

import datetime as dt
import json
import pathlib
import resource
import sys
import time

sys.path += ["/lab/measure", "/lab/copies"]
import psycopg
import reads


def main():
    name = sys.argv[1]
    folder = pathlib.Path("/lab/results") / name
    d = json.loads((folder / "window.json").read_text())
    now, copy = dt.datetime.fromisoformat(d["replay_to"]), d["copy"]
    before = now - dt.timedelta(seconds=60 * d["rate"])       # the replayed clock a minute earlier
    conn = psycopg.connect(autocommit=True)
    server = lambda: int(conn.execute("SELECT split_part(split_part(pg_read_file('/sys/fs/cgroup/cpu.stat'), E'\\n', 1), ' ', 2)").fetchone()[0]) / 1e6

    def client():
        r = resource.getrusage(resource.RUSAGE_SELF)
        return r.ru_utime + r.ru_stime
    a = server()
    time.sleep(3)
    idle = (server() - a) / 3
    out = {"idle_cores": idle}

    def measure(what, n, f, warm=1):
        for _ in range(warm):
            f()
        got = []
        for _ in range(n):
            s, c, t = server(), client(), time.perf_counter()
            f()
            took = time.perf_counter() - t
            c = client() - c
            got.append({"ms": round(took * 1000, 1), "server_cpu_s": round(max(0, server() - s - idle * took), 4), "client_cpu_s": round(c, 4)})
        out[what] = got
        cpu = sorted(x["server_cpu_s"] + x["client_cpu_s"] for x in got)
        print(f"{name} {what}: {n} runs, {min(x['ms'] for x in got):,.0f} to {max(x['ms'] for x in got):,.0f} ms, {cpu[0]:.3f} to {cpu[-1]:.3f} CPU-s", flush=True)

    measure("q2 on the table", 5, lambda: reads.run("q2", now))
    measure("q3 on the table", 5, lambda: reads.run("q3", now))
    if copy["kind"] == "view":
        import view
        measure("q2 on the copy", 10, lambda: reads.run("q2", now, view=True))
        clocks = iter([before, now] * 20)      # each refresh moves the window by one minute's worth of trips
        measure("refresh concurrently", 6, lambda: view.refresh(conn, next(clocks)))
        measure("refresh, blocking readers", 6, lambda: view.refresh(conn, next(clocks), concurrently=False))
    else:
        import parquet
        duck = parquet.connect()
        ask = lambda sql: duck.execute(sql).fetchall()
        on_copy, on_rows = lambda q: parquet.text(q, now, name), lambda q: reads.text(q, now).replace("core.trips", "pg.core.trips")
        for q in ("q2", "q3"):
            measure(f"{q} on the copy", 10, lambda: ask(on_copy(q)))
        for q in ("q2", "q3"):
            measure(f"{q}, DuckDB over the Postgres rows", 1, lambda: ask(on_rows(q)), warm=0)
        a, b = (dt.datetime.fromisoformat(r["naive"][0]) for r in copy["runs"][-2:]) if len(copy["runs"]) > 1 else (
            (t := dt.datetime.fromisoformat(copy["runs"][0]["naive"][0])) - dt.timedelta(seconds=28), t)
        measure("export of one minute", 5, lambda: parquet.write(duck, a, b, parquet.folder(name) / "again.tmp"))
        plan = conn.execute(f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) SELECT * FROM core.trips WHERE dropoff_at IS NOT NULL AND written_at >= '{a}' AND written_at < '{b}'").fetchone()[0][0]["Plan"]
        out["export_plan"] = {"node": plan["Node Type"], "pages": plan["Shared Hit Blocks"] + plan["Shared Read Blocks"], "rows": plan["Actual Rows"],
                              "table_pages": conn.execute("SELECT pg_relation_size('core.trips') / 8192").fetchone()[0]}
        # The same question to both: what do they answer differently?
        table = {r[:2]: r[2:] for r in conn.execute(reads.text("q2", now)).fetchall()}
        files = {r[:2]: r[2:] for r in ask(on_copy("q2"))}
        running = conn.execute("SELECT count(*) FROM core.trips WHERE dropoff_at IS NULL AND pickup_at > %s::timestamp - interval '30 days' AND pickup_at <= %s", (now, now)).fetchone()[0]
        trips = lambda x: sum(r[0] for r in x.values())
        r9 = lambda rows: [(r[0], r[1], round(float(r[2]), 9), round(float(r[3]), 9)) for r in rows]
        out["differences"] = {"q2_rows": [len(table), len(files)], "q2_rows_with_other_trips": sum(files.get(k, (0,))[0] != v[0] for k, v in table.items()),
                              "q2_rows_with_other_revenue": sum(files[k][1] != v[1] for k, v in table.items() if k in files),
                              # DuckDB and Postgres round an average interval differently
                              "q2_largest_duration_difference_ms": round(max(abs((files[k][2] - v[2]).total_seconds()) for k, v in table.items() if k in files and v[2] is not None) * 1000, 3),
                              "q2_trips": [trips(table), trips(files)], "in_progress": running,
                              "q3_same": r9(conn.execute(reads.text("q3", now)).fetchall()) == r9(ask(on_copy("q3")))}
        print(json.dumps(out["export_plan"]), json.dumps(out["differences"]))
    (folder / "copy-cpu.json").write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
