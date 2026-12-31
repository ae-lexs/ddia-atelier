"""The one local command for a schema change: `make check-schema`. Needs no database and no download.

A release moves the readers or the writers from one version to the next. For each release:

1. schema: `buf breaking` against the last released schema, category FILE.
2. golden: the new reader on the golden records of every writer released so far, and the
   last released reader on the same records from the new writer.
3. both forms: where a record carries the old and the new money, the amounts are equal in cents.

    python -m service.check_schema [NAME]     one candidate, "steps" by default; fails on any problem
    python -m service.check_schema prove      every candidate; fails unless each does what it should
"""

import json
import os
import pathlib
import subprocess
import sys

from service import golden, versions

# FILE flags everything the lab saw go wrong in a schema: a changed type (A) and a removed field (C).
# WIRE and WIRE_JSON let C through, because its old numbers are reserved.
CATEGORY = "FILE"
PARTS = ["schema", "golden, new reader on old records", "golden, old reader on new records", "both forms agree"]


class WrongInNew(versions.Both):
    """A mistake: whole dollars in the new field, which holds cents."""
    def money(self, *dollars):
        return super().money(*dollars) | {f: None if d is None else round(d) for f, d in zip(self.new, dollars)}


class WrongInOld(versions.Both):
    """A mistake: cents in the old field, which holds dollars."""
    def money(self, *dollars):
        return super().money(*dollars) | dict(zip(self.old, map(versions.cents, dollars)))


class WrongAfter(versions.New):
    """The same mistake once the old field is gone: whole dollars in the new field, and nothing beside it."""
    def money(self, *dollars):
        return dict(zip(self.new, (None if d is None else round(d) for d in dollars)))


KNOWN = versions.VERSIONS | {"wrong-unit-new": WrongInNew, "wrong-unit-old": WrongInOld, "wrong-unit-after": WrongAfter}
SCHEMA_OF = {"both": "steps", "new": "steps", "wrong-unit-new": "steps", "wrong-unit-old": "steps", "wrong-unit-after": "steps"}

V1 = ("version 1", "v1", "v1")
TEACH = ("1. teach the readers", "both", "v1")
BOTH = ("2. write both", "both", "both")
NEW = ("3. stop writing the old field", "both", "new")
# candidate -> releases as (name, reader, writer). The first is already released; each later one is checked.
CANDIDATES = {
    "steps": [V1, TEACH, BOTH, NEW],
    "a": [V1, ("A in one jump", "a", "a")],
    "b": [V1, ("B in one jump", "b", "b")],
    "c": [V1, ("C in one jump", "c", "c")],
    "wrong-unit-new": [V1, TEACH, ("2. write both, dollars in the new field", "both", "wrong-unit-new")],
    "wrong-unit-old": [V1, TEACH, ("2. write both, cents in the old field", "both", "wrong-unit-old")],
    "wrong-unit-after": [V1, TEACH, BOTH, ("3. stop writing the old field, dollars in the new one", "both", "wrong-unit-after")],
    # schema c is the final schema with the old numbers and names reserved, so its reader can't read the old field
    "reserve-old": [V1, TEACH, BOTH, ("3. stop writing the old field, and reserve it", "c", "new")],
}


def breaking(new, old, category):
    """What `buf breaking` reports for one schema folder against another."""
    for v in {new, old}:
        subprocess.run(["buf", "build", f"schema/{v}", "-o", f"/tmp/{v}.binpb"], check=True)
    config = json.dumps({"version": "v2", "breaking": {"use": [category]}})
    p = subprocess.run(["buf", "breaking", f"/tmp/{new}.binpb", "--against", f"/tmp/{old}.binpb", "--config", config],
                       capture_output=True, text=True)
    if p.returncode not in (0, 100):        # 100: breaking changes were found
        sys.exit(f"buf breaking {new} against {old}, {category}: {p.stderr}")
    return p.stdout.strip().splitlines()


def disagreements(code, payloads):
    """(records that carry both forms, [the ones whose amounts differ])."""
    carry, differ = 0, []
    for rid, payload in payloads.items():
        old, new = code.forms(payload)
        if any(x is not None for x in old) and any(x is not None for x in new):
            carry += 1
            if old != new:
                differ.append(f"{rid}: old {old}, new {new}, in cents")
    return carry, differ


def check(candidate):
    """[(release, {part: [problems]}, records that carried both forms)]"""
    code = {n: KNOWN[n]() for r in CANDIDATES[candidate] for n in r[1:]}
    both = versions.Both()
    released, out, writers = CANDIDATES[candidate][0], [], [CANDIDATES[candidate][0][2]]
    schema = "v1"
    say = lambda r, w, wrong: [f"{r} reads {w}'s {rid} ({why}): {f} is {got}, not {want}" for rid, why, f, want, got in wrong]
    for name, reader, writer in CANDIDATES[candidate][1:]:
        new_schema = SCHEMA_OF.get(reader, reader)
        found = dict.fromkeys(PARTS, None)
        found[PARTS[0]] = breaking(new_schema, schema, CATEGORY)
        found[PARTS[1]] = [p for w in writers for p in
                           say(reader, w, golden.check(code[reader], None if w == "v1" else golden.encoded_by(code[w])))]
        payloads = golden.encoded_by(code[writer])
        found[PARTS[2]] = say(released[1], writer, golden.check(code[released[1]], payloads))
        carry, found[PARTS[3]] = disagreements(both, payloads)
        out.append((name, found, carry))
        released, schema = (name, reader, writer), new_schema
        if writer not in writers:
            writers.append(writer)
    return out


def show(result):
    """Print one candidate's result; True if every part passed."""
    ok = True
    for name, found, carry in result:
        print(name)
        for part, problems in found.items():
            nothing = part == PARTS[3] and not carry
            print(f"  {'FAIL' if problems else 'none' if nothing else 'pass'}  {part}{': no record carries both' if nothing else ''}")
            for p in problems[:3]:
                print(f"          {p}")
            if len(problems) > 3:
                print(f"          and {len(problems) - 3} more")
            ok &= not problems
    return ok


def prove():
    out, bad = {}, []
    for c in CANDIDATES:
        print(f"== {c}")
        result = check(c)
        if show(result) != (c == "steps"):
            bad.append(c)
        out[c] = [{"release": name, "carry both forms": carry, "problems": found} for name, found, carry in result]
    run = pathlib.Path("runs") / os.environ["RUN"]
    run.mkdir(parents=True, exist_ok=True)
    (run / "check-schema.json").write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    print(f"\nNOT AS EXPECTED: {', '.join(bad)}" if bad else "\nas expected: the steps pass, and every other candidate fails")
    sys.exit(bool(bad))


def main():
    name = sys.argv[1] if sys.argv[1:] else "steps"
    if name == "prove":
        return prove()
    if name not in CANDIDATES:
        sys.exit(f"CANDIDATE must be one of {', '.join(CANDIDATES)}, not '{name}'")
    ok = show(check(name))
    print("check-schema: pass" if ok else "check-schema: FAIL")
    sys.exit(not ok)


if __name__ == "__main__":
    main()
