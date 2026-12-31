"""Check that every lab follows docs/lab-template.md. Run with `make check-labs`.

The template is the authority: the README sections, their order and which are
required come from its section 2 table, the "Start here" rows from its table, the
folder names from section 3, the ADR format from section 5, and the labs exempt
from the structure checks from section 7. The sources table's columns and the
practice card's slots come from section 2, and the labs before them from section 7.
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
ROOT_FILES = ["compose.yaml", "Makefile", ".gitignore", ".env.example"]
TOOLS_FILES = ["Dockerfile", "pyproject.toml", "uv.lock", "requirements.txt"]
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
    adrs, lectures = sorted(lab.glob("adr/ADR-*.md")), sorted(lab.glob("docs/pdf/*.pdf"))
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
        need |= {start_rows[1]: "docs/pdf/"} if lectures else {}
        need |= {start_rows[2]: f"adr/{adrs[-1].name}"} if adrs else {}
        for label, link in need.items():
            if f"]({link}" not in rows.get(label, ""):
                bad(path, f"Start here needs a row '{label}' that links {link}")

    for a in adrs:
        if f"](adr/{a.name}" not in section(t, "Decisions"):
            bad(path, f"Decisions doesn't link {a.name}")
    for p in lectures:
        if f"](docs/pdf/{p.name}" not in section(t, "Lectures"):
            bad(path, f"Lectures doesn't link {p.name}")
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
    required = STANDARD + (["fetch-data"] if section(doc, "Data") else [])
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


def structure_rules():
    """The folder names, ADR format and exempt labs, read from the template."""
    t = TEMPLATE.read_text()
    tree = re.search(r"^## 3\..*?^```\n(.*?)^```", t, re.S | re.M).group(1)
    names = [re.split(r"\s{2,}", line.strip("│ "))[0] for line in tree.splitlines()]
    top = {n for line, x in zip(tree.splitlines(), names) if line[0] in "├└" for n in re.findall(r"([\w-]+)/", line.split(":")[0] if x.startswith("├── <") else x.split("<")[0])}
    docs = {n for line, x in zip(tree.splitlines(), names) if line.startswith("│") for n in re.findall(r"([\w-]+)/", x)}
    adr = re.search(r"^## 5\..*?(?=^## 6)", t, re.S | re.M).group(0)
    fields = re.findall(r"^  - (\w+)[:.]", adr, re.M)
    sections = [f"{n}. {name}" for n, name in re.findall(r"^  (\d)\. (.+)$", adr, re.M)] + ["References", "Changelog"]
    exempt = dict(re.findall(r"^\| `([\w-]+-lab)` \| (.+) \|$", t, re.M))
    if not {"adr", "docs", "reports", "tools"} <= top or "briefs" not in docs or len(fields) < 4 or len(sections) < 8:
        sys.exit("docs/lab-template.md: can't read its folder tree or its ADR format")
    return top, docs, fields, sections, exempt


def card_rules():
    """The sources table's columns, the practice card's slots and the labs before both, read from the template."""
    t = TEMPLATE.read_text()

    def names(heading):
        m = re.search(rf"^### {heading}\n(.*?)(?=^##)", t, re.S | re.M)
        return re.findall(r"^\| \*\*(.+?)\*\* \|", m.group(1), re.M) if m else []
    columns, slots = names("Sources"), names("Practice card")
    m = re.search(r"^\*\*Before the sources table and the practice card:\*\* (.+)$", t, re.M)
    before = re.findall(r"`([\w-]+-lab)`", m.group(1)) if m else []
    if len(columns) < 3 or len(slots) < 3 or not before:
        sys.exit("docs/lab-template.md: can't read its Sources table, its Practice card table or the labs before them")
    return columns, slots, before


def cells(row):
    return [c.strip() for c in row.strip().strip("|").split("|")]


def check_sources(lab, columns):
    """Rule: docs/sources.md exists, is linked from the README, and has the template's table."""
    path, readme = lab / "docs/sources.md", lab / "README.md"
    if not path.exists():
        return bad(path, "missing")
    if readme.exists() and "](docs/sources.md" not in readme.read_text():
        bad(readme, "doesn't link docs/sources.md")
    m = re.search(rf"^\| {re.escape(' | '.join(columns))} \|\n\|[-| ]+\|\n((?:\|.*\n?)*)", path.read_text(), re.M)
    if not m:
        return bad(path, f"no table with the columns {', '.join(columns)}")
    rows = m.group(1).splitlines()
    if not rows:
        bad(path, "its table has no sources")
    for row in rows:
        if len(cells(row)) != len(columns) or not all(cells(row)):
            bad(path, f"a source with an empty or extra cell: {row[:60]}")


