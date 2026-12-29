"""Check that every lab follows docs/lab-template.md. Run with `make check-labs`.

The template is the authority: the README sections, their order and which are
required come from its section 2 table, and the "Start here" rows from its table.
Standard library only. Prints every problem and exits 1 if there is one.

It checks structure. It can't tell whether a walkthrough still works or reads well.
"""

import os
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "docs/lab-template.md"
WALK = "docs/WALKTHROUGH.md"
SKIP = {".git", "data", "logs", "results", ".tmp", ".venv", "node_modules"}   # git-ignored folders
STANDARD = ["help", "up", "down", "reset", "ps", "logs", "lock"]
problems = []


def bad(path, text):
    problems.append(f"{path.relative_to(ROOT)}: {text}")


def without_code(t):
    return re.sub(r"^```.*?^```", "", t, flags=re.S | re.M)


def headings(t):
    return re.findall(r"^## (.+)$", without_code(t), re.M)


def section(t, name):
    m = re.search(rf"^## {re.escape(name)}\n(.*?)(?=^## |\Z)", t, re.S | re.M)
    return m.group(1) if m else ""


def template_rules():
    t = TEMPLATE.read_text()
    rows = re.findall(r"^\| \d+ \| (.+?) \| (.+?) \| .* \|$", t, re.M)
    sections = [(name.replace("**", ""), need) for name, need in rows if not name.startswith("Title")]
    start = re.search(r"^### Start here\n(.*?)(?=^##)", t, re.S | re.M)
    start_rows = re.findall(r"^\| ([^|]+?) \| (?:always|if)", start.group(1), re.M) if start else []
    if len(sections) < 10 or len(start_rows) < 3:
        sys.exit("docs/lab-template.md: can't read its section 2 table or its Start here table")
    return sections, start_rows


def in_order(path, what, found, allowed):
    unknown = [x for x in found if x not in allowed]
    for x in unknown:
        bad(path, f"{what} '{x}' is not in the template")
    known = [x for x in found if x in allowed]
    if known != sorted(known, key=allowed.index):
        bad(path, f"{what}s out of order: expected {', '.join(sorted(known, key=allowed.index))}")
    for x in {x for x in known if known.count(x) > 1}:
        bad(path, f"{what} '{x}' appears twice")


def check_readme(lab, sections, start_rows):
    path = lab / "README.md"
    if not path.exists():
        return bad(path, "missing")
    t = path.read_text()
    top = t.split("\n## ")[0]
    if not top.startswith(f"# {lab.name}\n"):
        bad(path, f"title must be '# {lab.name}'")
    for field in ("**Question:**", "**Primary source:**"):
        if field not in top:
            bad(path, f"no {field} line before the first section")

    found = headings(t)
    in_order(path, "section", found, [name for name, _ in sections])
    adrs, lectures = sorted(lab.glob("adr/ADR-*.md")), sorted(lab.glob("docs/lectures/*.html"))
    required = {name for name, need in sections if need == "R"}
    required |= {"Decisions"} if adrs else set()
    required |= {"Lectures"} if lectures else set()
    for name, _ in sections:
        if name in required and name not in found:
            bad(path, f"no '{name}' section")
        if name in found and not section(t, name).strip():
            bad(path, f"'{name}' is empty")

    start = section(t, "Start here")
    if start:
        if "**In short:**" not in start:
            bad(path, "Start here has no **In short:** line")
        rows = dict(re.findall(r"^\| (.+?) \| (.+?) \|.*\|$", start, re.M))
        labels = [r for r in rows if r != "I want to…" and not r.startswith("---")]
        in_order(path, "Start here row", labels, start_rows)
        need = {start_rows[0]: WALK, start_rows[-1]: "#run-it"}
        need |= {start_rows[1]: "docs/lectures/"} if lectures else {}
        need |= {start_rows[2]: f"adr/{adrs[-1].name}"} if adrs else {}
        for label, link in need.items():
            if f"]({link}" not in rows.get(label, ""):
                bad(path, f"Start here needs a row '{label}' that links {link}")

    for a in adrs:
        if f"](adr/{a.name}" not in section(t, "Decisions"):
            bad(path, f"Decisions doesn't link {a.name}")
    for h in lectures:
        pdf = f"docs/pdf/{h.stem}.pdf"
        if not (lab / pdf).exists():
            bad(path, f"{h.name} has no {pdf}")
        if f"](docs/lectures/{h.name}" not in section(t, "Lectures"):
            bad(path, f"Lectures doesn't link {h.name}")
    index = lab / "docs/findings/README.md"
    if not index.exists():
        bad(index, "missing")
    else:
        for f in index.parent.glob("*.md"):
            if f != index and f"]({f.name}" not in index.read_text():
                bad(index, f"doesn't list {f.name}")


