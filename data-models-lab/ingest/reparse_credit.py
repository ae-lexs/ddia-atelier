"""Reparse stored credit lines with the current parser (brief 05b, D3), in place.

First runs check_credit.py on the current version and refuses to apply if it fails (ADR-002,
decision 4). Then the stored rows follow the reader-side rule, in one transaction:
  1. replace every artwork_acquisition row of the sources given, parsed from
     core.artwork.credit_line by that version of the parser;
  2. add the new parties; clear provenance owners; drop the parties nothing cites;
  3. re-resolve provenance owners against the new party set (provenance.resolver).
The result equals a fresh ingest with the same parser. Writes
reports/REPARSE-credit-<version>.md and every artwork whose parties changed,
reports/REPARSE-credit-<version>-changes.csv. A report that exists is never overwritten: a
later run writes to logs/. v1's evidence is REPARSE-credit.md and REPARSE-credit-met-changes.csv.

--to VERSION goes back to an earlier version (ADR-003, decision 5): the check still runs, to
print what that version loses, but doesn't block. It writes to logs/ only.

    python -I ingest/reparse_credit.py              # forward, to credit_line.VERSION
    python -I ingest/reparse_credit.py --to v1      # back
"""

import collections
import csv
import pathlib
import sys
import time

import psycopg

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import check_credit  # noqa: E402
import credit_line  # noqa: E402
import provenance  # noqa: E402
import scoped  # noqa: E402
from met_to_core import uid  # noqa: E402

OUT = pathlib.Path(f"reports/REPARSE-credit-{credit_line.VERSION}.md")
SOURCES = ["met", "aic"]
SHOWN = 25
SHOW = lambda ps: "; ".join(f"{m} ({k}): {nm}" for _, m, k, nm in ps)  # noqa: E731


def reparse(cur, src, version, parties, changed):
    """Replace src's acquisitions with `version`'s; return its counts."""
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
        found, _, _, year = credit_line.VERSIONS[version](line)
        n["parsed"] += bool(found)
        new = [(seq, mode, kind, name) for seq, (mode, kind, name) in enumerate(found, 1)]
        if old.get(aid, []) != new:
            n["changed"] += 1
            changed.append((src, oid, line, SHOW(old.get(aid, [])), SHOW(new)))
        for seq, mode, kind, name in new:
            pid = uid("party", kind, name)
            parties.setdefault(pid, (name, kind))
            acq.append((aid, seq, pid, mode, year, version))
    cur.execute("DELETE FROM core.artwork_acquisition x USING core.artwork a "
                "WHERE a.artwork_id = x.artwork_id AND a.source_id = %s", [src])
    return {"lines": len(lines), "parsed_before": len(old), "parsed_after": n["parsed"], "changed": n["changed"], "versions": versions,
            "rows_before": sum(map(len, old.values())), "rows_after": len(acq)}, acq


def main(to=None):
    current, version = credit_line.VERSION, to or credit_line.VERSION
    fails, shorter = check_credit.check(version, leaving=current if to else None)
    if to:
        print(f"rollback-credit: {version} is applied whatever the check says; what it loses is listed above\n")
    elif fails:
        sys.exit(f"reparse-credit: refused, check-credit failed for {credit_line.VERSION}; nothing was changed")
    t0 = time.monotonic()
    stats, changed, parties, acqs = {}, [], {}, []
    with psycopg.connect() as conn, conn.cursor() as cur:
        one = lambda sql: cur.execute(sql).fetchone()[0]  # noqa: E731
        before = {"parties": one("SELECT count(*) FROM core.party"),
                  "provenance owners resolved": one("SELECT count(party_id) FROM core.provenance_event")}
        for src in SOURCES:
            stats[src], acq = reparse(cur, src, version, parties, changed)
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
    out = OUT
    if to or OUT.exists():
        out = pathlib.Path(f"logs/{'ROLLBACK' if to else 'REPARSE'}-credit-{version}-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}.md")
    write(out, version, bool(to), stats, before, after, dropped, changed, shorter, times)
    print(f"reparsed {', '.join(SOURCES)} with {version} in {times['transaction_s']:.1f} s "
          f"(+ VACUUM {times['vacuum_s']:.1f} s), {len(changed)} artworks changed; wrote {out}")
    print(f"not on {version} yet: the copies (artwork_doc, MongoDB, Neo4j), until make project"
          + (f"\nstill on {current}: new ingests, until VERSION changes in ingest/credit_line.py; make reparse-credit goes forward to it" if to else ""))


