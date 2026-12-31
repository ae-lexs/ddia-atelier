# Lab template

The structure every lab follows: a fixed spine plus extension slots. It was decided from [`lab-structure-audit.md`](lab-structure-audit.md) on 2026-12-26. A lab fills an extension slot only when it has content for it.

## 1. Repo-wide rules

- Documentation is Markdown and PDF only, with no HTML pages. The PDFs are snapshots of interactive pages, in `docs/pdf/`.
- Diagrams in Markdown are Mermaid.
- Everything runs in Docker. A tool on the host is allowed only when it observes the host itself, and the lab lists it under "Host dependencies".
- Every documented step is a `make` target.
- Work is committed straight to `main`, with the subject prefixed by the lab's folder name (`metastable-lab: …`), or `docs:` for the root.
- Numbers are measured under [`measurement-protocol.md`](measurement-protocol.md) and cite it by version.
- Explore with windows of 2 to 3 minutes, labeled exploratory. Then run the full-length windows on the chosen design only, in two sessions. Protocol §1.4 says what an exploratory number can decide.
- Labs don't use the realtime messaging platform, including for "Tried on". derivation-lab's existing text stays.
- The code inside a lab is free. Only where it lives is fixed.

## 2. README sections, in order

**R** required · **O** optional · **X** extension slot

| # | Section | | Rule |
|---|---|---|---|
| 1 | Title, **Question**, chapter, primary source | R | One or two sentences; the question is phrased as a question |
| 2 | **Start here** | R | The purpose in plain words, and where to go. See below |
| 3 | **Status** | R | At most 3 lines, linking the latest ADR, report or finding. No history |
| 4 | Concepts and readings | O | The concepts behind the lab, other documents that explain them, and the readings |
| 5 | Method | O | Which protocol profile is used, and this lab's deviations from it. Past about 15 lines the detail moves to `docs/method.md`, and the README links it |
| 6 | **Environment and baseline** | R | Fixed rows: CPUs, VM memory, per-container CPU and memory limits, engine memory settings, measured on, how. Then the pinned versions. A "why this one" column is **X**. Then the host dependencies |
| 7 | **Run it** | R | One table, command and what it does: first the commands that start from an empty checkout, in order, then the other standard targets and the lab's own |
| 8 | **Working agreement** | R | Table: artifact · written by. The actual split, after the fact. "Not recorded" when nobody knows |
| 9 | Configuration | X | Flags, profiles, metrics. Past about 15 lines it moves to `docs/configuration.md`, and the README links it |
| 10 | Data | X; R with external data | Source, license, size, status |
| 11 | **Layout** | R | A tree, one comment per folder |
| 12 | **Results** | R | One line per result: a claim and a link to the report that holds its numbers. No result tables |
| 13 | Decisions | R once an ADR exists | One line per ADR |
| 14 | **Findings** | R | A link to `docs/findings/README.md` |
| 15 | **What transfers** | R to close a lab | How can I apply this to other systems? See below |
| 16 | Lectures | O; R with a PDF in `docs/pdf/` | One line per PDF, linking it. See "Pages and PDFs" below |
| 17 | **If I came back** | R | At most 6 bullets: what is local and git-ignored, the commands that restore it, the next open question, traps. Where the work stands lives in the vault's STATUS.md |
| 18 | **References** | R | Two parts: "Readings", what Alexis read for the chapter, and "Other sources": datasets, tools, documentation and the rest |
| 19 | **Changelog** | R | One line per entry: date, at most 20 words, commit hash |

**What transfers** has three parts. A lab can't be closed without them; until they can be written, the section is left out, not left empty. It applies from `derivation-lab` on; earlier labs keep their text.

- **The portable tool:** a checklist, rule or measurement with nothing specific to the lab in it. From `evolution-lab` on, its format is the practice card below.
- **Where it applies, and where it breaks down.**
- **Tried on:** one other system, and what it showed.

### Practice card

The format of "The portable tool", from `evolution-lab` on: one table, *Slot · What to use · Here*, with these rows in this order. "What to use" has nothing specific to the lab. "Here" says whether the lab built it, with a link or a command, or only proposes it.

| Slot | What it holds |
|---|---|
| **Question** | What to ask before making this kind of change or choice |
| **Measurement** | What a running system should report |
| **Check** | What to run before going ahead, the strongest first, and what each check can't see |
| **Way back** | Can I go back, until when, and what does it cost? For the code, the stored data and the copies |
| **Game day** | A rehearsal in a test environment: what to do, what counts as a pass, and when to stop |

"Tried on" goes through the card slot by slot, and says what each one would have caught.

### Start here

The first section of every README, for a reader who doesn't know the chapter. It opens with **In short:** one or two plain sentences, with no term the lab has to explain first: what the lab is about and what the reader will do. Then one table, *I want to… · Go to · Needs*, with these rows in this order. "Needs" is the time, download or memory it takes, or "nothing".