def check_card(lab, slots):
    """Rule: "The portable tool" in "What transfers" is a practice card with the template's slots."""
    path = lab / "README.md"
    part = section(path.read_text(), "What transfers") if path.exists() else ""
    if not part:
        return   # left out until the lab can be closed
    if "**The portable tool" not in part:
        bad(path, "What transfers has no **The portable tool**")
    m = re.search(r"^\| Slot \| What to use \| Here \|\n\|[-| ]+\|\n((?:\|.*\n?)*)", part, re.M)
    if not m:
        return bad(path, "What transfers has no practice card: a table with the columns Slot, What to use, Here")
    rows = [cells(r) for r in m.group(1).splitlines()]
    found = [r[0].strip("*") for r in rows]
    if found != slots:
        bad(path, f"the practice card's slots are {', '.join(found) or 'missing'}; expected {', '.join(slots)}")
    for r in rows:
        if len(r) != 3 or not all(r):
            bad(path, f"the practice card's slot '{r[0].strip('*')}' has an empty or extra cell")


def walk(lab):
    for folder, dirs, files in os.walk(lab):
        dirs[:] = [d for d in dirs if d not in SKIP and d != "__pycache__"]
        yield from (pathlib.Path(folder) / f for f in files)


def check_html(lab):
    for p in walk(lab):
        if p.suffix.lower() in (".html", ".htm"):
            bad(p, "documentation is Markdown and PDF only: no HTML files in a lab")


def check_pin(path, image):
    image = re.sub(r"\$\{\w+:?-([^}]*)\}", r"\1", image.strip("\"'"))   # ${VAR:-default}
    tag = image.rsplit("/", 1)[-1].partition(":")[2]
    if "$" in image:
        bad(path, f"image '{image}' has no default, so its version isn't pinned")
    elif "@sha256:" not in image and not re.search(r"\d+\.\d+|\d{8}", tag):
        bad(path, f"image '{image}' isn't pinned to at least major.minor, a date or a digest")


def check_setup(lab):
    """Rule: the root files, the tools image in tools/, and pinned images."""
    for f in ROOT_FILES:
        if not (lab / f).is_file():
            bad(lab / f, "missing")
    for f in TOOLS_FILES:
        if (lab / f).exists():
            bad(lab / f, "an image's files live in tools/, or in its service's own folder, not at the lab's root")
    if (lab / "tools").is_dir() and not (lab / "tools/Dockerfile").exists():
        bad(lab / "tools", "has no Dockerfile")
    for path in walk(lab):
        if path.name.startswith("compose") and path.suffix in (".yaml", ".yml"):
            lines = [re.sub(r"\s+#.*", "", x) for x in path.read_text().splitlines()]
            for i, line in enumerate(lines):
                m = re.match(r"( +)image: *(\S+)", line)
                if m:
                    # an image built here is named by the lab: look for build: among the same service's keys
                    same = []
                    for step in (-1, 1):
                        j = i + step
                        while 0 <= j < len(lines) and (not lines[j].strip() or lines[j].startswith(m.group(1))):
                            same.append(lines[j])
                            j += step
                    if not any(re.match(m.group(1) + r"build:", x) for x in same):
                        check_pin(path, m.group(2))
            for block in re.findall(r"^  tools:\n((?:(?:    .*)?\n)+)", path.read_text() + "\n", re.M):
                m = re.search(r"build: *([^\s{]+)", block) or re.search(r"context: *([^\s,}]+)", block)
                if m and m.group(1).strip("\"'").removeprefix("./").rstrip("/") != "tools":
                    bad(path, "the tools image must be built from tools/")
        elif path.name.startswith("Dockerfile") or path.suffix == ".Dockerfile":
            args, stages = {}, {"scratch"}
            for line in path.read_text().splitlines():
                if m := re.match(r"ARG +(\w+)=(\S+)", line):
                    args[m.group(1)] = m.group(2)
                if m := re.match(r"FROM +(?:--\S+ +)*(\S+)(?: +AS +(\S+))?", line, re.I):
                    image = re.sub(r"\$\{?(\w+)\}?", lambda v: args.get(v.group(1), v.group(0)), m.group(1))
                    if image not in stages:
                        check_pin(path, image)
                    stages |= {m.group(2)} if m.group(2) else set()
                if m := re.match(r"COPY +.*--from=(\S+)", line):
                    if m.group(1) not in stages and not m.group(1).isdigit():
                        check_pin(path, m.group(1))
        elif path.name == "Makefile" or path.suffix == ".sh":
            text = path.read_text()
            for image in re.findall(r"^\w*IMAGE\w* *[:?]?= *([^\s$]+) *(?:#.*)?$", text, re.M):
                check_pin(path, image)
            if re.search(r"\S:latest\b", re.sub(r"^\s*#.*", "", text, flags=re.M)):
                bad(path, "uses an image tagged latest")


