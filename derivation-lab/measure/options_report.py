"""runs/<run>/ -> reports/OPTIONS.md: brief 02, one row per option, each value next to the baseline's.

    options_report.py RUN COPIES PICKUP [ROOT] [OUT]     RUN: part A, COPIES: part B, PICKUP: two indexes
"""

import json
import pathlib
import statistics as st
import sys

sys.path.append("/lab/measure")

import report

BASE = "reader-20261228/no-reader"
OPTIONS = [("paced", "1. Paced readers, no copy"), ("serial", "2. No parallel query for the readers"), ("index", "3. Dispatcher index")]
COPIES = [("view", "4. Index, and a materialized view for Q2"), ("parquet", "5. Index, and a Parquet copy with DuckDB for Q2 and Q3")]
ANSWER_MS = {"q1": 100, "q2": 1000, "q3": 5000}
STALE_S = {"q1": 5, "q2": 300, "q3": 3600}
SYNC = {"paced": "not needed", "serial": "not needed", "index": "inside the write", "view": "every minute, in full", "parquet": "every minute, new trips only; its BRIN index inside the write"}
LOST = {"paced": "nothing to lose: one table", "serial": "nothing to lose: one table",
        "index": "can't be lost by the application: Postgres writes the index with the row. `amcheck` detects corruption, `REINDEX` repairs it",
        "view": "the next refresh repairs it, because it starts again from the table. A refresh that stops running shows only in the view's age, which something has to watch",
        "parquet": "nothing repairs it by itself. Comparing count and fares with the table detects it; a rebuild repairs it"}


def load(p):
    d = json.loads((p / "window.json").read_text())
    d["host"] = json.loads((p / "host.json").read_text())
    d["cpu"] = json.loads((p / "query-cpu.json").read_text()) if (p / "query-cpu.json").exists() else None
    d["pickup_cpu"] = json.loads((p / "pickup-cpu.json").read_text()) if (p / "pickup-cpu.json").exists() else None
    d["copy_cpu"] = json.loads((p / "copy-cpu.json").read_text()) if (p / "copy-cpu.json").exists() else None
    return d


