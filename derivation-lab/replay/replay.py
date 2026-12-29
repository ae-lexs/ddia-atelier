"""Replay October into core.trips as live traffic, open loop, and measure the write side.

    replay.py --rate R --minutes M [--start '2026-10-01 18:00'] [--read] [--name NAME]
    replay.py --rate R --full          the whole month from its first trip, nothing seeded
    replay.py --rate 0 --minutes M     as fast as the connections go, for M minutes (calibration only)

RATE is a multiple of real time. An event due d replayed seconds after the
start is sent d / RATE wall seconds after the clock starts, whether or not
Postgres kept up. Nothing is dropped: late events are sent late, and the lag is
reported. A trip's INSERT and UPDATE go through the same connection, in order,
so the update can never overtake its insert. One statement per commit.

Before the clock starts, October's trips picked up before the start are bulk
loaded: finished ones whole, the ones in progress with their start columns only.

Output: results/<name>/window.json, plus one line of progress per step.
"""

import argparse
import datetime as dt
import json
import multiprocessing as mp
import pathlib
import shutil
import sys
import time
from array import array

sys.path.append("/lab/ingest")
sys.path.append("/lab/measure")
sys.path.append("/lab/copies")

START_COLS = ["pickup_at", "vendor_id", "pickup_zone", "passenger_count", "request_source"]
END_COLS = ["dropoff_at", "dropoff_zone", "rate_code", "payment_type", "store_and_fwd", "trip_distance",
            "fare_amount", "extra", "mta_tax", "tip_amount", "tolls_amount", "improvement_surcharge",
            "total_amount", "congestion_surcharge", "airport_fee", "cbd_congestion_fee"]
INSERT = f"INSERT INTO core.trips (trip_id, {', '.join(START_COLS)}) VALUES (%s{', %s' * len(START_COLS)})"
UPDATE = f"UPDATE core.trips SET {', '.join(f'{c} = %s' for c in END_COLS)}, written_at = now() WHERE trip_id = %s"
SPOOL = pathlib.Path("/tmp/replay")
SIGNALS = pathlib.Path("/lab/results/.signals")
# Upper edges of the latency histogram, in ms: 20 buckets per factor of ten, 0.01 ms to 100 s.
EDGES = [10 ** (k / 20 - 2) for k in range(141)]


CHUNK = 10_000      # events a worker reads ahead at a time


def chunks(path):
    """The rows of a spool file, read ahead by a thread, so that neither the
    whole month in memory nor a disk read stands between two events."""
    import queue
    import threading

    import polars as pl
    q, n = queue.Queue(maxsize=3), pl.scan_parquet(path).select(pl.len()).collect().item()

    def fill():
        try:
            for at in range(0, n, CHUNK):
                q.put(pl.scan_parquet(path).slice(at, CHUNK).collect())
            q.put(None)
        except Exception as e:      # raised in the worker, not lost with the thread
            q.put(e)
    threading.Thread(target=fill, daemon=True).start()
    while (part := q.get()) is not None:
        if isinstance(part, Exception):
            raise part
        for small in part.iter_slices(256):
            yield from small.rows()


def worker(k, ready, go, t0, done, deadline):
    import gc

    import polars as pl
    import psycopg
    kind, due, sent, took = array("b"), array("d"), array("d"), array("f")
    with psycopg.connect(autocommit=True, prepare_threshold=0, application_name=f"replay-{k}") as conn:
        cur = conn.cursor()
        gc.disable()
        events = chunks(SPOOL / f"{k}.parquet")
        ready.wait()
        go.wait()
        zero, clock = t0.value, time.monotonic
        n_start = 3 + len(START_COLS)
        for row in events:
            wait = zero + row[0] - clock()
            if wait > 0:
                time.sleep(wait)
            a = clock()
            if deadline and a - zero > deadline:
                break
            if row[1] == 0:
                cur.execute(INSERT, row[2:n_start])
            else:
                cur.execute(UPDATE, (*row[n_start:], row[2]))
                if cur.rowcount != 1:
                    raise RuntimeError(f"trip {row[2]} ended but isn't in the table")
            b = clock()
            done[k] += 1
            kind.append(row[1]), due.append(row[0]), sent.append(a - zero), took.append((b - a) * 1000)
    pl.DataFrame({"kind": kind, "due": due, "sent": sent, "ms": took},
                 schema={"kind": pl.Int8, "due": pl.Float64, "sent": pl.Float64, "ms": pl.Float32}).write_parquet(SPOOL / f"{k}.out.parquet")


