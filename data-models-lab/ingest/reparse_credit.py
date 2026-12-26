"""Reparse stored credit lines with the current parser (brief 05b, D3), in place.

The reader-side rule changed, so the stored rows follow it, in one transaction:
  1. replace every artwork_acquisition row of the sources given, parsed from
     core.artwork.credit_line by credit_line.parse (credit_line.VERSION);
  2. add the new parties; clear provenance owners; drop the parties nothing cites;
  3. re-resolve provenance owners against the new party set (provenance.resolver).
The result equals a fresh ingest with the same parser. Writes reports/REPARSE-credit.md
and every Met artwork whose parties changed, reports/REPARSE-credit-met-changes.csv.

    python -I ingest/reparse_credit.py met aic
"""

import collections
import csv
import pathlib
import sys
import time

import psycopg

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import credit_line  # noqa: E402
import provenance  # noqa: E402
import scoped  # noqa: E402
from met_to_core import uid  # noqa: E402

OUT = pathlib.Path("reports/REPARSE-credit.md")
CHANGES = pathlib.Path("reports/REPARSE-credit-met-changes.csv")
SHOW = lambda ps: "; ".join(f"{m} ({k}): {nm}" for _, m, k, nm in ps)  # noqa: E731


def reparse(cur, src, parties, changed):
    """Replace src's acquisitions; return its counts."""
    old = collections.defaultdict(list)
    for aid, seq, mode, kind, name in cur.execute(
            "SELECT x.artwork_id, x.seq, x.mode, p.party_kind, p.name FROM core.artwork_acquisition x "
            "JOIN core.artwork a USING (artwork_id) JOIN core.party p USING (party_id) WHERE a.source_id = %s ORDER BY 1, 2", [src]):
        old[aid].append((seq, mode, kind, name))
    versions = sorted(v for (v,) in cur.execute("SELECT DISTINCT x.parser_version FROM core.artwork_acquisition x "
                                                "JOIN core.artwork a USING (artwork_id) WHERE a.source_id = %s", [src]))
    lines = cur.execute("SELECT artwork_id, source_object_id, credit_line FROM core.artwork "
                        "WHERE source_id = %s AND credit_line IS NOT NULL ORDER BY source_object_id", [src]).fetchall()
    acq, n = [], collections.Counter()
    for aid, oid, line in lines:
        found, _, _, year = credit_line.parse(line)
        n["v0"] += bool(credit_line.parse_v0(line)[0])
        n["v1"] += bool(found)
        new = [(seq, mode, kind, name) for seq, (mode, kind, name) in enumerate(found, 1)]
        if old.get(aid, []) != new:
            n["changed"] += 1
            if src == "met":
                changed.append((oid, line, SHOW(old.get(aid, [])), SHOW(new)))
        for seq, mode, kind, name in new:
            pid = uid("party", kind, name)
            parties.setdefault(pid, (name, kind))
            acq.append((aid, seq, pid, mode, year, credit_line.VERSION))
    cur.execute("DELETE FROM core.artwork_acquisition x USING core.artwork a "
                "WHERE a.artwork_id = x.artwork_id AND a.source_id = %s", [src])
    return {"lines": len(lines), "v0": n["v0"], "v1": n["v1"], "changed": n["changed"], "versions": versions,
            "rows_before": sum(map(len, old.values())), "rows_after": len(acq)}, acq