def check_folders(lab, top, docs):
    """Rule: the template's folder names keep their meaning; any other folder is in the README's Layout."""
    readme = lab / "README.md"
    layout = section(readme.read_text(), "Layout") if readme.exists() else ""
    for base, known in ((lab, top), (lab / "docs", docs)):
        for d in sorted(p for p in base.glob("*") if p.is_dir()):
            if d.name.startswith(".") or d.name in known | SKIP | {"__pycache__"}:
                continue
            if not re.search(rf"(?<![\w-]){re.escape(d.name)}/", layout):
                bad(d, "is not a template folder, and the README's Layout doesn't list it")
    ignored = (lab / ".gitignore").read_text().splitlines() if (lab / ".gitignore").exists() else []
    for name in ("data", "logs", "results"):
        if (lab / name).is_dir() and not any(x.lstrip("/").startswith(name) for x in ignored):
            bad(lab / ".gitignore", f"doesn't ignore {name}/")
    for folder, name, what in (("adr", r"ADR-\d{3}-[a-z0-9-]+\.md", "ADR-NNN-<slug>.md"),
                               ("docs/briefs", r"BRIEF-\d{2}[a-z]?-[a-z0-9-]+\.md", "BRIEF-NN-<slug>.md"),
                               ("docs/findings", r"README\.md|[a-z0-9-]+\.md", "<scope>-<topic>.md"),
                               ("docs/pdf", r"[a-z0-9-]+\.pdf", "<slug>.pdf")):
        for p in sorted((lab / folder).glob("*")):
            if not p.name.startswith(".") and not re.fullmatch(name, p.name):
                bad(p, f"{folder}/ holds only {what}")
    for p in sorted((lab / "runs").glob("*")):
        if p.is_file() and not p.name.startswith("."):
            bad(p, "runs/ holds one folder per run")
    for p in walk(lab):
        if re.match(r"(ADR|BRIEF)-\d", p.name) and p.parent not in (lab / "adr", lab / "docs/briefs"):
            bad(p, "an ADR lives in adr/ and a brief in docs/briefs/")