def asks(args, q):
    """How this reader's connection asks: its settings, and whether it reads the view."""
    import reads
    options = reads.SERIAL if args.serial_reader else ""
    if q == "q2" and args.dashboard_work_mem:
        options += f" -c work_mem={args.dashboard_work_mem}MB"
    return {"options": options.strip(), "view": args.view and q == "q2"}


def reader(ready, go, t0, done, args, start, limit):
    """Q1 to Q3 in rounds while the replay runs: Q1 100 times, Q2 and Q3 10 times, one untimed run each first.
    With --read-all the rounds repeat until the window ends."""
    import itertools
    import polars as pl
    import reads
    due = pl.read_parquet(SPOOL / "due.parquet")["due"]
    out = {q: [] for q in reads.QUERIES}
    ready.wait()
    go.wait()
    time.sleep(max(0, t0.value - time.monotonic()))
    clock = lambda: time.monotonic() - t0.value
    now = lambda: start + dt.timedelta(seconds=clock() * args.rate)
    spans = []      # every run, untimed ones and EXPLAINs too: [from, to, query]
    def during(q, f):
        at = clock()
        got = f(q, now(), **asks(args, q))
        spans.append([round(at, 4), round(clock(), 4), q])
        return got
    for q in reads.QUERIES:
        during(q, reads.run)
    explains = {q: during(q, reads.explain) for q in reads.QUERIES} if args.read_all else {}
    for _ in itertools.count() if args.read_all else range(10):
        if clock() > limit:
            break
        for q, times in (("q1", 10), ("q2", 1), ("q3", 1)):
            for _ in range(times):
                if clock() > limit:
                    break
                committed, sent = sum(done), clock()
                ms, n = during(q, reads.run)
                # Events due when the answer arrives, less those surely in its snapshot.
                behind = int(due.search_sorted(clock(), side="right")) - committed
                out[q].append({"at": round(sent, 3), "ms": ms, "rows": n, "events_behind": behind})
    if not args.read_all and clock() < limit:
        explains = {q: during(q, reads.explain) for q in reads.QUERIES}
    (SPOOL / "reads.json").write_text(json.dumps({"runs": out, "explain": explains, "spans": spans, "ended_at": clock()}))


# The paced readers: seconds between questions, and when the first is asked. Q1 asked
# every 5 s until ADR-001 was drafted; its limit counts what is on the screen.
# Each reader has its own schedule; Q3's meets the other two, the worst moment.
PACE = {"q1": (2, 0), "q2": (30, 0), "q3": (300, 150)}


# Brief 02, part B: a copy is brought up to date every --keep-every seconds. The first
# time is two seconds before a dashboard read, so that a read meets that work each time.
KEEP_FROM = 28


def cpu_s():
    """This process's CPU so far, all its threads: DuckDB's work happens here, Postgres's doesn't."""
    import resource
    r = resource.getrusage(resource.RUSAGE_SELF)
    return r.ru_utime + r.ru_stime


