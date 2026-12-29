"""What the writers wait on during a window, and the CPU and disk behind it.

Runs beside the replay on its own connection. Every 50 ms it samples each
writer's state in pg_stat_activity; every 10 s it reads cumulative counters:
the VM's disk, Postgres's cgroup, and each server process's CPU time and time
spent runnable but waiting for a CPU (/proc/<pid>/schedstat). No Postgres
setting is changed, so I/O times come from the kernel, not from Postgres.
"""

import collections
import json
import time

SAMPLE_S, COUNTERS_S = .05, 10
STATE = "SELECT pid, state, wait_event_type, wait_event FROM pg_stat_activity WHERE pid = ANY(%s)"
FILES = {"disk": "/proc/diskstats", "cpu": "/sys/fs/cgroup/cpu.stat", "io": "/sys/fs/cgroup/io.stat",
         "cpu_pressure": "/sys/fs/cgroup/cpu.pressure", "io_pressure": "/sys/fs/cgroup/io.pressure",
         "memory": "/sys/fs/cgroup/memory.stat"}
PROCS = """SELECT pid, CASE WHEN application_name LIKE 'replay-%' THEN 'writer' WHEN application_name = 'watch' THEN 'watch' ELSE backend_type END AS kind,
                  pg_read_file('/proc/' || pid || '/schedstat', true) AS sched FROM pg_stat_activity"""
IO = """SELECT object, context, sum(reads)::bigint AS reads, sum(writes)::bigint AS writes, sum(extends)::bigint AS extends, sum(hits)::bigint AS hits,
               sum(evictions)::bigint AS evictions, sum(fsyncs)::bigint AS fsyncs
        FROM unnest(%s::int[]) AS p, pg_stat_get_backend_io(p) GROUP BY 1, 2"""


def counters(conn, writers):
    raw = {k: conn.execute("SELECT pg_read_file(%s)", (f,)).fetchone()[0] for k, f in FILES.items()}
    d = next(l.split()[3:] for l in raw["disk"].splitlines() if l.split()[2] == "vda")
    kv = lambda text: {l.split()[0]: int(l.split()[1]) for l in text.splitlines()}
    psi = lambda text: {l.split()[0]: int(l.rsplit("=", 1)[1]) / 1e6 for l in text.splitlines()}
    io = collections.Counter()
    for l in raw["io"].splitlines():
        io.update({k: int(v) for k, v in (x.split("=") for x in l.split()[1:])})
    return {"procs": {str(pid): [kind, *(int(x) for x in s.split()[:2])] for pid, kind, s in conn.execute(PROCS) if s},
            "disk": {"reads": int(d[0]), "read_bytes": int(d[2]) * 512, "read_ms": int(d[3]), "writes": int(d[4]), "write_bytes": int(d[6]) * 512,
                     "write_ms": int(d[7]), "busy_ms": int(d[9]), "flushes": int(d[15]), "flush_ms": int(d[16])},
            "postgres_cpu": kv(raw["cpu"]), "postgres_io": dict(io), "cpu_stalled_s": psi(raw["cpu_pressure"]), "io_stalled_s": psi(raw["io_pressure"]),
            "postgres_memory": {k: v for k, v in kv(raw["memory"]).items() if k in ("anon", "file", "shmem", "file_dirty", "workingset_refault_file")},
            "writers_io": [list(r) for r in conn.execute(IO, (writers,))]}


def watch(ready, go, t0, limit, dest):
    import psycopg
    with psycopg.connect(autocommit=True, prepare_threshold=0, application_name="watch") as conn:
        ready.wait()        # the writers are connected once this returns
        writers = [r[0] for r in conn.execute("SELECT pid FROM pg_stat_activity WHERE application_name LIKE 'replay-%'")]
        go.wait()
        clock = lambda: time.monotonic() - t0.value
        time.sleep(max(0, -clock()))
        marks, waits, samples = [], collections.defaultdict(collections.Counter), 0
        due = 0.0
        # Stop a second early: a writer's counters vanish when it disconnects.
        while (now := clock()) < limit - 1:
            if now >= len(marks) * COUNTERS_S:
                marks.append({"t": now, **counters(conn, writers)})
            for _, state, kind, event in conn.execute(STATE, (writers,)):
                what = "idle" if state != "active" else f"{kind}/{event}" if kind else "running"
                waits[int(now // COUNTERS_S * COUNTERS_S)][what] += 1
            samples += 1
            due = max(due + SAMPLE_S, clock())
            time.sleep(max(0, due - clock()))
        marks.append({"t": clock(), **counters(conn, writers)})
    dest.write_text(json.dumps({"writers": writers, "samples": samples, "waits": waits, "marks": marks}))