def answer(rs):
    """Protocol v1: a p95 needs 100 runs, otherwise the median."""
    ms = sorted(r["ms"] for r in rs)
    return ("p95", ms[-(-95 * len(ms) // 100) - 1]) if len(ms) >= 100 else ("median", st.median(ms))


def both(x):
    return x["server_cpu_s"] + x["client_cpu_s"]


def ends(runs):
    c = sorted(map(both, runs))
    return c[0], c[-1]


def mid(runs):
    return st.median(map(both, runs))


def copies_section(w, table, ds):
    """Part B: window totals, the dashboard's bill, the break-even, and the checks of the Parquet copy."""
    v, p, i = ds["view"], ds["parquet"], ds["index"]
    cv, cp = v["copy_cpu"], p["copy_cpu"]
    total = lambda d: (d["machine"]["cores_postgres"] + d["machine"]["cores_tools"]) * d["wall_s"]
    writers = writer_cpu
    n = len(v["copy"]["runs"])
    w("## 5. The dashboard's copies")
    w()
    w("**Total CPU over each window.** Postgres and the tools container (replayer, clients, DuckDB) together. This is the figure to compare; single queries are noisy.")
    w()
    table(["Window", "Postgres CPU-s", "Tools CPU-s", "Total CPU-s", "Against option 3", "Writers' CPU-s in Postgres"],
          [[name, round(d["machine"]["cores_postgres"] * d["wall_s"]), round(d["machine"]["cores_tools"] * d["wall_s"]), round(total(d)), f"{total(d) - total(i):+.0f}", round(writers(d))]
           for name, d in (("3. Dispatcher index", i), ("4. View", v), ("5. Parquet copy", p))])
    w("Option 5 also takes Q3's two runs off Postgres; option 4 leaves them there.")
    w()
    extra = max(0.0, writers(p) - writers(i))
    keep_v, keep_p = cv["refresh concurrently"], cp["export of one minute"]
    read_v, read_p = cv["q2 on the copy"], cp["q2 on the copy"]
    reads = len(v["paced"]["runs"]["q2"])
    bill = lambda f, keep, read, more: n * f(keep) + reads * f(read) + more
    lo, hi = (lambda r: ends(r)[0]), (lambda r: ends(r)[1])
    w(f"**The dashboard's bill for 10 minutes,** by the definition in [`docs/method.md`](../docs/method.md): {n} refreshes or exports and {reads} reads, from the single-run ranges below. The export's index is charged as the writers' extra CPU against option 3, one window each.")
    w()
    table(["Copy", "Each refresh or export, CPU-s", "Each read of Q2, CPU-s", "Index, CPU-s per window", "Bill, CPU-s: median (range)"],
          [["View", f"{lo(keep_v):.2f} to {hi(keep_v):.2f}", f"{lo(read_v):.3f} to {hi(read_v):.3f}", 0, f"**{bill(mid, keep_v, read_v, 0):.1f}** ({bill(lo, keep_v, read_v, 0):.1f} to {bill(hi, keep_v, read_v, 0):.1f})"],
           ["Parquet with DuckDB", f"{lo(keep_p):.2f} to {hi(keep_p):.2f}", f"{lo(read_p):.3f} to {hi(read_p):.3f}", round(extra, 1), f"**{bill(mid, keep_p, read_p, extra):.1f}** ({bill(lo, keep_p, read_p, extra):.1f} to {bill(hi, keep_p, read_p, extra):.1f})"]])
    per_min = extra / v["minutes"]
    even = lambda kv, kp, rp, rv: (kv - kp - per_min) / (rp - rv)
    w("**Break-even.** The view is dear to refresh and cheap to read; the copy is the reverse. With one refresh or export a minute, the view becomes cheaper when the reads per minute exceed "
      "(refresh − export − index) ÷ (DuckDB read − view read) = "
      f"({mid(keep_v):.2f} − {mid(keep_p):.2f} − {per_min:.2f}) ÷ ({mid(read_p):.3f} − {mid(read_v):.3f}) = **{even(mid(keep_v), mid(keep_p), mid(read_p), mid(read_v)):.0f} dashboard reads per minute** "
      f"(range {even(lo(keep_v), hi(keep_p), hi(read_p), lo(read_v)):.0f} to {even(hi(keep_v), lo(keep_p), lo(read_p), hi(read_v)):.0f}). The dashboard here makes 2. Calculated from the idle costs, not measured at that load.")
    w()
    slow = mid(keep_v) / 4
    w(f"**The interval matters more to the view.** Its refresh costs the same however rarely it runs; the copy takes in the same trips either way. Refreshed every 4 minutes, which would still fit the 5-minute budget, the view would cost about {10 * slow + reads * mid(read_v):.0f} CPU-seconds per 10 minutes, "
      f"and the break-even would drop to about {(slow - mid(keep_p) - per_min) / (mid(read_p) - mid(read_v)):.0f} reads per minute. Calculated, with the export left at one a minute.")
    w()
    single = [("View", "q2 on the table"), ("View", "q2 on the copy"), ("View", "refresh concurrently"), ("View", "refresh, blocking readers"),
              ("Parquet", "q2 on the table"), ("Parquet", "q2 on the copy"), ("Parquet", "q2, DuckDB over the Postgres rows"),
              ("Parquet", "q3 on the table"), ("Parquet", "q3 on the copy"), ("Parquet", "q3, DuckDB over the Postgres rows"), ("Parquet", "export of one minute")]
    w("**Single runs,** idle, after each window. DuckDB over the Postgres rows cost about as much as Postgres. In that test it still pulled every row out of Postgres, so it shows only that the engine doesn't help when it has to read rows. It doesn't show that the engine adds nothing over the Parquet files: there, layout and engine were not separated.")
    w()
    rows = []
    for k, q in single:
        r = (cv if k == "View" else cp)[q]
        s = sorted(x["ms"] for x in r)
        rows.append([k, q, len(r), f"{s[0]:,.0f} to {s[-1]:,.0f}" if len(r) > 1 else f"{s[0]:,.0f}", f"{lo(r):.3f} to {hi(r):.3f}" if len(r) > 1 else f"{lo(r):.3f}"])
    table(["After window", "What", "Runs", "ms", "CPU-s, server and client"], rows)
    during = lambda d: d["copy"]["runs"]
    w(f"During the windows a refresh took {min(r['ms'] for r in during(v)):,.0f} to {max(r['ms'] for r in during(v)):,.0f} ms and wrote {v['postgres']['refreshes']['wal_bytes'] / max(1, v['postgres']['refreshes']['calls']) / 1e6:.1f} MB of WAL; "
      f"an export took {min(r['ms'] for r in during(p)):,.0f} to {max(r['ms'] for r in during(p)):,.0f} ms.")
    w()
    g = ds["growth"]
    w("**The refresh as history grows.** Idle table; the view always covers the last 30 days.")
    w()
    table(["Months of history", "Trips", "Table MB", "Refresh ms, median (range)", "CPU-s, median (range)"],
          [[m, x["rows"], round(x["table_mb"]), *(f"{st.median(r[k] for r in x['runs']):,.{n}f} ({min(r[k] for r in x['runs']):,.{n}f} to {max(r[k] for r in x['runs']):,.{n}f})" for k, n in (("ms", 0), ("cpu_s", 1)))] for m, x in g.items()])

    w("### The Parquet copy's checks")
    w()
    c, slow, e, diff = p["copy"], ds["slow"], cp["export_plan"], cp["differences"]
    w(f"- **Finding the new trips:** the export reads {e['pages']:,} of the table's {e['table_pages']:,} pages ({100 * e['pages'] / e['table_pages']:.1f}%) through the BRIN index ({p['postgres']['size_after']['written_at_index'] / 1e6:.2f} MB).")
    w(f"- **Skipped trips, in the window:** exports up to `now()` would have skipped {sum(c['skipped_by_now'])} trips in {len(c['skipped_by_now'])} exports. "
      f"**Forced** (`copies/slow_commit.py`, one trip written first and committed last): up to `now()`, {len(slow['up_to_now']['skipped'])} trip skipped for good; up to the oldest open transaction, {len(slow['up_to_the_oldest_open_transaction']['skipped'])}. "
      f"The price is that a transaction left open holds the copy back. The position was {min(r['position_behind_s'] for r in during(p)):.2f} to {max(r['position_behind_s'] for r in during(p)):.2f} s behind the clock.")
    w(f"- **Reconciled** after the window and one last export: {c['reconciled']['copy'][0]:,} trips and {c['reconciled']['copy'][2]:,} cents of fares in the copy, {c['reconciled']['table'][0]:,} and {c['reconciled']['table'][2]:,} in the table; {'they match' if c['reconciled']['ok'] else '**they do not match**'}, with no trip twice.")
    new = c["files"]["sizes"][:-1]
    trips, size = sum(r["rows"] for r in during(p)), sum(r["bytes"] for r in during(p))
    day = 4_165_220 / 31
    w(f"- **Files:** one a minute is **1,440 a day** ({len(new)} here, beside the first one of {c['files']['sizes'][-1] / 1e6:,.0f} MB). At `RATE` 2000 a file holds about {trips / len(during(p)):,.0f} trips and {size / len(during(p)) / 1e6:.1f} MB. "
      f"At the city's real pace, about {day:,.0f} finished trips a day, it would hold about {day / 1440:.0f}, so a day would leave 1,440 tiny files. What reading or merging that many costs is not measured.")
    w(f"- **Different answers:** the copy lacks trips in progress. Q2 counts them in Postgres: {diff['q2_trips'][0]:,} trips against {diff['q2_trips'][1]:,}, exactly the {diff['in_progress']:,} in progress, in {diff['q2_rows_with_other_trips']} of {diff['q2_rows'][0]:,} rows"
      + (f"; {diff['q2_rows'][0] - diff['q2_rows'][1]} rows are missing from the copy because all their trips are in progress" if diff['q2_rows'][0] != diff['q2_rows'][1] else "")
      + f". Revenue differs in {diff['q2_rows_with_other_revenue']} rows, and average durations by at most {diff['q2_largest_duration_difference_ms']} ms (rounding). Q3 is {'the same' if diff['q3_same'] else '**not the same**'}: its filters already leave out trips in progress.")
    w()

def pickup_section(w, table, d, i, copies, limit):
    """The last option: two indexes and no copy, a 3-minute window and idle runs with and without the new index."""
    c, runs, cv, cp = d["pickup_cpu"], d["pickup_cpu"]["runs"], copies["view"]["copy_cpu"], copies["parquet"]
    ms = lambda r: [x["ms"] for x in r]
    span = lambda v, n=0: f"{st.median(v):,.{n}f} ({min(v):,.{n}f} to {max(v):,.{n}f})"
    cpu = lambda r: [both(x) for x in r]
    q2, wal = ms(d["paced"]["runs"]["q2"]), lambda x: x["postgres"]["statements"]["update"]["wal_bytes"] / x["postgres"]["statements"]["update"]["calls"]
    p95 = d["timing"]["in_window"]["commit_ms"]["p95"]
    plan, nodes = d["paced"]["explain"]["q2"]["plan"]["Plan"], {}
    stack = [plan]
    while stack:
        n = stack.pop()
        nodes[n["Node Type"]] = n
        stack += n.get("Plans", [])
    scan, sort = nodes["Bitmap Heap Scan"], nodes["Sort"]
    w("## 6. Two indexes and no copy")
    w()
    w(f"Q2 needs 30 days but read the whole table. A BRIN index on `pickup_at`, beside the dispatcher index, lets it skip the older months: {c['plans']['with']['pages']:,} pages read instead of {c['plans']['without']['pages']:,}, "
      f"{100 * c['plans']['with']['pages'] / c['table_pages']:.0f}% of the table. **Exploration: one window of {d['minutes']:g} minutes,** paced readers, then idle runs on the table it left, in turns with and without the index.")
    w()
    table(["", "Q2 ms, median (range)", "Q2 CPU-s", "View refresh ms", "View refresh CPU-s"],
          [[f"Idle, {k} the index ({len(runs[f'q2 {k}'])} runs of Q2, {len(runs[f'refresh {k}'])} refreshes)", span(ms(runs[f"q2 {k}"])), span(cpu(runs[f"q2 {k}"]), 1), span(ms(runs[f"refresh {k}"])), span(cpu(runs[f"refresh {k}"]), 1)] for k in ("with", "without")]
          + [[f"In the window, with it ({len(q2)} runs)", span(q2), None, None, None]])
    w(f"- **Q2 misses 1 s:** {st.median(q2):,.0f} ms in the window, {st.median(ms(runs['q2 with'])):,.0f} ms idle. Both are more than 10% over, the margin set beforehand for \"too close to call\". In the plan taken after the window, the scan is done after {scan['Actual Total Time']:,.0f} of {plan['Actual Total Time']:,.0f} ms. The rest is sorting and grouping {scan['Actual Rows'] * scan['Actual Loops'] / 1e6:.1f} million trips, and the sort spills to disk ({sort['Sort Method']}) at the default `work_mem` of 4 MB. An index on `pickup_at` can't shorten that. More `work_mem` was tried afterwards and wasn't enough: [`DESIGN.md`](DESIGN.md), section 4. Idle runs in later windows were faster, around 0.92 s, so the idle figure varies; the windows with traffic missed 1 s both times.")
    w(f"- **Writes:** commit p95 {p95:.3f} ms (limit {limit:.3f}), on schedule: {ok_word(d)}.")
    per = lambda x: writer_cpu(x) / x["events"]["sent"] * 1e6
    w(f"- **The index's cost:** {d['postgres']['size_after']['pickup_index'] / 1e6:.2f} MB, built in {d['pickup_index']['create_s']:.1f} s; {wal(d):.0f} B of WAL per trip end against {wal(i):.0f} with the dispatcher index alone, so no visible extra. "
      f"The writers used {per(d):.1f} µs of CPU per event against {per(i):.1f}; option 4, which has the same indexes as option 3, used {per(copies['view']):.1f}, so the difference is within what two windows differ by.")
    w("- **So, by the rule set beforehand:** the dispatcher index and the view, refreshed every 4 minutes, and the pickup index stays because it makes the refresh cheaper. ADR-001 was then accepted with a refresh every 2 minutes ([`DESIGN.md`](DESIGN.md), section 3).")
    w()
    keep, read_v, read_p = st.median(cpu(runs["refresh with"])), mid(cv["q2 on the copy"]), mid(cp["copy_cpu"]["q2 on the copy"])
    export = mid(cp["copy_cpu"]["export of one minute"])
    extra_v = max(0.0, per(d) - per(i)) * cp["events"]["sent"] / 1e6
    extra_p = max(0.0, per(cp) - per(i)) * cp["events"]["sent"] / 1e6
    base_v, base_p = 2.5 * keep + 20 * read_v, 10 * export + 20 * read_p
    w("### What this changes in section 5")
    w()
    w(f"With the pickup index and a refresh every 4 minutes, the view's bill for 10 minutes is about **{base_v:.0f} CPU-seconds**, or {base_v + extra_v:.0f} if the writers' difference above is charged to the index. The Parquet copy's was {base_p:.0f}, or {base_p + extra_p:.0f} with its own index. "
      "**The two overlap, so at this pace the copy no longer clearly saves CPU for Q2.** Its advantage in section 5 is against a view that reads the full history every minute. Calculated from idle runs.")
    w()
    w(f"- **At 2 dashboard reads a minute, the two cost the same with a refresh about every {keep / (export + 2 * (read_p - read_v)):.1f} minutes.** Refreshed more often than that, the copy is cheaper; less often, the view. Neither index is charged here.")
    w("- **The refresh should no longer grow with history,** because it reads only the pages of the last 30 days. That follows from the pages read; it was not measured at other history lengths.")
    w("- **The chosen design's own windows** are in [`DESIGN.md`](DESIGN.md).")
    w()


def ok_word(d):
    return "yes" if report.verdict(d) == "yes" else "**no**"


def writer_cpu(d):
    a, b = d["watch"]["marks"][0], d["watch"]["marks"][-1]
    return sum(b["procs"][x][1] - a["procs"][x][1] for x in b["procs"] if b["procs"][x][0] == "writer" and x in a["procs"]) / 1e9 / (b["t"] - a["t"]) * d["wall_s"]


def main():
    run, copies, pickup = sys.argv[1:4]
    root = pathlib.Path(sys.argv[4] if len(sys.argv) > 4 else "runs")
    dest = pathlib.Path(sys.argv[5] if len(sys.argv) > 5 else "reports/OPTIONS.md")
    w, table = report.w, report.table
    base = load(pathlib.Path("runs") / BASE)
    ds = {k: load(root / run / k) for k, _ in OPTIONS}
    extra = load(root / run / "index-ff47")
    side = {"growth": json.loads((root / copies / "refresh-growth.json").read_text()), "slow": json.loads((root / copies / "slow-commit.json").read_text())}
    ds |= {k: load(root / copies / k) for k, _ in COPIES}
    two = load(root / pickup / "explore")
    names = dict(OPTIONS + COPIES)
    c = lambda d, q: d["timing"]["in_window"]["commit_ms"][q]
    sent = lambda d: c(d, "n") / d["events"]["scheduled"]
    wal = lambda d: d["postgres"]["statements"]["update"]["wal_bytes"] / d["postgres"]["statements"]["update"]["calls"]
    hot = lambda d: 100 * d["postgres"]["table"]["n_tup_hot_upd"] / d["postgres"]["table"]["n_tup_upd"]
    limit = 2 * c(base, "p95")

    def cores(d):
        a, b = d["watch"]["marks"][0], d["watch"]["marks"][-1]
        return (b["postgres_cpu"]["usage_usec"] - a["postgres_cpu"]["usage_usec"]) / 1e6 / (b["t"] - a["t"])

    def flush(d):
        a, b = d["watch"]["marks"][0]["disk"], d["watch"]["marks"][-1]["disk"]
        return (b["flush_ms"] - a["flush_ms"]) / (b["flushes"] - a["flushes"])

    w("# OPTIONS: the price of each change (brief 02)")
    w()
    w(f"Generated by `make options-report` (`measure/options_report.py`) from `runs/{run}/` (options 1 to 3), `runs/{copies}/` (4 and 5) and `runs/{pickup}/` (section 6). **One session: every number is one run.** "
      f"`RATE` 2000, fillfactor 100, 10 minutes, 4 writers. The baseline is the window without readers (`runs/{BASE}/`), in brackets. "
      "Readers in every option: Q1 every 5 s, Q2 every 30 s, Q3 every 5 min, each on its own schedule.")
    w()
    w("## 1. Targets")
    w()
    w(f"Writes: the replay stays on schedule (finished within {report.MAX_FINISH_LATE_S} s, median lag of the last minute at most {report.MAX_LAST_MINUTE_LAG_MS} ms), and p95 commit is at most twice its no-reader value: "
      f"2 × {c(base, 'p95'):.3f} = **{limit:.3f} ms**. Answers: p95 with 100 runs or more, otherwise the median. Staleness: the worst in the window.")
    w()
    ok = lambda good: "met" if good else "**missed**"
    rows = []
    for k, d in ds.items():
        r = [names[k], f"{c(d, 'p95'):.3f} ms, {ok(c(d, 'p95') <= limit)}", ok(report.verdict(d) == "yes")]
        for q in ("q1", "q2", "q3"):
            what, ms = answer(d["paced"]["runs"][q])
            worst = max(x["stale_s"] for x in d["paced"]["runs"][q])
            r.append(f"{ms:,.0f} ms ({what} of {len(d['paced']['runs'][q])}), {ok(ms <= ANSWER_MS[q])}; stale {worst:.1f} s, {ok(worst <= STALE_S[q])}")
        rows.append(r)
    table(["Option", "Commit p95", "On schedule", "Q1: 100 ms, 5 s", "Q2: 1 s, 5 min", "Q3: 5 s, 1 h"], rows)
    q1 = ds["index"]["paced"]["runs"]["q1"]
    old = max(q1, key=lambda r: r["stale_s"])
    lag = max(b["lag_max"] for b in ds["index"]["timing"]["per_10s"] if b["t"] <= old["at"] < b["t"] + 10) / 1000
    typical = st.median(r["stale_s"] for r in q1)
    w(f"**Q1's staleness: what the {old['stale_s']:.1f} s in option 3 are.** An answer's age when it arrives: the query's time plus how late the replay was. It is the worst of {len(q1)} reads; the median is {typical:.2f} s, and {sum(r['stale_s'] > 1 for r in q1)} read passed 1 s.")
    w()
    w(f"- **It includes the replay running late.** That read took {old['ms']:.0f} ms, while events were being sent up to {lag:.1f} s after their time. The table lacked trips that had happened but were not yet written; no index changes that.")
    w(f"- **It doesn't include the 5 seconds between two questions.** A screen that asks every 5 s shows an answer until the next one, so what the dispatcher sees gets {5 + typical:.2f} s old in the typical case and {5 + old['stale_s']:.1f} s in the worst. **Counted on the screen, the 5-second target is missed at this pace.** Asking every 2 s would bring that to {2 + typical:.1f} s and {2 + old['stale_s']:.1f} s; the query uses {ds['index']['cpu']['q1']['cpu_s']:.3f} CPU-seconds. Calculated, not measured.")
    w()
    w("**If Q2's target were 5 seconds, the dispatcher index alone would meet every target** (option 3), and no copy would be needed. What the copies buy the dashboard is the step from 2.4 s to under 1 s. The Parquet copy was also built for learning, not only because a target asked for it.")
    w()

    w("## 2. The price of each option")
    w()
    rows = []
    for k, d in ds.items():
        stale = [f"{q.upper()} {st.median(x['stale_s'] for x in rs):.2f} / {max(x['stale_s'] for x in rs):.2f}" for q, rs in d["paced"]["runs"].items()]
        size, cost = d["postgres"]["size_after"], d["copy_cpu"]
        held, rebuild = size["dispatcher_index"] or 0, []
        if d["cpu"] and d["cpu"].get("index"):
            rebuild.append(f"index {d['cpu']['index']['rebuild_s']:.1f} s")
        if k in ("view", "parquet"):
            held += size["q2_view"] or 0
            held += (size["written_at_index"] or 0) + (d["copy"]["files"]["bytes"] if k == "parquet" else 0)
            rebuild = ["index as in 3", f"view {d['copy']['built']['rebuild_s']:.1f} s" if k == "view" else f"files {d['copy']['built']['rebuild_s']:.1f} s, BRIN {d['copy']['built']['index_s']:.1f} s"]
        if cost:
            on = lambda q: f"{q} on the copy" if f"{q} on the copy" in cost else f"{q} on the table"
            cpus = ["Q1 as in 3", *(f"{q.upper()} {lo:.2f} to {hi:.2f}" for q in ("q2", "q3") for lo, hi in [ends(cost[on(q)])])]
            what = "refresh concurrently" if k == "view" else "export of one minute"
            cpus.append(f"each {what.split()[0]} {ends(cost[what])[0]:.2f} to {ends(cost[what])[1]:.2f}")
        else:
            cpus = [f"{q.upper()} {d['cpu'][q]['cpu_s']:.3f}" for q in ("q1", "q2", "q3")]
        rows.append([names[k], SYNC[k], f"{c(d, 'p50'):.3f} / {c(d, 'p95'):.3f} ({c(base, 'p50'):.3f} / {c(base, 'p95'):.3f})", f"{100 * sent(d):.2f}% ({100 * sent(base):.2f}%)",
                     f"{wal(d):.0f} ({wal(base):.0f})", "; ".join(cpus), "; ".join(stale),
                     f"{held / 1e6:,.1f} MB (0)" if held else "0 (0)", ", ".join(rebuild) or "–", LOST[k]])
    table(["Option", "Kept in sync", "Commit median / p95, ms", "Events sent in the window", "WAL B per trip end", "CPU-s per query, refresh or export", "Staleness s, median / worst", "Bytes held", "Rebuild", "A lost update"], rows)
    w("CPU-seconds per query are Postgres's whole container, on the idle table the window left: parallel workers and I/O workers included. For options 1 to 3 they are medians of the server alone (`measure/query_cpu.py`); for 4 and 5, ranges of server and client together (`measure/copy_cpu.py`). "
      "The full scans run at two speeds that this lab hasn't explained, so their CPU varies up to twofold between windows with the same plan: Q2 and Q3 don't use the dispatcher index, and their differences between options 1 and 3 are not its effect. "
      "Staleness is the age of the first event an answer may lack: the query's own time plus how late the replay was. The baseline has no readers, so it has no staleness and no query cost.")
    w()

    w("## 3. The update path")
    w()
    f = lambda d: d["postgres"]["table"]
    table(["Window", "Fillfactor, live trips", "Minutes", "n_tup_upd", "n_tup_hot_upd", "HOT share", "n_tup_newpage_upd", "WAL B per trip end"],
          [[n, int(d["live_fillfactor"]), f"{d['minutes']:g}", f(d)["n_tup_upd"], f(d)["n_tup_hot_upd"], f"{hot(d):.2f}%", f(d)["n_tup_newpage_upd"], wal(d)]
           for n, d in [("Baseline, no reader", base), *((names[k], d) for k, d in ds.items()), ("3b. Dispatcher index, fillfactor 47", extra)]])

    w("`n_tup_newpage_upd` counts the updates that moved to another page. With the index at fillfactor 47 almost none did, and still none was HOT: the index's condition is what prevents it, not the space on the page.")
    w()
    w("## 4. Commits by what the readers were doing")
    w()
    rows = []
    for k, d in ds.items():
        n = sum(v["n"] for v in d["timing"]["by_query"].values())
        rows += [[names[k], q, f"{100 * v['n'] / n:.1f}%", f"{v['p50']:.3f}", f"{v['p95']:.3f}" if "p95" in v else None] for q, v in d["timing"]["by_query"].items()]
    table(["Option", "Running when the event was sent", "Share of events", "Commit median ms", "p95 ms"], rows)
    table(["Window", "Postgres cores", "Mean flush ms", "Largest lag s", "Finished late s", "Q1 idle after it, ms", "Q2", "Q3"],
          [[n, round(cores(d), 2), f"{flush(d):.3f}", round(d["timing"]["lag_ms"]["max"] / 1000, 2), float(d["timing"]["finished_after_schedule_s"]), *([d["cpu"][q]["ms"] for q in ("q1", "q2", "q3")] if d["cpu"] else [None] * 3)]
           for n, d in [("Baseline, no reader", base), *((names[k], d) for k, d in ds.items())]])

    copies_section(w, table, ds | side)
    pickup_section(w, table, two, ds["index"], ds, limit)
    w("## 7. Limits")
    w()
    w("- **Both copies share the laptop with the writers, so this compares work done, not isolation.** The likely cause of the slowdown is CPU and memory traffic, so moving a reader to another container would not isolate the writers. CPU-seconds per query show how much work an option removes. The benefit of separate hardware is not measured.")
    w("- **A flush here does not reach stable storage, so the slowdown ratios are specific to this machine.** The VM's disk takes 0.043 ms per flush. On the same Mac, outside Docker, 8 kB written and forced to the drive (`F_FULLFSYNC`) takes 4.1 ms at the median (300 runs), and a plain `fsync` 0.015 ms (2,000 runs). "
      "macOS's `fsync(2)` manual says the drive may keep that data in its cache \"for quite some time\"; `F_FULLFSYNC` asks it to write the data out. How Docker Desktop passes a flush on is not documented where I looked, so this rests on the times. "
      "On storage where a flush takes milliseconds, the reader's effect on it would be a smaller share of each commit.")
    w()
    w("## 8. The machine")
    w()
    table(["Window", "VM load start", "end", "Host load start", "end", "Cores used by others", "Valid"],
          [[n, d["machine"]["vm_load_start"][0], d["machine"]["vm_load_end"][0], d["host"]["host_load_start"], d["host"]["host_load_end"], d["machine"]["cores_others"], "; ".join(report.problems(d, d["host"])) or "yes"]
           for n, d in [*ds.items(), ("index-ff47", extra), ("pickup, explore", two)]])
    dest.write_text("\n".join(report.out).rstrip() + "\n")
    print(f"wrote {dest}")


if __name__ == "__main__":
    main()