def keeper(ready, go, t0, done, args, start, limit, as_of):
    """Refreshes the view or exports the new trips, on a schedule. as_of is the due
    time of the first event the published copy may lack."""
    import polars as pl
    import psycopg

    import parquet
    import view
    due = pl.read_parquet(SPOOL / "due.parquet")["due"]
    every, at, out = args.keep_every, KEEP_FROM, []
    with psycopg.connect(autocommit=True, application_name="keeper") as conn:
        duck = parquet.connect() if args.parquet else None
        ready.wait()
        go.wait()
        clock = lambda: time.monotonic() - t0.value
        while at < limit:
            time.sleep(max(0, at - clock()))
            committed, began, c0 = sum(done), clock(), cpu_s()
            run = {"at": round(began, 4)}
            if args.view:
                view.refresh(conn, start + dt.timedelta(seconds=began * args.rate))
                behind = 0
            else:
                naive, snap = conn.execute("SELECT now()::text, pg_current_snapshot()::text").fetchone()
                now = conn.execute("SELECT clock_timestamp()").fetchone()[0]
                rows, size, until = parquet.export(conn, duck, args.name)
                behind = (now - until).total_seconds()
                run |= {"rows": rows, "bytes": size, "position_behind_s": round(behind, 3), "naive": [naive, snap]}
            as_of.value = (due[committed] if committed < len(due) else began) - behind
            out.append(run | {"until": round(clock(), 4), "ms": round((clock() - began) * 1000, 1), "client_cpu_s": round(cpu_s() - c0, 4)})
            at += every
    (SPOOL / "keeper.json").write_text(json.dumps(out))


def paced(q, ready, go, t0, done, args, start, limit, as_of):
    """One reader that asks on a schedule, whether or not the last answer was quick."""
    import polars as pl
    import reads
    due = pl.read_parquet(SPOOL / "due.parquet")["due"]
    every, at = PACE[q]
    out = []
    copied = args.view and q == "q2" or args.parquet and q in ("q2", "q3")
    if args.parquet and copied:
        import parquet
        duck = parquet.connect()
    ready.wait()
    go.wait()
    clock = lambda: time.monotonic() - t0.value
    while at < limit:
        time.sleep(max(0, at - clock()))
        committed, asked, c0, copy_as_of = sum(done), clock(), cpu_s(), as_of.value
        now = start + dt.timedelta(seconds=asked * args.rate)
        if copied and args.parquet:
            t = time.perf_counter()
            n = len(duck.execute(parquet.text(q, now, args.name)).fetchall())
            ms = round((time.perf_counter() - t) * 1000, 2)
        else:
            ms, n = reads.run(q, now, **asks(args, q))
        got = clock()
        # The first event the snapshot may lack: the answer is as old as the moment it was due.
        missing = copy_as_of if copied else due[committed] if committed < len(due) else got
        out.append({"at": round(asked, 4), "until": round(got, 4), "late_s": round(asked - at, 3), "ms": ms, "rows": n,
                    "events_behind": int(due.search_sorted(got, side="right")) - committed, "stale_s": round(max(0, got - missing), 3), "client_cpu_s": round(cpu_s() - c0, 4)})
        at += every
    (SPOOL / f"reads-{q}.json").write_text(json.dumps(out))


def quantiles(s):
    if s.is_empty():
        return None
    r = {"n": s.len(), "p50": s.quantile(.5), "max": s.max()}
    if s.len() >= 100:
        r |= {"p95": s.quantile(.95), "p99": s.quantile(.99)}
    return {k: round(v, 3) for k, v in r.items()}