def check_adrs(lab, fields, wanted):
    """Rule: an ADR's name, front matter and sections follow the template."""
    seen = {}
    for path in sorted((lab / "adr").glob("ADR-*.md")):
        t, number = path.read_text(), path.name[:7]
        if number in seen:
            bad(path, f"{number} is also {seen[number]}")
        seen[number] = path.name
        if not t.startswith(f"# {number}: "):
            bad(path, f"title must start with '# {number}: '")
        front = re.match(r"# .*\n\n((?:- .*\n(?:  .*\n)*)+)", t)
        items = dict(re.findall(r"^- \*\*(\w[\w ]*):\*\* (.*(?:\n  .*)*)", front.group(1), re.M)) if front else {}
        if list(items) != fields:
            bad(path, f"front matter is {', '.join(items) or 'missing'}; expected {', '.join(fields)}")
        status = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", items.get("Status", ""))
        if "Status" in items and not re.fullmatch(r"(Proposed|Accepted|(Superseded by|Amends) ADR-\d{3})\.?", status):
            bad(path, f"Status '{status[:50]}' is not Proposed, Accepted, Superseded by ADR-NNN or Amends ADR-NNN")
        if "Date" in items and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", items["Date"].strip()):
            bad(path, "Date is not YYYY-MM-DD")
        evidence = items.get("Evidence", "")
        rest = re.sub(r"\[[^\]]*\]\([^)]*\)", "", evidence)
        if "Evidence" in items and ("](" not in evidence or re.sub(r"[\s,;.]|\band\b", "", rest)):
            bad(path, "Evidence must be links only")
        if "Environment" in items and "](../README.md#environment-and-baseline)" not in items["Environment"]:
            bad(path, "Environment must link ../README.md#environment-and-baseline")
        if headings(t) != wanted:
            found = headings(t)
            missing, extra = [x for x in wanted if x not in found], [x for x in found if x not in wanted]
            bad(path, "sections don't follow the template: " + "; ".join(
                ([f"missing {', '.join(missing)}"] if missing else []) + ([f"unexpected {', '.join(extra)}"] if extra else []) or ["wrong order"]))


def check_reports(lab):
    """Rule: a report's name, and the command that made a generated one."""
    code = "\n".join(p.read_text(errors="ignore") for p in walk(lab)
                     if p.name == "Makefile" or p.suffix in (".py", ".sh", ".go", ".js", ".ts", ".sql"))
    targets = set(re.findall(r"^([a-zA-Z0-9_-]+):(?!=)", (lab / "Makefile").read_text(), re.M)) if (lab / "Makefile").exists() else set()
    for path in sorted((lab / "reports").rglob("*")):
        if path.name.startswith("."):
            continue
        if path.is_dir():
            if path != lab / "reports/archive":
                bad(path, "reports/ has no folder but archive/")
            continue
        if not re.fullmatch(r"[A-Z][A-Z0-9]*(-[A-Z0-9]+)*(-[a-z0-9_]+)*\.md", path.name):
            bad(path, "a report is named <ROLE>.md or <ROLE>-<token>.md")
        if path.suffix != ".md":
            continue
        t = path.read_text()
        made = re.match(r"# .*\n\n?Generated by `make ([\w-]+)", t)
        if made and made.group(1) not in targets:
            bad(path, f"says it was made by 'make {made.group(1)}', which is not a target")
        if not made and (re.search(r"^Generated (by|with|from)\b", t, re.M | re.I) or re.search(
                rf"[\"'](?:[^\"'\s]*/)?{re.escape(path.name)}[\"']|(?:[Ww]rites? |> *)reports/{re.escape(path.name)}", code)):
            bad(path, "is generated, but doesn't say 'Generated by `make <target>`' right under its title")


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
    top, docs, fields, adr_sections, exempt = structure_rules()
    columns, slots, before = card_rules()
    for name in {*exempt, *before}:
        if not (ROOT / name).is_dir():
            bad(TEMPLATE, f"section 7 names {name}, which doesn't exist")
    index = ROOT / "README.md"
    for lab in labs:
        check_readme(lab, sections, start_rows)
        check_walkthrough(lab)
        check_make(lab)
        check_html(lab)
        if lab.name not in exempt:
            check_setup(lab)
            check_folders(lab, top, docs)
            check_adrs(lab, fields, adr_sections)
            check_reports(lab)
        if lab.name not in before:
            check_sources(lab, columns)
            check_card(lab, slots)
        row = next((r for r in section(index.read_text(), "Labs").splitlines() if f"]({lab.name}/)" in r), "")
        if f"]({lab.name}/{WALK})" not in row:
            bad(index, f"the Labs table has no row for {lab.name} that links its walkthrough")
    n = check_links()
    for p in problems:
        print(p)
    print(f"{len(labs)} labs ({len(exempt)} exempt from the structure checks), {n} Markdown files: " + (f"{len(problems)} problems" if problems else "ok"))
    sys.exit(bool(problems))


if __name__ == "__main__":
    main()
