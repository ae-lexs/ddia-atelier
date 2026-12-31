"""Check a credit-line parser version before it is applied (ADR-002, decision 4). Read-only.

  golden        real credit lines with the right parties written by hand, not by a parser.
  every record  every stored credit line, parsed by the candidate and by each earlier version.
                A party is LOST if its old name isn't part of any new name, and no new
                name is part of it. A party is GAINED by the same rule, the other way round;
                gains are printed and never fail the check. The losses in ACCEPTED are printed with their cause and
                pass, against v0 only. One that no longer happens is a FAIL, so the list
                can't go stale.

`make reparse-credit` runs this first and refuses to apply on a FAIL. Exits 1 on any FAIL. The full list of losses goes to logs/check-credit-<candidate>-losses.csv.

    python -I ingest/check_credit.py v2
"""

import collections
import csv
import pathlib
import sys

import psycopg

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from credit_line import VERSIONS  # noqa: E402

SHOW_LOSSES, SHOW_EXAMPLES = 25, 3

# (source, object id, credit line, parties, known gaps). Written by hand from the line.
# `parties` must match exactly. `known gaps` are parties a reader sees in the line that no
# version has ever extracted (names inside "... Gifts" and "... Funds" lists). They are
# printed, not failed, so a pass doesn't read as "this line is fully parsed".
GOLDEN = [
    ("met", "11969", "Purchase, Rogers Fund, The J. M. Kaplan Fund, Inc. and Mrs. Frederick A. Stoughton Gifts, "
     "Harris Brisbane Dick and Louis V. Bell Funds, 1978",
     [("fund", "fund", "Rogers Fund"), ("fund", "fund", "The J. M. Kaplan Fund, Inc.")],
     ["Mrs. Frederick A. Stoughton", "Harris Brisbane Dick Fund", "Louis V. Bell Fund"]),
    ("met", "482551", "The Merrill G. and Emita E. Hastings Foundation, Samuel I. Newhouse Foundation Inc., "
     "Mrs. William P. Schweitzer, Mr. and Mrs. Milton Petrie, Edward and Lydie Shufro, Charles Z. Offin Art Fund, Inc., "
     "Jo Anne and Norman M. Schneider and Mrs. Muriel Palitz Gifts, 1982",
     [("fund", "fund", "Charles Z. Offin Art Fund, Inc.")],
     ["The Merrill G. and Emita E. Hastings Foundation", "Samuel I. Newhouse Foundation Inc.", "Mrs. William P. Schweitzer",
      "Mr. and Mrs. Milton Petrie", "Edward and Lydie Shufro", "Jo Anne and Norman M. Schneider", "Mrs. Muriel Palitz"]),
    ("met", "489009", "Purchase, The Aaron E. Norman Fund, Inc. Gift, 1958",
     [("fund", "fund", "The Aaron E. Norman Fund, Inc.")], []),
    ("met", "262759", "Warner Communications, Inc. Purchase Fund, 1980",
     [("fund", "fund", "Warner Communications, Inc. Purchase Fund")], []),
    ("met", "196164", "Purchase, Edward C. Moore, Jr. Gift Fund, 1927",
     [("fund", "fund", "Edward C. Moore, Jr. Gift Fund")], []),
    ("met", "51873", "Bequest of John M. Crawford, Jr., 1988",
     [("bequest", "person", "John M. Crawford, Jr.")], []),
    ("aic", "102591", "Harold Stuart Endowment; purchased with funds provided by Mrs. Harold T. Martin",
     [("fund", "fund", "Harold Stuart Endowment"), ("purchase", "person", "Mrs. Harold T. Martin")], []),
    ("aic", "122268", "Gift of Mr. and Mrs. Potter Palmer, Jr.",
     [("gift", "person", "Mr. and Mrs. Potter Palmer, Jr.")], []),
]


BASELINE = "v0-regex"  # the only version ACCEPTED applies against
LINE_BREAK = "a line break before the year: `.` stops there, so no rule matches the segment"
COLLECTION_INC = "`Collection, Inc.` is one segment since v1, and no rule matches it"
ACCEPTED = {  # (source, object id, lost name): cause. Accepted by Alexis, 2026-12-31; open in docs/backlog.md.
    ("aic", "90730", "Walter A. Netsch"): LINE_BREAK,
    ("aic", "90731", "Walter A. Netsch"): LINE_BREAK,
    ("aic", "90732", "Walter A. Netsch"): LINE_BREAK,
    ("aic", "120173", "Historical Design Collection"): COLLECTION_INC,
}


def names(parties):
    return "; ".join(p[2] for p in parties) or "(none)"


def compare(old, new):
    """Old and new parties of one line -> (lost names, shortened (old, new) names)."""
    new_names = [p[2] for p in new]
    lost, shorter = [], []
    for _, _, name in old:
        if any(name in n for n in new_names):
            continue
        inside = [n for n in new_names if n in name]
        if inside:
            shorter.append((name, max(inside, key=len)))
        else:
            lost.append(name)
    return lost, shorter


def golden(parse, stored):
    fails = 0
    print(f"## Golden: {len(GOLDEN)} credit lines, parties written by hand\n")
    for src, oid, line, want, gaps in GOLDEN:
        got = parse(line)[0]
        same_line = stored.get((src, oid)) == line
        ok = got == want and same_line
        fails += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {src} {oid}")
        if got != want:
            print(f"        want: {names(want)}\n        got:  {names(got)}")
            if names(got) == names(want):
                print(f"        same names, different mode or kind: want {want}, got {got}")
        if not same_line:
            print("        the stored credit line isn't the golden one")
        if gaps:
            print(f"        known gap, in no version: {'; '.join(gaps)}")
    return fails