def write(path, v, back, stats, before, after, dropped, changed, shorter, times):
    changes = path.with_name(f"{path.stem}-changes.csv")
    pct = lambda a, b: f"{100 * a / b:.2f}%" if b else "n/a"  # noqa: E731
    esc = lambda t: t.replace("|", "\\|").replace("\n", "<br>")  # noqa: E731
    how = f"make rollback-credit TO={v}` (`ingest/reparse_credit.py`), whatever `make check-credit CANDIDATE={v}` says " if back else \
        f"make reparse-credit` (`ingest/reparse_credit.py`), after `make check-credit CANDIDATE={v}` passed "
    w = [f"# {'ROLLBACK' if back else 'REPARSE'}: credit lines under parser {v}", "",
         f"Generated by `{how}"
         f"([ADR-002](../adr/ADR-002-schema-evolution.md), decision 4). The stored acquisitions were replaced in place with "
         f"`{v}` ([`ingest/credit_line.py`](../ingest/credit_line.py)), and the provenance owners were re-resolved against "
         "the new party set. \"Parsed\" means at least one party found.", "",
         "## 1. Before and after", "",
         "| Source | Credit lines | Parser before | Parsed before | Parsed after | Artworks whose parties changed | Acquisition rows before → after |",
         "|---|---|---|---|---|---|---|"]
    for src, s in stats.items():
        w.append(f"| `{src}` | {s['lines']:,} | {', '.join(f'`{x}`' for x in s['versions'])} | {s['parsed_before']:,} ({pct(s['parsed_before'], s['lines'])}) | "
                 f"{s['parsed_after']:,} ({pct(s['parsed_after'], s['lines'])}) | {s['changed']:,} | {s['rows_before']:,} → {s['rows_after']:,} |")
    w += ["", "| | Before | After |", "|---|---|---|"]
    w += [f"| {k} | {before[k]:,} | {after[k]:,} |" for k in before]
    w += ["", f"Parties no longer cited by any acquisition, dropped: {dropped:,}.", "",
          "## 2. Artworks whose parties changed", "",
          f"All {len(changed):,} are in [`{changes.name}`]({changes.name})." + (f" The first {SHOWN}:" if len(changed) > SHOWN else ""), "",
          "| Source | Object | Credit line | Before | After |", "|---|---|---|---|---|"]
    w += [f"| `{s}` | {o} | {esc(line)} | {esc(a) or '(none)'} | {esc(b) or '(none)'} |" for s, o, line, a, b in changed[:SHOWN]]
    w += ["", "## 3. Losses accepted against v0", "",
          "A party is lost if its v0 name isn't part of any new name, and no new name is part of it. These are accepted by name "
          "in [`ingest/check_credit.py`](../ingest/check_credit.py); any other loss stops a reparse, but not a rollback.", "",
          "| Source | Object | Lost party | Cause |", "|---|---|---|---|"]
    w += [f"| `{s}` | {o} | {esc(name)} | {esc(cause)} |" for (s, o, name), cause in check_credit.ACCEPTED.items()]
    groups = collections.defaultdict(lambda: collections.defaultdict(list))
    for src, oid, old, new in shorter:
        head, _, tail = old.partition(new)
        groups[src, head.strip(), tail.strip()][old, new].append(oid)
    w += ["", "## 4. Names shorter than under v0, by what was removed", "",
          f"{len(shorter):,} names, for a person to review: the check doesn't fail on them, because the new name is part of the old one. "
          "Every one is listed.", ""]
    for (src, head, tail), pairs in sorted(groups.items(), key=lambda g: (-sum(map(len, g[1].values())), g[0])):
        removed = " and ".join(f"{side} `{t}`" for side, t in (("before the name:", head), ("after the name:", tail)) if t)
        w += [f"### `{src}`, removed {removed} ({sum(map(len, pairs.values())):,})", "",
              "| Name now | Artworks | Objects |", "|---|---|---|"]
        w += [f"| {esc(new)} | {len(ids)} | {', '.join(ids)} |" for (_, new), ids in sorted(pairs.items(), key=lambda p: (-len(p[1]), p[0]))]
        w.append("")
    w += ["## 5. Timing", "", "| Phase | Seconds |", "|---|---|",
          f"| Reparse, replace, re-resolve (one transaction) | {times['transaction_s']:.1f} |",
          f"| VACUUM ANALYZE | {times['vacuum_s']:.1f} |", ""]
    path.write_text("\n".join(w))
    with changes.open("w", newline="") as f:
        out = csv.writer(f)
        out.writerow(["source", "object_id", "credit_line", "parties_before", "parties_after"])
        out.writerows(changed)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--to"]:
        order = list(credit_line.VERSIONS)
        earlier, to = order[:order.index(credit_line.VERSION)], "".join(sys.argv[2:])
        if to not in earlier:
            sys.exit(f"rollback-credit: TO must be an earlier version than {credit_line.VERSION}: {', '.join(earlier)}, not '{to}'")
        main(to)
    else:
        main()
