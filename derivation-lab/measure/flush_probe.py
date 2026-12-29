"""How long a plain 8 kB write and fdatasync takes on the VM's disk, while something else runs.

No replayer: one process flushes back to back. Conditions: nothing else; 5
processes in a CPU loop that touches no memory; 5 that copy memory; Q3 in a loop
(its pages come from memory once the table is cached). An exploratory check of
about a minute, not a protocol v1 measurement.
"""

import json
import multiprocessing as mp
import os
import pathlib
import sys
import time

sys.path.append("/lab/measure")
SECONDS, ROUNDS, N = 5, 2, 5


def spin(stop):
    x = 0
    while not stop.is_set():
        for _ in range(200_000):
            x = (x * 31 + 7) % 1_000_003


def copy(stop):
    a, b = bytearray(64 << 20), bytearray(64 << 20)
    while not stop.is_set():
        b[:] = a


def scan(stop):
    import reads
    while not stop.is_set():
        reads.run("q3", reads.START)


def disk():
    return next(l.split()[3:] for l in open("/proc/diskstats") if l.split()[2] == "vda")


def main():
    import statistics as st
    fd = os.open("/var/tmp/flush-probe", os.O_RDWR | os.O_CREAT)
    os.write(fd, bytes(64 << 20)), os.fsync(fd)
    got = []
    for r in range(ROUNDS):
        for name, f, n in (("nothing else", None, 0), ("5 processes computing", spin, N), ("5 processes copying memory", copy, N), ("Q3 in a loop", scan, 1)):
            stop = mp.Event()
            ps = [mp.Process(target=f, args=(stop,)) for _ in range(n)]
            for p in ps:
                p.start()
            time.sleep(2.5)
            took, d0, t0, at = [], disk(), time.perf_counter(), 0
            while time.perf_counter() - t0 < SECONDS:
                os.pwrite(fd, bytes(8192), at := (at + 8192) % (64 << 20))
                a = time.perf_counter()
                os.fdatasync(fd)
                took.append((time.perf_counter() - a) * 1000)
            s, d1 = time.perf_counter() - t0, disk()
            stop.set()
            for p in ps:
                p.join()
            took.sort()
            got.append({"round": r + 1, "beside": name, "flushes": len(took), "p50_ms": round(st.median(took), 3), "p95_ms": round(took[int(.95 * len(took))], 3),
                        "disk_read_mb_s": round((int(d1[2]) - int(d0[2])) * 512 / 1e6 / s, 1)})
            print(got[-1], flush=True)
    pathlib.Path(sys.argv[1]).write_text(json.dumps(got, indent=1) + "\n")


if __name__ == "__main__":
    main()