def every_record(candidate, rows, out, leaving=None):
    """Print the comparison with each earlier version -> (failed checks, names shorter than in v0)."""
    order = list(VERSIONS)
    against = order[:order.index(candidate)] + ([leaving] if leaving else [])
    parsed = {v: {} for v in [*against, candidate]}  # one parse per distinct line
    for line in {r[2] for r in rows}:
        for v in parsed:
            parsed[v][line] = VERSIONS[v](line)[0]
    total = collections.Counter(r[0] for r in rows)
    fails, shorter_than_v0 = 0, []
    for v in against:
        accepted = ACCEPTED if v == BASELINE else {}
        print(f"\n## Every record: {v} -> {candidate}")
        for src in sorted(total, reverse=True):
            changed, lost, shorter, gained = [], [], [], []
            for s, oid, line in rows:
                old, new = parsed[v][line], parsed[candidate][line]
                if s != src or old == new:
                    continue
                changed.append((oid, line, old, new))
                gone, short = compare(old, new)
                lost += [(oid, line, name, new) for name in gone]
                shorter += [(oid, a, b) for a, b in short]
                gained += [(oid, name) for name in compare(new, old)[0]]
            if v == BASELINE:
                shorter_than_v0 += [(src, *s) for s in shorter]
            for oid, line, name, new in lost:
                out.writerow([v, candidate, src, oid, line, name, names(new), accepted.get((src, oid, name), "")])
            happened = {(src, r[0], r[2]) for r in lost}
            stale = [k for k in accepted if k[0] == src and k not in happened]
            all_lost, lost = lost, [r for r in lost if (src, r[0], r[2]) not in accepted]
            fails += bool(lost or stale)
            print(f"\n{'FAIL' if lost or stale else 'PASS'}  {src}: {total[src]:,} credit lines")
            print(f"        artworks changed: {len(changed):,}")
            print(f"        parties lost:     {len(all_lost):,}, in {len({r[0] for r in all_lost}):,} artworks"
                  + (f" ({len(all_lost) - len(lost)} accepted, {len(lost)} not)" if accepted and all_lost else ""))
            print(f"        parties gained:   {len(gained):,}, in {len({r[0] for r in gained}):,} artworks")
            print(f"        names shorter:    {len(shorter):,}, in {len({r[0] for r in shorter}):,} artworks")
            for oid, _, old, new in changed[:SHOW_EXAMPLES]:
                print(f"        changed  {oid}: {names(old)}  ->  {names(new)}")
            for name, n in collections.Counter(name for _, name in gained).most_common(SHOW_EXAMPLES):
                print(f"        gained   x{n}: {name} ({next(o for o, g in gained if g == name)})")
            for (a, b), n in collections.Counter((a, b) for _, a, b in shorter).most_common(SHOW_EXAMPLES):
                print(f"        shorter  x{n}: {a}  ->  {b}")
            groups = collections.defaultdict(list)
            for oid, line, name, new in lost:
                groups[line, name, names(new)].append(oid)
            for oid, line, name, new in all_lost:
                if (src, oid, name) in accepted:
                    print(f"        accepted {oid}: {name}\n                   cause: {accepted[src, oid, name]}")
            for _, oid, name in stale:
                print(f"        STALE    {oid}: {name} is accepted as lost, but isn't lost any more: take it out of ACCEPTED")
            top = sorted(groups.items(), key=lambda g: -len(g[1]))
            for (line, name, new), oids in top[:SHOW_LOSSES]:
                print(f"        LOST     {', '.join(oids[:3])}{f' (+{len(oids) - 3} more)' if len(oids) > 3 else ''}: {name}\n"
                      f"                   line: {line.replace(chr(10), ' [line break] ')}\n                   now:  {new}")
            if len(top) > SHOW_LOSSES:
                print(f"        ... {len(top) - SHOW_LOSSES:,} more distinct losses in {out_path(candidate)}")
    return fails, shorter_than_v0


def out_path(candidate):
    return pathlib.Path(f"logs/check-credit-{candidate}-losses.csv")


def check(candidate, leaving=None):
    """Run both parts -> (failed checks, names shorter than in v0). `leaving`: on a rollback, the version it leaves."""
    with psycopg.connect() as conn:
        conn.read_only = True
        rows = conn.execute("SELECT source_id, source_object_id, credit_line FROM core.artwork "
                            "WHERE credit_line IS NOT NULL ORDER BY source_id, source_object_id").fetchall()
    print(f"# check-credit: {candidate}\n")
    fails = golden(VERSIONS[candidate], {(s, o): line for s, o, line in rows})
    with out_path(candidate).open("w", newline="") as f:
        out = csv.writer(f)
        out.writerow(["from", "to", "source", "object_id", "credit_line", "lost_party", "parties_now", "accepted_cause"])
        failed, shorter = every_record(candidate, rows, out, leaving)
    fails += failed
    print(f"\n{'FAIL' if fails else 'PASS'}: {candidate}, {fails} failed checks")
    return fails, shorter


if __name__ == "__main__":
    candidate = sys.argv[1] if len(sys.argv) > 1 else ""
    if candidate not in list(VERSIONS)[1:]:
        sys.exit(f"check-credit: CANDIDATE must be one of {', '.join(list(VERSIONS)[1:])}, not '{candidate}'")
    sys.exit(1 if check(candidate)[0] else 0)