def main(sources):
    t0 = time.monotonic()
    stats, changed, parties, acqs = {}, [], {}, []
    with psycopg.connect() as conn, conn.cursor() as cur:
        one = lambda sql: cur.execute(sql).fetchone()[0]  # noqa: E731
        before = {"parties": one("SELECT count(*) FROM core.party"),
                  "provenance owners resolved": one("SELECT count(party_id) FROM core.provenance_event")}
        for src in sources:
            stats[src], acq = reparse(cur, src, parties, changed)
            acqs += acq
        scoped.copy_shared(cur, "party", ["party_id", "name", "party_kind"], ((k, *v) for k, v in parties.items()))
        scoped.copy(cur, "artwork_acquisition", ["artwork_id", "seq", "party_id", "mode", "year", "parser_version"], acqs)
        cur.execute("UPDATE core.provenance_event SET party_id = NULL WHERE party_id IS NOT NULL")
        cur.execute("DELETE FROM core.party p WHERE NOT EXISTS (SELECT 1 FROM core.artwork_acquisition x WHERE x.party_id = p.party_id)")
        dropped = cur.rowcount
        resolve = provenance.resolver(conn)
        owners = [(resolve(provenance.events(t)[0][4] or ""), aid, seq)
                  for aid, seq, t in cur.execute("SELECT artwork_id, seq, owner_text FROM core.provenance_event").fetchall()]
        cur.executemany("UPDATE core.provenance_event SET party_id = %s WHERE artwork_id = %s AND seq = %s",
                        [o for o in owners if o[0]])
        after = {"parties": one("SELECT count(*) FROM core.party"),
                 "provenance owners resolved": one("SELECT count(party_id) FROM core.provenance_event")}
    t_tx = time.monotonic()
    scoped.vacuum()
    times = {"transaction_s": t_tx - t0, "vacuum_s": time.monotonic() - t_tx}
    write(stats, before, after, dropped, changed, times)
    print(f"reparsed {', '.join(sources)} with {credit_line.VERSION} in {times['transaction_s']:.1f} s "
          f"(+ VACUUM {times['vacuum_s']:.1f} s); wrote {OUT}")


def write(stats, before, after, dropped, changed, times):
    pct = lambda a, b: f"{100 * a / b:.2f}%" if b else "n/a"  # noqa: E731
    w = []
    w += ["# REPARSE: credit lines under parser v1", "",
          f"Generated by `make reparse-credit` (`ingest/reparse_credit.py`): brief 05b, D3. The stored acquisitions were "
          f"replaced in place with `{credit_line.VERSION}` ([`ingest/credit_line.py`](../ingest/credit_line.py)), and the "
          "provenance owners were re-resolved against the new party set. \"Parsed\" means at least one party found.", "",
          "## 1. Parse rate, v0 and v1", "",
          "| Source | Credit lines | Parsed, v0 | Parsed, v1 | Artworks whose parties changed | Acquisition rows before → after | Parser before |",
          "|---|---|---|---|---|---|---|"]
    for src, s in stats.items():
        w.append(f"| `{src}` | {s['lines']:,} | {s['v0']:,} ({pct(s['v0'], s['lines'])}) | {s['v1']:,} ({pct(s['v1'], s['lines'])}) | "
                 f"{s['changed']:,} | {s['rows_before']:,} → {s['rows_after']:,} | {', '.join(f'`{v}`' for v in s['versions'])} |")
    w += ["", "## 2. Shared entities", "",
          "| | Before | After |", "|---|---|---|"]
    w += [f"| {k} | {before[k]:,} | {after[k]:,} |" for k in before]
    w += ["", f"Parties no longer cited by any acquisition, dropped: {dropped:,}.", "",
          "## 3. Met artworks whose parties changed", "",
          f"All {len(changed):,} are in [`{CHANGES.name}`]({CHANGES.name}) (object id, credit line, parties under v0, under v1). "
          "The first 25 by object id:", "",
          "| Object | Credit line | v0 | v1 |", "|---|---|---|---|"]
    esc = lambda v: v.replace("|", "\\|")  # noqa: E731
    w += [f"| {o} | {esc(line)} | {esc(a)} | {esc(b)} |" for o, line, a, b in sorted(changed, key=lambda r: int(r[0]))[:25]]
    w += ["", "## 4. Timing", "", "| Phase | Seconds |", "|---|---|",
          f"| Reparse, replace, re-resolve (one transaction) | {times['transaction_s']:.1f} |",
          f"| VACUUM ANALYZE | {times['vacuum_s']:.1f} |", ""]
    OUT.write_text("\n".join(w))
    with CHANGES.open("w", newline="") as f:
        out = csv.writer(f)
        out.writerow(["object_id", "credit_line", "parties_v0", "parties_v1"])
        out.writerows(sorted(changed, key=lambda r: int(r[0])))


if __name__ == "__main__":
    main(sys.argv[1:] or ["met", "aic"])