| Row | When | Links |
|---|---|---|
| Understand it by doing | always | `docs/WALKTHROUGH.md`, in bold |
| See the idea in pictures | if `docs/pdf/` has a PDF | the concept map or lecture, in `docs/pdf/` |
| Know what was decided, and why | if there is an ADR | the ADRs |
| Check the numbers | if there are results | the reports, runs or findings that hold them |
| Run the experiments | always | the "Run it" section |

### Walkthrough

`docs/WALKTHROUGH.md` is required in every lab, and linked from "Start here" in its README. It rebuilds the lab's main idea step by step, from a clean clone, in about 20 to 40 minutes, at the system-design level.

- **Before the steps:** how many minutes it takes, and a **What it changes** (or **What it resets**) paragraph: anything a step resets or deletes.
- **Each step:** the command (a `make` target, shell or SQL), **Look for** (what to notice in the output), and **Who pays** (when the step moves a cost).
- **The last step** puts everything back.
- **Not a measurement:** it runs no measured windows. A number in the text links to the report, run or ADR it comes from.
- **Tested:** every command is run as written. A step that wasn't is labeled "Untested here", with the reason.
- Mermaid diagrams where they help.

### Sources

`docs/sources.md` is required from `evolution-lab` on, and linked from the README. It says what was read for the lab and where each idea shows in it. One table, a row per source, with these columns:

| Column | What it holds |
|---|---|
| **Source** | Author and title, linked |
| **How** | "Read before" for the chapter's readings, "Found" for a source the lab went to because of a question it raised |
| **Status** | "read" or "to read", by Alexis. Claude's own reading is noted apart |
| **The idea** | The one idea the lab takes from it, checked against the source |
| **Where it shows in this lab** | A link to the report, file or ADR; and what the lab did not apply |

### Pages and PDFs

- **Interactive page:** from `derivation-lab` on, every lab also has an interactive page that includes the walkthrough. It lives in Alexis's Claude account, and the repo gets only its PDF, a snapshot. `docs/WALKTHROUGH.md` stays required, and is the source for its steps.
- **Who makes them:** Claude makes the page and its PDF in the chat, Alexis downloads the PDF, and Claude Code only adds and pushes it. No lab generates a PDF.
- **Names:** `docs/pdf/<slug>.pdf`. A new version replaces the file and keeps its name.

## 3. Folder layout

```
<topic>-lab/
├── README.md, Makefile, compose.yaml, .gitignore, .env.example
├── adr/                 ADR-NNN-<slug>.md
├── docs/
│   ├── WALKTHROUGH.md   the main idea, step by step
│   ├── sources.md       what was read, and where it shows; from evolution-lab on
│   ├── briefs/          BRIEF-NN-<slug>.md                                (X)
│   ├── findings/        README.md (index) + <scope>-<topic>.md, append-only
│   ├── pdf/             <slug>.pdf, snapshots of the interactive pages      (O)
│   ├── backlog.md                                                           (O)
│   └── <extension docs> e.g. <MODEL>-DESIGN.md, configuration.md, method.md  (X)
├── reports/             every human-readable result: <ROLE>.md or <ROLE>-<token>.md; archive/ for superseded ones
├── runs/<run-id>/       committed raw output that a report or ADR cites
├── <experiment inputs>  queries/<store>/, k6/, sql/: named for what they hold
├── ingest/, projection/ source → core, core → each projection                (X)
├── scripts/             shell steps that make calls
├── tools/               the tools image: Dockerfile, pyproject.toml, uv.lock
└── data/, logs/, results/   git-ignored scratch
```

**Setup:**

- `compose.yaml`, `Makefile`, `.gitignore` and `.env.example` are at the lab's root. A lab with no settings keeps an `.env.example` that says so.
- If the lab has a tools image, its files live in `tools/`: the `Dockerfile` and the dependency and lock files. Another image's files live in that service's own folder.
- Image versions are pinned: a tag with at least major and minor (`postgres:19.0`), a dated tag, or a digest. Never `latest`, and never a major version alone.

**Folders:** a name in the tree means the same thing in every lab. Any other folder, at the root or in `docs/`, is allowed if the README's Layout lists it.

**Reports:** named `<ROLE>.md` or `<ROLE>-<token>.md`, the role in capitals. A generated report says which command made it, right under its title: "Generated by `make <target>`".

**Briefs:** as many as the lab needs.

**Extension rule:**

- A lab-specific document lives in `docs/` and is linked from the README section it serves.
- A lab-specific folder sits at the lab root, gets a line in the Layout tree, and is named for its role.
- A lab may add any artifact it needs, linked from the README section it serves. When a second lab needs the same kind, propose adding it here as an optional row.
- A finding gets its index row in the same commit as the finding.

## 4. Make targets

| Target | Meaning in every lab |
|---|---|
| `help` | Default goal. Greps `^[a-z0-9_-]+:.*## ` so that every target is listed |
| `up` | Start everything and wait until healthy |
| `down` | Stop. **Keeps** data and volumes |
| `reset` | Stop and **delete** volumes and generated state. Never touches `data/` |
| `ps`, `logs` | Containers and their logs |
| `lock` | Re-resolve the lock file in a pinned container (Python: uv) |
| `fetch-data` | Labs with external data: download into `data/` |

