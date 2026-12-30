"""The direct change: every writer against every reader, over the same records.

Each writer stores every source row through the writer service. Each stored
payload is then decoded by the readers that meet it, with the reader service's
own decode, and compared with the source. Everything is a count, and the whole
grid runs twice. Writes runs/<RUN>/.
"""

import collections
import json
import multiprocessing
import os
import pathlib
import subprocess
import sys
import time

import psycopg

from service import golden, reader, source, versions, writer

RUN = pathlib.Path("runs") / os.environ.get("RUN", "direct-change")
VARIANTS = ["a", "b", "c"]
CATEGORIES = ["FILE", "PACKAGE", "WIRE_JSON", "WIRE"]
READERS = {"v1": ["v1", *VARIANTS]} | {v: ["v1", v] for v in VARIANTS}     # writer -> the readers that meet it
FIELDS = ["total", "fare", "surcharge"]
codes = {}


def start():
    codes.update({name: v() for name, v in versions.VERSIONS.items()})


def kind(want, got):
    """What happened to one value."""
    if got == want:
        return "right"
    if got is None:
        return "recorded, read as not recorded"
    return "not recorded, read as a value" if want is None else "read as another value"


def compare(job):
    w, month, offset, size = job
    want = {r[0]: tuple(map(versions.cents, r[1:4])) for r in source.rows(month, offset, size).iter_rows()}
    out = {r: collections.Counter() for r in READERS[w]}
    with psycopg.connect() as conn, conn.cursor() as cur:
        for rid, _, payload in reader.envelopes(cur, codes[w].number, f"{month}/{offset + 1:07}", f"{month}/{offset + size:07}"):
            true = want.pop(rid)
            for r, c in out.items():
                c["records"] += 1
                try:
                    got = codes[r].decode(payload)
                except Exception as e:
                    c["fail to parse"] += 1
                    c[f"error {type(e).__name__}"] += 1
                    continue
                c["right" if got == true else "wrong value"] += 1
                c["report total, cents"] += got[0] or 0
                c["report surcharge, cents"] += got[2] or 0
                c["report surcharge not recorded"] += got[2] is None
                for f, a, b in zip(FIELDS, true, got):
                    c[f"{f}: {kind(a, b)}"] += 1
    if want:
        raise SystemExit(f"{len(want)} rows of {month} were never stored by writer {w}")
    return out


def grid(slices):
    cells = {}
    for w, readers in READERS.items():
        t = time.perf_counter()
        os.environ["SCHEMA"] = w
        writer.write_all()
        t2 = time.perf_counter()
        sums = {r: collections.Counter() for r in readers}
        with multiprocessing.get_context("spawn").Pool(writer.WORKERS, start) as pool:
            for part in pool.imap_unordered(compare, [(w, *s) for s in slices]):
                for r, c in part.items():
                    sums[r].update(c)
        cells |= {f"{w} -> {r}": dict(sorted(c.items())) for r, c in sums.items()}
        print(f"writer {w}: written in {t2 - t:.0f} s, read and compared in {time.perf_counter() - t2:.0f} s", flush=True)
    return cells


def buf():
    """buf breaking, each variant against version 1, once per rule category."""
    out = {}
    for v in ("v1", *VARIANTS):
        subprocess.run(["buf", "build", f"schema/{v}", "-o", f"/tmp/{v}.binpb"], check=True)
    for v in VARIANTS:
        for c in CATEGORIES:
            config = json.dumps({"version": "v2", "breaking": {"use": [c]}})
            p = subprocess.run(["buf", "breaking", f"/tmp/{v}.binpb", "--against", "/tmp/v1.binpb", "--config", config],
                               capture_output=True, text=True)
            if p.returncode not in (0, 100):        # 100: breaking changes were found
                sys.exit(f"buf breaking {v} {c}: {p.stderr}")
            out[f"{v} {c}"] = p.stdout.strip().splitlines()
    return out


def golden_records():
    """The committed version 1 records, and the same nine rows from each new writer, with every reader that meets them."""
    out = {}
    for w, readers in READERS.items():
        payloads = None if w == "v1" else golden.encoded_by(codes[w])
        for r in readers:
            wrong = golden.check(codes[r], payloads)
            out[f"{w} -> {r}"] = {"records wrong": len({x[0] for x in wrong}), "values": [list(x) for x in wrong]}
    return out


def main():
    source.check_pins()
    start()
    RUN.mkdir(parents=True, exist_ok=True)
    save = lambda name, x: (RUN / name).write_text(json.dumps(x, indent=1, ensure_ascii=False) + "\n")
    save("buf.json", buf())
    save("golden.json", golden_records())
    slices = source.slices(writer.SLICE)
    total = sum(int((source.rows(m)["total_amount"] * 100).round().sum()) for m in source.MONTHS)
    save("source.json", {"records": sum(source.height(m) for m in source.MONTHS), "total, cents": total})
    for n in (1, 2):
        save(f"grid-{n}.json", grid(slices))
    same = (RUN / "grid-1.json").read_bytes() == (RUN / "grid-2.json").read_bytes()
    print("the second run gives identical counts" if same else "THE TWO RUNS DIFFER")
    sys.exit(not same)


if __name__ == "__main__":
    main()
