"""Change C in steps, over every record: each step, half-moved and complete, and each step rolled back.

The store grows as it would in a deployment. The version 1 records are there from
the start and stay as they are. On entering a state, the writers that have just
moved store their share of the source rows, next to what is already there. Then
the whole store is read, by the readers that are live in that state and by
version 1's reader in any case, and compared with the source record by record,
with brief 01's rules. The store ends up holding every source row in all three
forms, so the result doesn't depend on which half of the services moved first.

After a rollback the older writer is back. The records it then writes are the same
bytes as the ones it wrote before, which are still in the store, so they aren't
stored a second time.

Everything is a count, and the whole sequence runs twice. Writes runs/<RUN>/.
"""

import collections
import json
import multiprocessing
import os
import pathlib
import sys
import time

import psycopg

from measure.grid import FIELDS, kind
from service import reader, source, versions, writer

RUN = pathlib.Path("runs") / os.environ["RUN"]
STORED = {"v1": 1, "both": 2, "new": 3}         # writer -> its partition
READERS = ["v1", "both"]
ALL, HALVES = slice(None), (slice(0, None, 2), slice(1, None, 2))     # of the list of slices of the source

# state, the readers that are live, the writers that are live, what is newly stored on entering it
STEPS = [
    ("0", ["v1"], ["v1"], ("v1", ALL)),
    ("1, half of the readers", ["v1", "both"], ["v1"], None),
    ("1, all readers", ["both"], ["v1"], None),
    ("1, rolled back", ["v1"], ["v1"], None),
    ("2, half of the writers", ["both"], ["v1", "both"], ("both", HALVES[0])),
    ("2, all writers", ["both"], ["both"], ("both", HALVES[1])),
    ("2, rolled back", ["both"], ["v1"], None),
    ("3, half of the writers", ["both"], ["both", "new"], ("new", HALVES[0])),
    ("3, all writers", ["both"], ["new"], ("new", HALVES[1])),
    ("3, rolled back", ["both"], ["both"], None),
]
# The same end without step 2: from the old field straight to the new one.
WITHOUT_STEP_2 = [
    ("3, half of the writers", ["both"], ["v1", "new"], ("new", HALVES[0])),
    ("3, all writers", ["both"], ["new"], ("new", HALVES[1])),
    ("3, rolled back", ["both"], ["v1"], None),
]
codes = {}


def start():
    codes.update({v: versions.VERSIONS[v]() for v in STORED})


def compare(job):
    """One slice of the source against what each writer stored for it, with both readers."""
    writers, month, offset, size = job
    source_rows = {r[0]: tuple(map(versions.cents, r[1:4])) for r in source.rows(month, offset, size).iter_rows()}
    out = {}
    with psycopg.connect() as conn, conn.cursor() as cur:
        for w in writers:
            want, form, cells = dict(source_rows), collections.Counter(), {r: collections.Counter() for r in READERS}
            for rid, _, payload in reader.envelopes(cur, STORED[w], f"{month}/{offset + 1:07}", f"{month}/{offset + size:07}"):
                true = want.pop(rid)
                form["records"] += 1
                form["payload bytes"] += len(payload)
                if w == "both":
                    old, new = codes[w].forms(payload)
                    form["carry both forms"] += old[0] is not None and new[0] is not None
                    form["forms disagree"] += old != new
                for r, c in cells.items():
                    try:
                        got = codes[r].decode(payload)
                    except Exception:
                        c["fail to parse"] += 1
                        continue
                    c["right" if got == true else "wrong value"] += 1
                    c["error in the total, cents"] += (got[0] or 0) - true[0]
                    if got != true:
                        for f, a, b in zip(FIELDS, true, got):
                            c[f"{f}: {kind(a, b)}"] += 1
            if want:
                raise SystemExit(f"{len(want)} rows of {month} were never stored by writer {w}")
            out[w] = (form, cells)
    return month, out


def play(states, slices):
    """Go through the states. [{state, live readers and writers, what is stored, what each reader got}]"""
    here, out, months = collections.defaultdict(set), [], {}
    if states is WITHOUT_STEP_2:
        here["v1"] = set(slices)
    for name, readers, writers, stores in states:
        t = time.perf_counter()
        if stores:
            w, part = stores
            os.environ["SCHEMA"] = w
            writer.write_all(slices[part], keep=bool(here[w]))
            here[w] |= set(slices[part])
        t2 = time.perf_counter()
        jobs = [([w for w in here if s in here[w]], *s) for s in slices]
        form, cells = collections.defaultdict(collections.Counter), collections.defaultdict(collections.Counter)
        months = collections.defaultdict(collections.Counter)
        with multiprocessing.get_context("spawn").Pool(writer.WORKERS, start) as pool:
            for month, part in pool.imap_unordered(compare, jobs):
                for w, (f, by_reader) in part.items():
                    form[w].update(f)
                    months[f"{w} {month}"].update({k: f[k] for k in ("records", "payload bytes")})
                    for r, c in by_reader.items():
                        cells[f"{w} -> {r}"].update(c)
        plain = lambda d: {k: dict(sorted(d[k].items())) for k in sorted(d)}
        out.append({"state": name, "live readers": readers, "live writers": writers, "stored": plain(form), "read": plain(cells)})
        wrong = {r: sum(c["wrong value"] + c["fail to parse"] for k, c in cells.items() if k.endswith(f"-> {r}")) for r in READERS}
        print(f"{name}: stored {sum(f['records'] for f in form.values()):,}; wrong by reader {wrong}; live {readers}; "
              f"{t2 - t:.0f} s to write, {time.perf_counter() - t2:.0f} s to read", flush=True)
    return out, plain(months)


def wrong_for_live_readers(states):
    return sum(c.get("wrong value", 0) + c.get("fail to parse", 0) for s in states
               for k, c in s["read"].items() if k.split(" -> ")[1] in s["live readers"])


def main():
    source.check_pins()
    RUN.mkdir(parents=True, exist_ok=True)
    save = lambda name, x: (RUN / name).write_text(json.dumps(x, indent=1, ensure_ascii=False) + "\n")
    slices = source.slices(writer.SLICE)
    runs = []
    for n in (1, 2):
        with psycopg.connect(autocommit=True) as conn:
            conn.execute(open("postgres/schema.sql").read())
            conn.execute("TRUNCATE trip_records")
        print(f"run {n}", flush=True)
        steps, months = play(STEPS, slices)
        with psycopg.connect(autocommit=True) as conn:
            conn.execute("TRUNCATE trip_records_2, trip_records_3")
        print("without step 2", flush=True)
        without, _ = play(WITHOUT_STEP_2, slices)
        runs.append({"steps": steps, "without step 2": without, "sizes": months})
        save(f"steps-{n}.json", runs[-1])
    same, wrong = runs[0] == runs[1], wrong_for_live_readers(runs[0]["steps"])
    print("the second run gives identical counts" if same else "THE TWO RUNS DIFFER")
    print(f"records read wrongly by a live reader, in all states: {wrong:,}. The hypothesis {'IS DISPROVED' if wrong else 'holds on correctness'}")
    sys.exit(not same or wrong > 0)


if __name__ == "__main__":
    main()