Lab-specific targets are named `<verb>` for an umbrella and `<verb>-<object>` for its parts.

Every target with a `##` description appears in the README's "Run it".

## 5. ADR format

- **File name:** `adr/ADR-NNN-<slug>.md`, and the title starts with `# ADR-NNN: `.
- **Front matter**, a list right under the title, with these fields in this order:
  - Status: one of Proposed, Accepted, Superseded by ADR-NNN, Amends ADR-NNN.
  - Date.
  - Evidence: links only.
  - Environment: a link to the README baseline, plus any difference from it.
- **Sections:**
  1. Decision
  2. Problem
  3. Theoretical grounding
  4. Genealogy
  5. Evidence
  6. Trade-offs: who pays
  7. Alternatives considered
  8. Residual risk

  Then References and Changelog. A revision story goes in the Changelog, not in Status.
- **Length:** about 2,500 words. A history of flipped claims goes in a finding that the ADR links.
- **Scope:** this format applies from the next ADR on. Existing ADRs keep their text and numbering.

## 6. Writing standard

1. **One fact, once.** A number lives in the report that measured it; everything else links to it.
2. **No narration of process.** Write "62 of 62 checks match", not "the rerun was then performed and …".
3. **No hedging boilerplate, and no restating of the question.** A caveat that applies to every number goes once, in the baseline section.
4. **Every sentence changes what the reader knows or does.** No lists of what a document covers, no transition sentences, no predictions of what a grep will find.
5. **Tables and bullets for comparisons, prose for arguments.**
6. **Describe what happened, not what was planned.** No template blocks left for a person to fill in, and no authorship claims beyond the working agreement. A brief records a plan and keeps its wording.
7. **No empty headers.**
8. **Historical records keep their wording.** Briefs, ADR text, findings and archived results don't change; only their link targets do.

## 7. The check

`make check-labs`, from the repo root, checks every lab against this document, and GitHub Actions runs it on every push. It reads the sections, their order and the "Start here" rows from the tables above, so a change here changes the check. It also checks the walkthrough's parts, the `make` targets, the ADR, lecture and findings links, the root README's row, and every internal link. An `.html` file in any lab fails it.

For `derivation-lab` and every later lab it also checks the setup, the folders, the ADRs and the reports against sections 3 and 5, and reads the folder names and ADR sections from there. Three labs came before those rules. They are exempt from that part only, and their files are not moved or renamed:

| Exempt lab | Reason |
|---|---|
| `snowset-lab` | Its tools image's files are at the root, not in `tools/`, and it has no `.env.example` |
| `metastable-lab` | No `.env.example`; Postgres pinned to a major version only; a comparison file directly in `runs/`; ADR-001 predates the ADR format |
| `data-models-lab` | Both ADRs predate the ADR format; three data files in `reports/`; some generated reports don't name their command under the title |

For `evolution-lab` and every later lab it also checks `docs/sources.md` and the practice card, with the columns and slots read from section 2. The card is checked once the README has a "What transfers" section.

**Before the sources table and the practice card:** `snowset-lab`, `metastable-lab`, `data-models-lab`, `derivation-lab`. They keep their text.

It can't tell whether a walkthrough still works or whether the text is clear. Run a changed walkthrough from a clean clone before committing it. On `main` the check reports a problem after the push; it doesn't block it.

## References

- Michael Nygard, "Documenting Architecture Decisions", 2011. <https://cognitect.com/blog/2011/11/15/documenting-architecture-decisions>
- Docker, "How Compose works": `compose.yaml` is the preferred file name. <https://docs.docker.com/compose/intro/compose-application-model/>
- GNU Make manual, phony targets. <https://www.gnu.org/software/make/manual/html_node/Phony-Targets.html>

## Changelog

- **2026-12-31**: The practice card gets a slot, “Way back”, after “Check”; `make check-labs` requires it.
- **2026-12-31**: `docs/sources.md` required, and the practice card as the portable tool's format, from `evolution-lab` on; both checked.
- **2026-12-29**: Documentation is Markdown and PDF only; `docs/lectures/` removed; an `.html` file in a lab fails the check.
- **2026-12-29**: Exploratory and full-length windows (protocol §1.4); `derivation-lab` no longer exempt from the structure checks.
- **2026-12-29**: Setup, folders, ADRs and reports checked in new labs; interactive page; no generated PDFs; new artifacts.
- **2026-12-29**: "Start here" required, first; working agreement after "Run it"; `make check-labs` checks this document's rules.
- **2026-12-29**: `docs/WALKTHROUGH.md` required in every lab.
- **2026-12-29**: References split into "Readings" and "Other sources"; "Run it" is one table; a long Method moves to `docs/method.md`.
- **2026-12-28**: "What transfers" added after Findings, required to close a lab, from `derivation-lab` on.
- **2026-12-26**: Created from the audit, with the decisions on O1–O10.
