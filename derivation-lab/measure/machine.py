"""What the Docker VM was doing during a window, and how much of it was the lab.

/proc is the VM's, whatever container reads it. The lab's own CPU is Postgres's
cgroup (read through SQL) plus this container's. The rest is someone else's.
"""

import os
import time


def usage(text):
    return int(next(l.split()[1] for l in text.splitlines() if l.startswith("usage_usec"))) / 1e6


def sample(conn):
    f = [int(x) for x in open("/proc/stat").readline().split()[1:]]
    pg = conn.execute("SELECT pg_read_file('/sys/fs/cgroup/cpu.stat')").fetchone()[0]
    # user nice system idle iowait irq softirq steal
    return {"t": time.time(), "load": os.getloadavg(), "busy": (sum(f[:8]) - f[3] - f[4]) / os.sysconf("SC_CLK_TCK"),
            "postgres": usage(pg), "tools": usage(open("/sys/fs/cgroup/cpu.stat").read())}


def diff(a, b):
    s = b["t"] - a["t"]
    cores = {k: round((b[k] - a[k]) / s, 2) for k in ("busy", "postgres", "tools")}
    return {"vm_load_start": [round(x, 2) for x in a["load"]], "vm_load_end": [round(x, 2) for x in b["load"]],
            "cores_busy": cores["busy"], "cores_postgres": cores["postgres"], "cores_tools": cores["tools"],
            "cores_others": round(cores["busy"] - cores["postgres"] - cores["tools"], 2)}