def check_walkthrough(lab):
    path = lab / WALK
    if not path.exists():
        return bad(path, "missing")
    t = path.read_text()
    before_steps = t.split("\n## 0.")[0] if "\n## 0." in t else t.split("\n## ")[0]
    if not re.search(r"\*\*What it (changes|resets)", before_steps):
        bad(path, "doesn't say, before step 0, what it changes or resets (**What it changes…**)")
    if not re.search(r"\b\d+ (to \d+ )?minutes\b", before_steps):
        bad(path, "doesn't say, before step 0, how many minutes it takes")
    for mark in ("**Look for**", "**Who pays"):
        if mark not in t:
            bad(path, f"never uses {mark}")
    for name in ("References", "Changelog"):
        if name not in headings(t):
            bad(path, f"no '{name}' section")


def check_make(lab):
    path, readme = lab / "Makefile", lab / "README.md"
    if not path.exists() or not readme.exists():
        return bad(path, "missing, or no README to compare it with")
    text, doc = path.read_text(), readme.read_text()
    targets = set(re.findall(r"^([a-zA-Z0-9_-]+):(?!=)", text, re.M))
    listed = set(re.findall(r"^([a-z0-9_-]+):.*## ", text, re.M))
    required = STANDARD + (["fetch-data"] if section(doc, "Data") else []) + \
        (["lecture-pdf"] if list(lab.glob("docs/lectures/*.html")) else [])
    for t in required:
        if t not in listed:
            bad(path, f"no '{t}' target with a ## description")
    run = set(re.findall(r"`make ([a-z0-9_-]+)", section(doc, "Run it")))
    for t in sorted(listed - run - {"help"}):
        bad(readme, f"'make {t}' is not in Run it")
    for f in (readme, lab / WALK):
        if f.exists():
            for t in sorted(set(re.findall(r"(?:^|`|&& )make ([a-z][a-z0-9_-]*)", f.read_text().split("\n## Changelog")[0], re.M)) - targets):
                bad(f, f"'make {t}' is not a target")


def slugs(t):
    """GitHub's heading anchors, numbered when a heading repeats."""
    seen, out = {}, set()
    for h in re.findall(r"^#+ (.+)$", without_code(t), re.M):
        h = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", h).strip().lower()
        s = re.sub(r"[^\w\- ]", "", h).replace(" ", "-")
        out.add(s if s not in seen else f"{s}-{seen[s]}")
        seen[s] = seen.get(s, 0) + 1
    return out


def check_links():
    n = 0
    for folder, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in SKIP]
        for path in (pathlib.Path(folder) / f for f in files if f.endswith(".md")):
            n += 1
            for link in re.findall(r"\]\(([^)\s]+)\)", re.sub(r"`[^`\n]*`", "`x`", without_code(path.read_text()))):
                if re.match(r"[a-z]+:", link):
                    continue
                target, _, anchor = link.partition("#")
                to = path.parent / target if target else path
                if not to.exists():
                    bad(path, f"broken link: {link}")
                elif anchor and to.suffix == ".md" and anchor not in slugs(to.read_text()):
                    bad(path, f"no such heading: {link}")
    return n


def main():
    sections, start_rows = template_rules()
    labs = sorted(p for p in ROOT.glob("*-lab") if p.is_dir())
    if not labs:
        sys.exit("no *-lab folders found")
    index = ROOT / "README.md"
    for lab in labs:
        check_readme(lab, sections, start_rows)
        check_walkthrough(lab)
        check_make(lab)
        row = next((r for r in section(index.read_text(), "Labs").splitlines() if f"]({lab.name}/)" in r), "")
        if f"]({lab.name}/{WALK})" not in row:
            bad(index, f"the Labs table has no row for {lab.name} that links its walkthrough")
    n = check_links()
    for p in problems:
        print(p)
    print(f"{len(labs)} labs, {n} Markdown files: " + (f"{len(problems)} problems" if problems else "ok"))
    sys.exit(bool(problems))


if __name__ == "__main__":
    main()