def summarize(ev, minutes):
    import polars as pl
    ev = ev.with_columns(((pl.col("sent") - pl.col("due")) * 1000).alias("lag"))
    out = {}
    for name, k in (("insert", 0), ("update", 1)):
        e = ev.filter(pl.col("kind") == k)
        hist = e["ms"].hist(bins=[0.0, *EDGES, 1e9])["count"].to_list() if e.height else []
        out[name] = {"commit_ms": quantiles(e["ms"]), "commit_ms_histogram": hist}
    # Inserts and updates together, sent while the window was open: a replay that is
    # late goes on after it, when the reader has stopped.
    out["in_window"] = {"commit_ms": quantiles(ev.filter(pl.col("sent") < minutes * 60)["ms"])}
    out["lag_ms"] = quantiles(ev["lag"].clip(0))
    last = ev.filter(pl.col("due") >= ev["due"].max() - 60)
    out["lag_ms_last_minute"] = quantiles(last["lag"].clip(0))
    out["finished_after_schedule_s"] = round((ev["sent"] + ev["ms"] / 1000).max() - ev["due"].max(), 2)
    out["per_10s"] = (ev.group_by((pl.col("sent") // 10 * 10).cast(pl.Int64).alias("t"))
                      .agg(pl.len().alias("events"), pl.col("ms").median().round(3).alias("commit_p50"),
                           pl.col("ms").quantile(.99).round(3).alias("commit_p99"), pl.col("lag").max().round(1).alias("lag_max"))
                      .sort("t").to_dicts())
    return out


def by_query(ev, spans, limit):
    """Commit times by the queries that were running when the event was sent ("q1+q2" if both); "none" if no query was."""
    import polars as pl
    e = ev.filter(pl.col("sent") < limit).sort("sent")
    for q in ("q1", "q2", "q3"):
        runs = pl.DataFrame([s[:2] for s in spans if s[2] == q], schema={"at": pl.Float64, "until": pl.Float64}, orient="row").sort("at")
        e = e.join_asof(runs, left_on="sent", right_on="at").with_columns(
            pl.when(pl.col("sent") < pl.col("until")).then(pl.lit(q)).alias(q)).drop("at", "until", strict=False)
    e = e.with_columns(pl.concat_str("q1", "q2", "q3", separator="+", ignore_nulls=True).alias("q"))
    return {(q or "none"): quantiles(e.filter(pl.col("q") == q)["ms"]) for q in sorted(e["q"].unique().to_list())}


def wait_for_go(token):
    """scripts/window.sh sees the host's load, this process doesn't: say that the
    preparation is over, and start when the script finds the machine quiet. The
    token names this window, so files left by an earlier one don't count."""
    says = lambda f: (SIGNALS / f).exists() and (SIGNALS / f).read_text().strip() == token
    (SIGNALS / "ready").write_text(token)
    limit = time.monotonic() + 600
    while not says("go"):
        if says("stop") or time.monotonic() > limit:
            sys.exit(3)
        time.sleep(.1)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--rate", type=float, required=True)
    p.add_argument("--minutes", type=float, default=10)
    p.add_argument("--start", default="2026-10-01 18:00:00")
    p.add_argument("--full", action="store_true")
    p.add_argument("--seed-only", action="store_true", help="load the state at --start and stop: the idle reads run on it")
    p.add_argument("--read", action="store_true")
    p.add_argument("--read-all", action="store_true", help="with --read: repeat the queries until the window ends")
    p.add_argument("--paced", action="store_true", help="three readers on their own schedules (PACE), instead of --read")
    p.add_argument("--serial-reader", action="store_true", help="with --paced: no parallel query on the readers' connections")
    p.add_argument("--dashboard-work-mem", type=int, metavar="MB", help="work_mem of the dashboard's connection only")
    p.add_argument("--dispatcher-index", action="store_true", help="create the partial index of trips in progress before seeding; reset-replay drops it")
    p.add_argument("--pickup-index", action="store_true", help="create a BRIN index on pickup_at before seeding, so that Q2 skips older months; reset-replay drops it")
    p.add_argument("--view", action="store_true", help="Q2 reads a materialized view, refreshed every --keep-every seconds")
    p.add_argument("--keep-every", type=int, default=60, help="seconds between refreshes or exports")
    p.add_argument("--parquet", metavar="INDEX", choices=["none", "brin", "btree", "recent"], help="with --paced: Q2 and Q3 read a Parquet copy, exported every minute with this index on written_at")
    p.add_argument("--watch", action="store_true", help="sample what the writers wait on, CPU and disk (measure/watch.py)")
    p.add_argument("--wait-for-go", metavar="TOKEN", help="when prepared, wait for scripts/window.sh to find the machine quiet")
    p.add_argument("--live-fillfactor", type=int, help="set core.trips to this before seeding: history pages keep theirs")
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--name", required=True)
    args = p.parse_args()

    import polars as pl
    import psycopg
    import machine
    import pgstate
    import reads
    import trips
    import watch

    if args.watch and (args.full or not args.rate):
        sys.exit("--watch needs a window of known length")
    C = pl.col
    conn = psycopg.connect(autocommit=True)
    state = pgstate.load_state(conn)
    if conn.execute("SELECT max(trip_id) FROM core.trips").fetchone()[0] != state["max_trip_id"]:
        sys.exit("core.trips holds replayed trips: run make reset-replay first")

    # Text columns are read only for the seeds and one worker's share at a time.
    month = pl.scan_parquet(trips.prepared_file(trips.LIVE)).with_columns(C("trip_id") + state["max_trip_id"])
    live = month.select("trip_id", "_pu", "_do", (C("fare_amount").cast(pl.Decimal(10, 2)) * 100).cast(pl.Int64).alias("cents")).collect()
    start = live["_pu"].min() if args.full else dt.datetime.fromisoformat(args.start)
    # Calibration is unpaced: take ten replayed days of events and stop on the clock.
    span = None if args.full else dt.timedelta(minutes=args.minutes * args.rate) if args.rate else dt.timedelta(days=10)
    end = live["_do"].max() + dt.timedelta(seconds=1) if args.full else start + span
    if not args.full and end > trips.bounds(trips.LIVE)[1]:
        sys.exit(f"the window would end at {end}, after the replayed month")

    running = C("_do") > start
    seeds = month.filter(C("_pu") < start).with_columns([pl.when(running).then(None).otherwise(C(c)).alias(c) for c in END_COLS]).collect()
    in_progress = live.filter((C("_pu") < start) & running).height
    speed = args.rate or 1e12       # unpaced: everything is due at once, still in order
    since = lambda c: ((C(c) - start).dt.total_microseconds() / 1e6 / speed).alias("due")
    starts, ends = (C("_pu") >= start) & (C("_pu") < end), (C("_pu") < end) & (C("_do") > start) & (C("_do") < end)
    over = (C("_pu") < end) & (C("_do") < end)      # finished when the replay ends, seeds included
    expect = {"rows": live.filter(C("_pu") < end).height, "ended": live.filter(over).height,
              "fare_cents": live.filter(over)["cents"].sum()}
    if args.live_fillfactor:
        conn.execute(f"ALTER TABLE core.trips SET (fillfactor = {args.live_fillfactor:d})")
    index_s = None
    if args.dispatcher_index:
        t = time.perf_counter()
        conn.execute("CREATE INDEX trips_in_progress ON core.trips (pickup_zone) WHERE dropoff_at IS NULL")
        index_s = round(time.perf_counter() - t, 2)
    pickup_s = None
    if args.pickup_index:
        t = time.perf_counter()
        conn.execute("CREATE INDEX trips_pickup_at ON core.trips USING brin (pickup_at)")
        pickup_s = round(time.perf_counter() - t, 2)
    heap_before_seeds = pgstate.snapshot(conn)["size"]["heap"]
    with conn.transaction(), conn.cursor() as cur:
        trips.copy_rows(cur, seeds)
    n_seeds = seeds.height
    del seeds
    built = {}
    if args.view or args.parquet:
        import parquet
        import view
        t = time.perf_counter()
        if args.view:
            view.create(conn, start)
        else:
            index_from = conn.execute("SELECT now()::text").fetchone()[0]
            if parquet.INDEXES[args.parquet]:
                conn.execute(parquet.INDEXES[args.parquet].replace("{since}", index_from))
            built["index_s"], t = round(time.perf_counter() - t, 2), time.perf_counter()
            duck = parquet.connect()
            built["rows"], built["bytes"], _ = parquet.create(conn, duck, args.name)
        built["rebuild_s"] = round(time.perf_counter() - t, 2)
    if args.seed_only:
        conn.execute("ANALYZE core.trips")
        conn.execute("CHECKPOINT")
        print(f"seeded October up to {start}: {n_seeds:,} trips, {in_progress:,} of them in progress")
        return
    shutil.rmtree(SPOOL, ignore_errors=True)
    SPOOL.mkdir()
    nulls = lambda cols: [pl.lit(None, pl.String).alias(c) for c in cols]
    n_workers = args.workers
    for k in range(n_workers):
        mine = month.filter(C("trip_id") % n_workers == k).collect()
        pl.concat([
            mine.filter(starts).select(since("_pu"), pl.lit(0, pl.Int8).alias("kind"), "trip_id", *START_COLS, *nulls(END_COLS)),
            mine.filter(ends).select(since("_do"), pl.lit(1, pl.Int8).alias("kind"), "trip_id", *nulls(START_COLS), *END_COLS),
        ]).sort("due", "kind", "trip_id").write_parquet(SPOOL / f"{k}.parquet", row_group_size=CHUNK)
        del mine
    pl.concat([live.filter(starts).select(since("_pu")), live.filter(ends).select(since("_do"))]).sort("due").write_parquet(SPOOL / "due.parquet")
    n_ins, n_upd = live.filter(starts).height, live.filter(ends).height
    n_events = n_ins + n_upd
    del live
    print(f"{args.name}: from {start}, {in_progress:,} trips in progress; {n_ins:,} starts and {n_upd:,} ends to send", flush=True)

    ctx = mp.get_context("spawn")
    go, t0 = ctx.Event(), ctx.Value("d", 0.0)
    done = ctx.RawArray("q", n_workers)
    ready = ctx.Barrier(n_workers + 1 + args.read + args.watch + len(PACE) * args.paced + bool(built))
    as_of = ctx.Value("d", 0.0)     # the copy is built from the state at the window's start
    deadline = 0 if args.rate else args.minutes * 60
    mem = lambda f: int(pathlib.Path(f"/sys/fs/cgroup/{f}").read_text())
    procs = [ctx.Process(target=worker, args=(k, ready, go, t0, done, deadline)) for k in range(n_workers)]
    if args.read:
        procs.append(ctx.Process(target=reader, args=(ready, go, t0, done, args, start, args.minutes * 60)))
    if args.paced:
        procs += [ctx.Process(target=paced, args=(q, ready, go, t0, done, args, start, args.minutes * 60, as_of)) for q in PACE]
    if built:
        procs.append(ctx.Process(target=keeper, args=(ready, go, t0, done, args, start, args.minutes * 60, as_of)))
    if args.watch:
        procs.append(ctx.Process(target=watch.watch, args=(ready, go, t0, args.minutes * 60, SPOOL / "watch.json")))
    for x in procs:
        x.start()
    while ready.n_waiting < len(procs):
        if any(x.exitcode is not None for x in procs):
            sys.exit("a replay process failed before the start")
        time.sleep(.05)

    conn.execute("CHECKPOINT")
    if args.wait_for_go:
        wait_for_go(args.wait_for_go)
        conn.execute("CHECKPOINT")      # almost nothing to write: every window starts just after one
    pgstate.reset(conn)
    before, box0 = pgstate.snapshot(conn), machine.sample(conn)
    wall0 = time.time()
    t0.value = time.monotonic() + 0.5
    ready.wait()
    go.set()
    scores, sampled = [], 0.0
    for x in procs:
        while x.is_alive():
            x.join(1)
            if time.monotonic() - sampled >= 5:
                sampled = time.monotonic()
                scores.append({"at": round(sampled - t0.value, 1), **pgstate.scores(conn)})
            if any(y.exitcode not in (None, 0) for y in procs):
                for y in procs:
                    y.kill()
                sys.exit("a replay process failed: the run is void")
    wall1 = time.time()
    box1 = machine.sample(conn)
    time.sleep(1.5)     # backends flush their counters when they exit
    after = pgstate.snapshot(conn)

    ev = pl.concat([pl.read_parquet(f) for f in sorted(SPOOL.glob("*.out.parquet"))])
    out = {"name": args.name, "rate": args.rate, "minutes": args.minutes, "full": args.full, "workers": n_workers, "with_reads": args.read,
           "replay_from": str(start), "replay_to": str(end), "seeded_in_progress": in_progress, "load_state": {k: str(v) for k, v in state.items()},
           "wall_from": wall0, "wall_to": wall1, "wall_s": round(wall1 - wall0, 1),
           "events": {"scheduled": n_events, "sent": ev.height, "inserts": n_ins, "updates": n_upd, "offered_per_s": round(n_events / args.minutes / 60, 1) if args.rate and not args.full else None},
           "events_per_s": round(ev.height / (wall1 - wall0), 1),
           "client": {"in_statements_s": round(ev["ms"].sum() / 1000, 1), "available_s": round(n_workers * (wall1 - wall0), 1)},
           "replayer_memory_mb": {"at_the_end": mem("memory.current") // 10**6, "peak": mem("memory.peak") // 10**6},
           "timing": summarize(ev, args.minutes), "postgres": pgstate.diff(before, after), "machine": machine.diff(box0, box1)}
    out["live_fillfactor"] = args.live_fillfactor or state["fillfactor"]
    out["heap_before_seeds"], out["seeds"] = heap_before_seeds, n_seeds
    out["autovacuum_scores"] = scores
    if args.read:
        out["reads"] = json.loads((SPOOL / "reads.json").read_text())
        out["reads"]["whole_window"] = args.read_all
        out["timing"]["by_query"] = by_query(ev, out["reads"]["spans"], args.minutes * 60)
    if args.paced:
        runs = {q: json.loads((SPOOL / f"reads-{q}.json").read_text()) for q in PACE}
        out["paced"] = {"serial": args.serial_reader, "pace": PACE, "runs": runs}
        out["timing"]["by_query"] = by_query(ev, [[r["at"], r["until"], q] for q, rs in runs.items() for r in rs], args.minutes * 60)
    out["dashboard_work_mem_mb"] = args.dashboard_work_mem
    if args.dispatcher_index:
        out["dispatcher_index"] = {"create_s": index_s}
    if args.pickup_index:
        out["pickup_index"] = {"create_s": pickup_s}
    if args.watch:
        out["watch"] = json.loads((SPOOL / "watch.json").read_text())
    # An autovacuum still at work would be cancelled by the manual VACUUM, and its cost lost.
    out["waited_for_autovacuum_s"] = pgstate.wait_for_autovacuum(conn)
    out["vacuum_from"] = time.time()
    out["vacuum"] = pgstate.vacuum(conn)
    if args.rate:
        rows, ended, cents = conn.execute(
            "SELECT count(*), count(dropoff_at), coalesce((sum(fare_amount) * 100)::bigint, 0) FROM core.trips WHERE trip_id > %s", (state["max_trip_id"],)).fetchone()
        got = {"rows": rows, "ended": ended, "fare_cents": cents}
        out["check"] = {"expected": expect, "got": got, "ok": got == expect and ev.height == n_events}
    if built:
        kept = json.loads((SPOOL / "keeper.json").read_text())
        out["copy"] = {"kind": "view" if args.view else "parquet", "index": args.parquet, "every_s": args.keep_every, "built": built, "runs": kept}
        if args.parquet:        # the last trips, then the table and the copy side by side
            out["copy"]["skipped_by_now"] = parquet.skipped(conn, [r["naive"] for r in kept])
            out["copy"]["before_the_last_export"] = parquet.reconcile(conn, duck, args.name)
            time.sleep(.3)
            out["copy"]["last_export"] = parquet.export(conn, duck, args.name)[:2]
            out["copy"]["reconciled"] = parquet.reconcile(conn, duck, args.name)
            sizes = sorted(p.stat().st_size for p in parquet.folder(args.name).glob("trips-*.parquet"))
            out["copy"]["files"] = {"count": len(sizes), "bytes": sum(sizes), "sizes": sizes}
    if args.paced:      # the plans, on the idle table the window left
        out["paced"]["explain"] = {q: reads.explain(q, end, **asks(args, q)) for q in PACE}
    dest = pathlib.Path("/lab/results") / args.name
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "window.json").write_text(json.dumps(out, indent=1, default=str) + "\n")
    t = out["timing"]
    print(f"{args.name}: {ev.height:,} events in {out['wall_s']} s ({out['events_per_s']:,}/s), finished {t['finished_after_schedule_s']} s after the schedule; "
          f"commit p50 insert {t['insert']['commit_ms']['p50']} ms, update {t['update']['commit_ms']['p50']} ms; wrote results/{args.name}/window.json")
    if args.rate and not out["check"]["ok"]:
        sys.exit(f"the table doesn't match the source: {out['check']}")


if __name__ == "__main__":
    main()
