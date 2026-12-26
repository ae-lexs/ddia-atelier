# Lab structure audit: a template for every lab, before chapter 4

A read-only audit of every lab in the repo. It proposes one structure every lab can follow: a fixed spine and named extension slots. Nothing outside this file was changed to produce it.

**Scope:** every tracked file at commit 2febcf5, 232 files in total. Git-ignored files (`data/`, `logs/`, metastable-lab's `results/`) were read only to check the invariants. **Labs found:** `snowset-cost` (chapter 1), `metastable-lab` (chapter 2) and `data-models-lab` (chapters 3 and 5). There are no others. The root holds only `README.md` and `.gitignore`.

**Reference counts:** `git grep` over tracked files. A count is the number of lines that contain the name. **Live** files are the code, the Makefiles, the READMEs, the design docs and the reports. **Historical** files are the briefs, the ADRs, the findings and the archived results.

## 1. Invariants

| Invariant | Holds? | Violations |
|---|---|---|
| Every document is Markdown | **No, by design** | 6 HTML lectures and 6 PDFs (`metastable-lab/docs/`, `data-models-lab/docs/lectures/`, `docs/pdf/`). They are teaching artifacts, not records; the template makes them a named exception (§4e). Seven `summary.txt` files in `metastable-lab/results-archive/` are generated run output, not documents |
| Diagrams are Mermaid inside Markdown | **Yes, for Markdown** | The only diagrams in Markdown are the three in `data-models-lab/docs/*-DESIGN.md`, and all three are Mermaid. The two README layout trees are file listings, not diagrams. The HTML lectures draw their figures in JavaScript, which falls under the same lecture exception |
| Everything runs in Docker, nothing installed on the host | **Mostly** | `data-models-lab/scripts/ledger-event.sh` calls the host's `python3` three times, for timestamps and the summary line: it needs a Python on the host. `snowset-cost`'s `make download` runs the host's `curl`. `metastable-lab` runs `pmset`, `date -j` and `caffeinate` on the host (`scripts/host-sleeps.sh`, Makefile `KEEPAWAKE`), and `column` in `make sweep-report`. Those tools ship with macOS, so nothing is installed, but `date -j` and `pmset` are macOS-only: the lab doesn't run on a Linux host |
| Every lab is driven by `make` | **Mostly** | Two scripts are documented to be run directly: `metastable-lab/scripts/calibrate-cache.sh` (README, Setup table) and `data-models-lab/scripts/ledger-event.sh` (`reports/EVOLUTION-LEDGER.md`, "Availability") |
| Work is committed straight to `main` | **Yes** | 64 commits, 0 merges, one branch, no pull requests (`gh pr list --state all` is empty). Commit subjects have no common prefix: 18 start with `metastable-lab:`, 7 with `data-models-lab:`, 1 with `snowset-cost:`, and 38 with a topic (`docs:`, `ADR-001:`, `D5:`, `7b:` and others), so `git log --grep` can't select one lab's history |

## 2. Inventory

### 2.1 READMEs, sections in order

**snowset-cost** (940 words)

| Section | Holds |
|---|---|
| Title, Goal, Dataset repo | the question (COST and "Big Data Is Dead" on Snowset) and the dataset link |
| Setup rules | two rules: Docker only; DuckDB reading Parquet |
| Phases | phase 1 (DuckDB) with its one hypothesis; phase 2 (Spark), later |
| Working agreement | "Claude does the setup and plumbing … I write those myself" |
| Environment | the pinned versions; the uv rule |
| ↳ The single machine (COST baseline) | measured CPUs, RAM, DuckDB threads, memory limit and spill; how each was measured |
| Data | the two archives, their sizes and status; how data stays out of git |
| Commands | the make targets |
| Layout | file tree |
| References | 7 sources |
| Changelog | 2 entries |
| Findings | one link, placed after the Changelog |

**metastable-lab** (4,743 words)

| Section | Holds |
|---|---|
| Title, Goal, Primary source | the question and the OSDI '22 paper |
| Concepts | **empty** |
| Methodology | **empty** |
| Stack | components, role and "why this one" (9 rows) |
| ↳ Configuration flags | 21 flags: where, default, status (479 words) |
| ↳ Mitigation flags | the 4 fixes and their counters; the Little's Law derivation of `MAX_DB_WAITERS` (413) |
| ↳ Profiles | `knee` and `baseline-v1` (109) |
| ↳ Metrics | every series and its meaning; the deadline headers (505) |
| Setup | make commands, UIs |
| ↳ The sweep CSV | how `make sweep-report` builds each row (143) |
| ↳ The phase script and its report | the k6 phase run, its validity checks, `phases.csv`, `timeseries.csv`, `drain.csv`, `summary.txt`, `make compare`, the counter-reading rule (816) |
| ↳ CPU budget | per-container CPU limits in the 10-CPU VM |
| ↳ Layout | file tree |
| Experiment Phases | **empty** |
| Results | **empty** |
| ADRs | ADR-001, one line |
| Lectures | the concept map and 4 lectures, each with its PDF |
| Appendix — Five Questions | **empty** |
| References | 22 sources |
| Changelog | 9 entries, 819 words |

**data-models-lab** (3,338 words)

| Section | Holds |
|---|---|
| Title, Goal | the question |
| Where it stands | sessions 1–4 retold, ending "Next: phase 2" (149 words) |
| Phase 2 (brief 05b) | phase 2 done: Chicago in every store, 62 of 62 checks |
| What's here | 34-row table, one row per path or file group (760 words, with the paragraph below) |
| ↳ rename paragraph | where the old design-doc name may still be found by grep |
| Data | the two datasets, source, license, a "This session" column |
| Run it | the pipeline in 7 make commands; shells, `down`/`reset`, `lock`, `lecture-pdf` |
| Running the queries | `make query` per store; `make results-all` |
| Results across models | the 13-row results table; memory budget; superseded runs (680 words) |
| The document model | Mongo as a projection of `core.*`; its indexes |
| The graph model | Neo4j as a projection; constraints and indexes |
| Raw landing | `raw.met_objects` as the schema-on-read zone |
| Lecture | the chapter 3 page and its PDF |
| References | 7 sources |
| Changelog | 26 entries, 657 words |

### 2.2 What each README has

✓ present · ◐ partial or elsewhere · ✗ absent · **E** empty header

| Element | snowset-cost | metastable-lab | data-models-lab |
|---|---|---|---|
| Question or thesis | ✓ Goal | ✓ Goal | ✓ Goal |
| Concepts and readings | ◐ in the findings ("Papers behind this experiment") | **E**; ◐ concept map in Lectures | ◐ in each design doc §7 and the lecture |
| Methodology | ◐ the hypothesis under Phases | **E**; ◐ spread through Setup's subsections | ◐ first paragraph of Results; protocol in `docs/README.md` |
| Stack with rationale | ◐ versions, no rationale | ✓ "Why this one" column | ◐ one row of What's here, versions only |
| Configuration flags | ✗ | ✓ | ✗ (`.env.example`, `FORCE=1`) |
| Setup with make commands | ✓ Commands | ✓ Setup | ✓ Run it, Running the queries |
| Layout | ✓ tree | ✓ tree | ◐ What's here table |
| Experiment phases | ✓ Phases | **E** | ◐ in the briefs and Where it stands |
| Results | ◐ link to findings | **E**; ◐ in the ADR and lectures | ✓ table (stale, §3.3) |
| ADRs | ✗ (none) | ✓ | ◐ What's here rows, no section |
| Findings | ✓ (after Changelog) | ✗ | ◐ one What's here row |
| Lectures | ✗ | ✓ | ✓ |
| References | ✓ | ✓ | ✓ |
| Changelog | ✓ | ✓ | ✓ |
| "If I came back" | ✗ | ✗ | ✗ |
| Working agreement | ✓ (did not hold, §5.2) | ✗ | ✗ (stated only in `queries/README.md`, and false) |
| Environment and measured baseline | ✓ single-machine table | ✓ CPU budget, under Setup | ◐ memory budget inside Results; `logs/protocol/environment.txt` is git-ignored |

None of the three has "if I came back". The vault's `DDIA Atelier/STATUS.md` ("Local state", "Next action") does that job today.

### 2.3 Folders and files, by role

| Role | snowset-cost | metastable-lab | data-models-lab |
|---|---|---|---|
| ADRs | — | `adr/ADR-001-overload-protection.md` | `adr/ADR-001-data-model-selection.md`, `adr/ADR-002-schema-evolution.md` |
| Design docs | — | — | `docs/RELATIONAL-DESIGN.md`, `DOCUMENT-DESIGN.md`, `GRAPH-DESIGN.md`, indexed by `docs/README.md` |
| Briefs | — | — | `docs/briefs/BRIEF-01` … `BRIEF-05b` (6) |
| Findings | `docs/findings-session-1.md` | `results-archive/trigger-retries/drain-note.md` (one note, filed with its run) | `docs/findings/<scope>-<topic>.md` (8) and its index `docs/findings/README.md` |
| Backlog | open questions at the end of the findings | — | `docs/backlog.md` |
| Reports and results | inside the findings doc | `results/<run>/` (git-ignored), `results-archive/<run>/` (12 runs, 69 files, committed) | `reports/` (9 Markdown, 3 data files), `queries/RESULTS-all.md` (generated), `queries/RESULTS-{postgres,mongo}.md` (archived) |
| Lectures | — | `docs/concept-map.html`, `docs/lectures/*.html` (4), `docs/pdf/*.pdf` (5) | `docs/lectures/ch3-five-concepts.html`, `docs/pdf/ch3-five-concepts.pdf` |
| Queries or experiments | `sql/`, `notebooks/` (both empty; the queries are only in the findings) | `k6/load.js`, `profiles/*.mk` | `queries/{postgres,mongo,neo4j}/` (23 files) |
| Pipeline code | — | `service/` (Go), `report/` (Go), `seed/` | `ingest/`, `projection/`, `postgres/migrations/` |
| Scripts | — | `scripts/*.sh` (6) | `scripts/run-protocol.sh`, `ledger-event.sh`, `lecture_pdf.py` |
| Tools image | `Dockerfile`, `pyproject.toml`, `uv.lock` at the root | per service (`service/Dockerfile`) | `tools/Dockerfile`, `tools/pyproject.toml`, `tools/uv.lock` |
| Infrastructure config | `compose.yaml` | `compose.yaml`, `grafana/`, `prometheus/`, `otel-collector/`, `toxiproxy/` | `docker-compose.yml`, `.env.example` |
| Data | `data/` (git-ignored, 11 GB) | `seed/seed.sql` (generated in Postgres) | `data/raw/` (git-ignored), `reports/expected-counts.json` |
| Logs | — | — | `logs/` (git-ignored) |

### 2.4 Make targets

| Target | snowset-cost | metastable-lab | data-models-lab |
|---|---|---|---|
| `help` (default goal) | ✓ | ✓ | ✓ |
| `up` | starts JupyterLab | starts the stack, applies base latency | starts 3 databases, builds tools, logs to `logs/` |
| `down` | stops | **stops and deletes volumes** | stops, **keeps volumes** |
| `reset` | — | — | stops and deletes volumes |
| `ps` | — | ✓ | ✓ |
| `logs` | ✓ | ✓ | — |
| `lock` | ✓ (uv image 0.9.5) | — | ✓ (`pip install uv==0.14.0` in a Python image) |
| `clean` | deletes the image | — | — |
| `restart`, `build`, `shell`, `sql`, `python`, `run`, `add`, `remove` | ✓ | — | — |
| data in | `download`, `extract` | `seed` | `fetch-data`, `profile`, `migrate`, `ingest`, `ingest-*` |
| shells | `shell`, `sql`, `python` | — | `psql`, `mongosh`, `cypher-shell` |
| run the experiment | (by hand, in the CLI) | `warm`, `sweep`, `phases`, `drain`, `service` | `query`, `results-all`, `project`, `project-*` |
| reports | — | `sweep-report`, `phases-report`, `compare`, `config` | inside `profile`, `ingest-*`, `results-all` |
| faults | — | `inject-latency`, `clear-faults`, `flush-cache`, `base-latency`, `annotate` | — |
| lectures | — | — (the PDFs have no target) | `lecture-pdf` |

**Common to all three:** `help`, `up`, `down`, and `down` means two different things. **Name style:** kebab case everywhere, except two data-models-lab targets carry a table name with an underscore (`project-artwork_doc`, `check-artwork_doc-vs-mongo`). The `help` grep in snowset-cost and metastable-lab matches `[a-z-]+` only, so a target name with a digit or an underscore would be silently missing from `make help` there.

## 3. Differences and gaps

### 3.1 The same thing, named differently

| Thing | snowset-cost | metastable-lab | data-models-lab |
|---|---|---|---|
| How to run it | Commands | Setup | Run it, Running the queries |
| The machine | Environment → The single machine | Setup → CPU budget | Results across models (last paragraph); `RESULTS-all.md` "Machine and memory" |
| Compose file | `compose.yaml` | `compose.yaml` | `docker-compose.yml` |
| Findings | `docs/findings-session-1.md` | a note in `results-archive/` | `docs/findings/<scope>-<topic>.md` |
| Concept page | — | `docs/concept-map.html` (at `docs/`) | `docs/lectures/ch3-five-concepts.html` |
| Stop, delete data | — | `down` | `reset` |
| Last brief's title | — | — | "Brief NN:" for 01–05, "Prompt:" for 05b |

### 3.2 One lab has it, the others lack it: gap or lab-specific?

| Element | Has it | Verdict |
|---|---|---|
| Working agreement | snowset-cost | **Gap** in the other two. data-models-lab states one only in `queries/README.md`, and it's false (§5.2) |
| Measured baseline | all three, differently | **Gap in form:** each lab measures something, none in the same rows. metastable-lab budgets CPU but not memory; data-models-lab budgets memory, and its environment file is git-ignored |
| Findings folder with an index | data-models-lab | **Gap:** snowset-cost has one findings file outside a folder; metastable-lab files its one note with a run |
| Briefs | data-models-lab | **Lab-specific:** briefs started with chapter 3. Make the slot optional |
| Design docs | data-models-lab | **Lab-specific:** one per model compared |
| Configuration flags, profiles, metrics | metastable-lab | **Lab-specific:** a load lab is configured by flags; a store-comparison lab by schema |
| Fault targets | metastable-lab | **Lab-specific** |
| ADRs | metastable-lab, data-models-lab | **Not yet a gap:** snowset-cost's phase 1 records "Design decisions" inside its findings; an ADR is due when phase 2 compares engines |
| `make reset`, `make ps` | some | **Gap:** standard targets (§4c) |
| `make lecture-pdf` | data-models-lab | **Gap** in metastable-lab, whose PDFs have no command that rebuilds them |
| Shared measurement protocol | data-models-lab (`docs/README.md`), local to the lab | **Gap:** the protocol is restated in `docs/README.md`, `queries/RESULTS-all.md` and the README's results section (§4f) |
| "If I came back" | none | **Gap** in all three |

### 3.3 Your hypotheses, checked

| # | Hypothesis | Verdict | Evidence |
|---|---|---|---|
| 1 | metastable-lab has empty section headers | **Confirmed**, all five | Concepts (line 7), Methodology (9), Experiment Phases (196), Results (198), Appendix — Five Questions (214): 0 words each |
| 2 | data-models-lab's "Where it stands" retells the changelog | **Confirmed**, and it contradicts the next paragraph | Its sessions 1–4 match the changelog entries of 2026-12-23 to 2026-12-25. It ends "Next: phase 2"; the paragraph after it says phase 2 is done |
| 3 | its Data table is stale | **Confirmed** | Chicago: "Downloaded and inventoried from the tarball; not extracted, not loaded". `reports/INGEST-aic.md` loads 140,380 Chicago artworks. The column header is still "This session" |
| 4 | its results table duplicates `queries/RESULTS-all.md` | **Confirmed, and worse: it is stale against it** | The README table is the Met-only run; `RESULTS-all.md` was regenerated with both sources (99bb7b9). Q1 Postgres 1.7 vs 1.3 ms; Q3 declarative 2,065.0 vs 2,559.5 ms; "49 count checks" vs 62; Q5 "0 rows: phase 2". `docs/README.md`'s comparison table copies the same old numbers |
| 5 | the paragraph about the old design-doc file name is noise | **Confirmed** | It predicts what a grep will find (line 7 of BRIEF-02). No reader needs it to use the lab |
| 6 | both long changelogs have entries of several hundred words | **Partly rejected** | The longest entry is 152 words (metastable-lab, Session 3); its next two are 148 and 109. data-models-lab's longest is 64. The totals are large: 819 words in 9 entries and 657 in 26 |
| 7 | results live in four different places | **Confirmed, and there are more** | `results/` + `results-archive/` (metastable-lab); `queries/RESULTS-all.md` and two archived `RESULTS-*.md`; `reports/`; `docs/findings-session-1.md`. Copies of numbers also sit in the data-models-lab README, `docs/README.md`, each design doc §5 and both ADRs' Evidence |
| 8 | `snowset-cost` breaks the `-lab` naming | **Confirmed** | The other two end in `-lab`. Its name appears on 10 lines in 5 files (root README 3, its README 2, its findings 1, `pyproject.toml` 1, `uv.lock` 1) |

## 4. Proposed common template

### (a) README sections, in order

**R** required · **O** optional · **X** extension slot (a lab fills it only when it has the content)

| # | Section | R/O | Rule |
|---|---|---|---|
| 1 | Title, **Question**, chapter, primary source | R | One or two sentences. The question is a question, not a goal statement |
| 2 | **Status** | R | At most 3 lines: the phase, plus links to the latest ADR, report or finding. No history: history goes in the Changelog. The vault's STATUS.md remains the place for "where we are" |
| 3 | **Working agreement** | R | A table: artifact · written by · notes. It records the actual split, filled in after the fact (§5.2) |
| 4 | Concepts and readings | O | Links to the lecture or concept map and the readings list. Omit the header when there is nothing |
| 5 | Method | O | One paragraph, plus a citation of the shared protocol's version (§4f) and this lab's deviations from it |
| 6 | **Environment and baseline** | R | Fixed rows: CPUs, VM memory, per-container CPU and memory limits, the engine's own memory settings, measured on (date), how measured. Below them, the pinned versions; a "why this one" column is **X** (metastable-lab's Stack) |
| 7 | **Run it** | R | The standard targets (§4c) first, then the lab's own. One line each; `make help` holds the rest |
| 8 | Configuration | X | Flags, profiles, metrics. When it runs past about 15 lines, it moves to `docs/configuration.md` and the README keeps a pointer |
| 9 | Data | X, R with external data | Source, license, size, current status. Status is a fact that the data's own report confirms |
| 10 | **Layout** | R | A tree, one comment per folder, no per-file rows |
| 11 | **Results** | R | One line per result: the claim and a link to the report that holds the number. No result tables in the README |
| 12 | Decisions | R once an ADR exists | One line per ADR |
| 13 | **Findings** | R | A link to `docs/findings/README.md` |
| 14 | Lectures | O | One line per page, with its PDF |
| 15 | **If I came back** | R | At most 6 bullets: what is local and git-ignored, the commands that restore it, the next open question, known traps. Durable how-to-resume, not status |
| 16 | **References** | R | Primary sources |
| 17 | **Changelog** | R | One line per entry: date, at most 20 words, commit hash |

**The three spine candidates, weighed:**

- **Working agreement: spine.** The only lab that has one didn't keep it (§5.2), and the lab that never wrote one down claims authorship that isn't true. Every one of the 64 commits carries the same Co-Authored-By trailer, so git can't tell who wrote what. A truthful per-lab table is the only record of it.
- **Environment and baseline: spine, with fixed rows.** All three labs already measure the machine, and none uses the same rows. Fixed rows make numbers comparable across labs and show what is missing: metastable-lab has no memory row, and data-models-lab's environment file is git-ignored.
- **"If I came back": spine, but kept small.** It overlaps the vault's STATUS ("Local state", "Next action"). The split: the vault says where the work stands; the README says how to pick it up, which stays true longer.

### (b) Folder layout and naming

```
<topic>-lab/
├── README.md, Makefile, compose.yaml, .env.example
├── adr/                 ADR-NNN-<slug>.md
├── docs/
│   ├── briefs/          BRIEF-NN-<slug>.md                     (X)
│   ├── findings/        README.md (index) + <scope>-<topic>.md
│   ├── lectures/        <slug>.html                              (O)
│   ├── pdf/             <slug>.pdf, same stem as the lecture     (O)
│   ├── backlog.md                                                (O)
│   └── <extension docs> e.g. <MODEL>-DESIGN.md + README.md, configuration.md   (X)
├── reports/             every human-readable result: <ROLE>-<token>.md, generated or written
├── runs/                committed raw outputs that a report or ADR cites   (X)
├── <experiment inputs>  queries/<store>/, k6/, sql/: named for what they hold
├── ingest/, projection/ source → core, core → each projection     (X)
├── scripts/             shell steps that make calls
├── tools/               the tools image: Dockerfile, pyproject.toml, uv.lock
├── data/, logs/, results/   git-ignored
```

**Naming rules,** reusing what data-models-lab settled (ba4290a):

- Lab folders: `<topic>-lab`.
- Code folders are named by role: `ingest/` (source → core) and `projection/` (core → other stores).
- Reports are `reports/<ROLE>-<token>.md` in CAPS. A generated report says so in its first line.
- Findings are `<scope>-<topic>.md`, append-only, with an index row added in the same commit.
- Experiment files keep one stem per question across stores.
- **Extension rule:** a lab-specific document lives in `docs/`, gets a row in `docs/README.md`, and is linked from the README section it serves. A lab-specific folder sits at the lab root, gets a line in the Layout tree, and is named for its role.

### (c) Make targets

| Target | Meaning in every lab |
|---|---|
| `help` | default goal; grep `^[a-z0-9_-]+:.*## ` so that every target is listed |
| `up` | start everything and wait until healthy |
| `down` | stop and **keep** data and volumes |
| `reset` | stop and **delete** volumes and generated state (never `data/`) |
| `ps`, `logs` | containers and their logs |
| `lock` | re-resolve `uv.lock` in a pinned uv image |
| `fetch-data` | when the lab has external data: download into `data/`, with a manifest |
| `lecture-pdf` | when the lab has lectures |

Lab-specific targets are `<verb>` for an umbrella and `<verb>-<object>` for its parts: `ingest` and `ingest-met`, `project` and `project-mongo`, `sweep` and `sweep-report`. Every documented step has a target, including `calibrate-cache` and `ledger-event`.

### (d) ADR format

**The comparison:** the three ADRs already share the same seven numbered sections, in order: 1 Decision, 2 Problem, 3 Theoretical grounding, 4 Genealogy, 5 Trade-offs: who pays, 6 Alternatives considered, 7 Residual risk. They differ in:

| | metastable ADR-001 | data-models ADR-001 | data-models ADR-002 |
|---|---|---|---|
| Words | 2,112 | 6,505 | 4,459 |
| Front matter | Status, Date, Evidence, Inputs, Environment | Status (with its revision story), Date, Evidence, Designs, Environment | Status (with its revision story), Date, Evidence, Findings, Environment |
| Evidence | in the front matter only | an unnumbered section between §6 and §7, plus "Measurement history" | an unnumbered section between §6 and §7 |
| Evidence as links | no (plain paths) | yes | yes |
| References, Changelog | **absent** | present | present |

**Proposal:**

- **Front matter:** Status, one of Proposed, Accepted, Superseded by ADR-NNN, or Amends ADR-NNN. Then Date, Evidence (links only), and Environment (a link to the README's baseline section, plus any difference from it). The revision story moves out of Status into the Changelog.
- **Sections:** 1 Decision · 2 Problem · 3 Theoretical grounding · 4 Genealogy · 5 Evidence · 6 Trade-offs: who pays · 7 Alternatives considered · 8 Residual risk · References · Changelog.
- **Length:** about 2,500 words. A measurement history that flipped claims belongs in a finding that the ADR links.

### (e) Lectures

`docs/lectures/<slug>.html` holds the lecture and `docs/pdf/<slug>.pdf` its snapshot, with the same stem. `make lecture-pdf` prints every page in its default state. The HTML is the one allowed non-Markdown document. Its figures are drawn in its own code, and Mermaid isn't required there. metastable-lab's `docs/concept-map.html` moves into `docs/lectures/`.

### (f) The measurement protocol, shared and versioned

Write it once, at `docs/measurement-protocol.md`, version 1. Labs cite "protocol v1 §n" instead of restating it. Today it is restated in data-models-lab's `docs/README.md`, in its `queries/RESULTS-all.md` and in its README's results section. Its content:

- **1 cold run, then 10 or more warm runs.** Cold is defined per store: the restart that empties the engine's cache; the VM's page cache is not dropped.
- **One uniform client harness per lab:** wall time around send-and-read-all, uninstrumented, writes including their commit. Profiling is a separate run.
- **Medians always.**
- **Tails only with 100 or more samples.**
- **Ranges across sessions** for any number a decision depends on.
- **The machine:** the README's baseline rows are recorded with every result.

**A conflict to decide before v1:** data-models-lab's ADR-001 and ADR-002 report p95 of 10 warm runs, and ADR-001's trigger zones are p95 ranges. Under the 100-sample rule these are not tails. metastable-lab's p99s come from Prometheus histograms over 45 to 60 s windows of hundreds of requests per second: thousands of samples, but from an open-loop load run, not repeated queries. See option O3.

## 5. Writing standard

### 5.1 Rules for every lab document

1. **One fact, once.** A number lives in the report that measured it. Everywhere else links to it. A README holds claims and links, not result tables.
2. **No narration of process.** Write "62 of 62 checks match", not "the rerun was then performed and …". Session history belongs in the Changelog and the briefs.
3. **No hedging boilerplate, and no restating of the question.** A caveat that applies to every number (one laptop, absolute times belong to this machine) is stated once, in the baseline section.
4. **Every sentence changes what the reader knows or does.** Cut lists of what a document covers, transition sentences, and predictions of what a grep will find.
5. **Tables and bullets for comparisons, prose for arguments.**
6. **Describe what happened, not what was planned.**
   - No template blocks left for a person to fill in.
   - No authorship claims beyond the working agreement.
   - A brief records a plan and keeps its wording. A README, a report or a code header records what is true.
7. **No empty headers.**
8. **Changelog:** one line per entry, at most 20 words, with a commit hash.
9. **Status:** at most 3 lines.

Rules 7, 8 and 9 and the phrases in rule 6 can be checked by grep. The second prompt can add a `make lint-docs` check if you want one (option O9).

### 5.2 Authorship and planned-work passages, per lab

**snowset-cost**

| Where | Passage | Status |
|---|---|---|
| `README.md:22` | "Claude does **not** write the analysis queries or draw conclusions; I write those myself." | **Did not hold for conclusions:** `docs/findings-session-1.md`, "Reasoning and interpretation", is labeled "*Drafted with Claude from the session discussion*". The queries can't be traced from the repo: they exist only in the findings, committed in 3696c46 with the Claude trailer, and `sql/` and `notebooks/` are empty. Plumbing (f18902c, a7d056e) held. You know who wrote the six queries; the working agreement table should say it |
| `docs/findings-session-1.md` | Hypotheses written for Q1, Q2, Q3 and Q5; none for Q4 and Q6 | Accurate as it stands |

**metastable-lab**

No working agreement anywhere and no authorship claims. The actual split (service, k6 script, ADR, lectures) isn't recorded. The template's table is the first record of it, and only you can fill it in.

**data-models-lab**

| Where | Passage | Status |
|---|---|---|
| `README.md:27` | "The experiment's questions, written by hand" | **False:** Claude wrote the queries |
| `queries/README.md:3` | "written by hand against each model" | **False** |
| `queries/README.md:17` | "an empty PREDICTIONS block to fill in before running … The queries and predictions are part of the experiment, and Alexis writes them." | **False** for the queries. The predictions were mostly never written (below) |
| 23 query files, PREDICTIONS blocks | `(fill in BEFORE running)` | **21 empty**, every line `?` or `yes / no`. **2 partly filled:** `postgres/q1_one_artwork.sql` (3 of 4 lines: 12, 10, 15ms) and `postgres/q2_same_donor.sql` (3 of 4: 6, 100, 15ms), first committed in 790f6b0. Please confirm these values are yours |
| 23 query files, RESULT blocks | `execution time (cold / warm):`, `what surprised me:` (in 21) | **All 23 empty.** The results live in `queries/RESULTS-all.md` instead |
| `docs/GRAPH-DESIGN.md:86` | "Predictions to write in the PREDICTIONS blocks before running:" followed by two predictions | It assigns work that wasn't done. The two predictions written here are the only written ones for Q3 and the depth sweep; the Cypher blocks stayed empty |
| `docs/README.md:63` | "Your first single-table sketch was a document squashed into a row." | Tutor voice addressed to you, in a design index |
| `adr/ADR-002-schema-evolution.md:151`; `reports/EVOLUTION-LEDGER.md:84, 153` | "none touched a PREDICTIONS block" / "PREDICTIONS untouched" | True, but it guards blocks that are empty. ADR text stays as written; the ledger lines can go |
| `docs/briefs/BRIEF-02:14`, `BRIEF-03:48`, `BRIEF-04:7, 38` | "I write the queries myself."; "left empty for me to fill in"; "Leave every PREDICTIONS block empty" | Historical plans: they keep their wording. They show where practice diverged from the plan, at brief 02 |

**Outside the repo:** the vault's `DDIA Atelier/STATUS.md` says "In data-models-lab, the query files' SQL and PREDICTIONS blocks are Alexis's". By your account that is false for the SQL, and the blocks are empty. That file is out of this audit's write scope.

### 5.3 Worst offenders, with estimated cuts

| File § section | Words now | Problem | Estimated cut |
|---|---|---|---|
| data-models-lab `README.md` § Results across models | 680 | Duplicates `RESULTS-all.md`, and its numbers are stale against it (§3.3 #4) | −90%: claims and links, no table |
| data-models-lab `README.md` § What's here + rename paragraph | 760, of which the paragraph is 63 | 34 rows that repeat `make help` and the file headers; a paragraph that predicts a grep result | −60% (a layout tree); the rename paragraph −100% |
| data-models-lab `README.md` § Where it stands + Phase 2 | ≈180 | Retells the changelog and contradicts itself | −85%: 2 lines of Status |
| metastable-lab `README.md` § Stack → Configuration, Mitigation, Profiles, Metrics | 1,506 | Reference material in the README | −85% of the README text, moved whole to `docs/configuration.md` |
| metastable-lab `README.md` § Setup → The sweep CSV, The phase script and its report | 959 | The output-format spec of `report/` | −85% of the README text, moved to `docs/report-format.md` |
| metastable-lab `README.md` § Changelog | 819 | 9 entries of 87 to 152 words that list every flag and column | −80%: one line and a hash each |
| data-models-lab `README.md` § Changelog | 657 | 26 entries, up to 64 words; old names explained in place | −45% |
| data-models-lab `docs/README.md` § The three models compared | — | Number cells copied from the old run | −40%: keep the qualitative rows, link the numbers |
| data-models-lab `queries/RESULTS-all.md`, `docs/README.md` § The measurement protocol | — | The protocol restated twice | −100% of the restatements, citing §4f |

**Totals:** the data-models-lab README goes from 3,338 to about 1,300 words. The metastable-lab README goes from 4,743 to about 1,200, with about 2,500 moved into two docs. snowset-cost is the cleanest: its only changes are structural.

## 6. Migration

Historical records (briefs, ADR text, findings, archived results) keep their wording; only their link targets change. The counts are tracked files and the lines that reference them.

| Lab | Change | Files moved | Links touched (live / historical) |
|---|---|---|---|
| **snowset-cost** | Rename to `<topic>-lab` (O1) | 11 (the folder) | 5 files / 10 lines; plus the vault STATUS and any outside link to the GitHub path |
| | `docs/findings-session-1.md` → `docs/findings/snowset-session-1.md`, new findings index | 1 + 1 new | 2 / 0 |
| | README: Status, Working agreement (true split), If I came back, Results; Findings moves above References | 0 | 0 |
| | make: `reset` (from `clean`), `ps`; `download` runs `curl` in a container | 0 | 0 |
| **metastable-lab** | Delete 5 empty headers; Configuration and report spec move to `docs/configuration.md`, `docs/report-format.md` | 0 + 2 new | 3 `#mitigation-flags` anchors / 0 |
| | `docs/concept-map.html` → `docs/lectures/` | 1 | 2 / 0 (the PDF path is unchanged) |
| | `results-archive/` → `runs/` (O2) | 69 | 6 / 2 (ADR-001's Evidence line, as plain-text paths; `profiles/baseline-v1.mk` comment counted live) |
| | `results-archive/trigger-retries/drain-note.md` → `docs/findings/metastable-trigger-retries-drain.md`, new index (O2) | 1 + 1 new | 1 / 0 |
| | ADR-001: append References and Changelog; nothing reworded | 0 | 0 |
| | make: `down` keeps volumes, `reset` deletes them (O7); `calibrate-cache`, `lecture-pdf`; Linux fallbacks for `date -j` and `pmset` | 0 | 0 |
| **data-models-lab** | README rewritten to the template: Status, Working agreement, Results as links, true Data table, rename paragraph removed | 0 | 0 |
| | `queries/RESULTS-all.md` → `reports/RESULTS-all.md`; the two archived `RESULTS-*.md` → `reports/archive/` (O4) | 3 | ≈22 / ≈17 lines, of which 12 / 4 are Markdown links to `RESULTS-all.md`; plus the output path in `tools/lab/results_all.py` |
| | False authorship lines fixed (`README.md:27`, `queries/README.md:3, 17`) | 0 | 0 |
| | PREDICTIONS and RESULT blocks (O5) | 0 | 23 query files edited in their headers only |
| | `docs/README.md`'s protocol section → root `docs/measurement-protocol.md` | 0 + 1 new (root) | ≈4 / 0 |
| | `docker-compose.yml` → `compose.yaml` (O8) | 1 | 6 / 0 |
| | `scripts/ledger-event.sh`: timestamps in the tools container, a `make ledger-event` target | 0 | 1 / 0 |
| **root** | `docs/lab-template.md` (this audit's decided parts), `docs/measurement-protocol.md` v1; README project table's Status column cut to one line per lab | 0 + 2 new | 3 (project table) / 0 |

## 7. Options to decide

| # | Question | Options | Evidence | Recommendation | What changes if yes |
|---|---|---|---|---|---|
| O1 | Rename `snowset-cost`? | (a) `snowset-lab`; (b) `cost-lab`; (c) keep, as a named exception | §3.3 #8: 10 lines in 5 files | (a): named for its dataset, which phases 1 and 2 share | 11 files moved, 10 lines, the vault STATUS, `pyproject.toml` name |
| O2 | One home for results | (a) `reports/` for Markdown results, `runs/` for committed raw output, `results/` git-ignored scratch; (b) keep `results-archive/` as the raw-output name | §3.3 #7 | (a): one name per role, and it doesn't collide with metastable-lab's ignored `results/` | 69 files moved; data-models-lab can commit the cited `logs/protocol/` runs into `runs/` |
| O3 | Protocol scope | (a) one document with two profiles, repeated queries and open-loop load; (b) two documents | §4f: p95 of 10 runs in data-models-lab; histogram p99 in metastable-lab | (a), with existing ADR numbers left standing as historical | Future tail claims need 100 or more samples; data-models-lab's next p95 needs 100 warm runs per query (10× today's warm-run time) or a range of medians across sessions instead |
| O4 | Where data-models-lab's generated results live | (a) move to `reports/`; (b) leave in `queries/` | `reports/` is the lab's settled report home (ba4290a) | (a) | 3 moves, ≈22 live and ≈17 historical lines |
| O5 | The empty PREDICTIONS and RESULT blocks | (a) delete the empty ones, keep the two partly filled with your values; (b) keep them all, marked "not filled"; (c) fill them now | §5.2: 21 empty, 2 partly filled, 23 empty RESULTs | (a): predictions written after the results are known are not predictions | 23 query headers edited; the 2 kept blocks are renamed for what they are |
| O6 | Lecture PDF script | (a) a copy per lab; (b) one root `tools/lecture-pdf/` that each lab's `make lecture-pdf` calls | The root README says each lab is self-contained | (a): 38 lines, and the lab stays self-contained | metastable-lab gains `scripts/lecture_pdf.py` and the target |
| O7 | What `down` means | (a) `down` keeps and `reset` deletes, everywhere; (b) per lab | §2.4: metastable-lab's `down` deletes volumes | (a) | metastable-lab's `down` behavior changes; anyone who relies on it must use `reset` |
| O8 | Compose file name | (a) `compose.yaml` everywhere; (b) leave it | Compose's preferred name is `compose.yaml` | (a) | 1 move, 6 lines |
| O9 | Enforce the writing standard | (a) a `make lint-docs` grep check at the root; (b) review only | §5.1 rules 6–9 are greppable | (b) until a second lab uses the template | (a) adds a Makefile at the root, the repo's first |
| O10 | ADR section order | (a) Evidence as §5, Residual risk as §8 for new ADRs; (b) keep the current 1–7, with Evidence unnumbered | §4d | (a), from the next ADR; existing ADRs unchanged | New ADRs number differently from the three existing ones |

## References

- Michael Nygard, "Documenting Architecture Decisions", 2011. <https://cognitect.com/blog/2011/11/15/documenting-architecture-decisions>
- Docker, Compose file reference, `compose.yaml` as the preferred file name. <https://docs.docker.com/compose/intro/compose-application-model/>
- GNU Make manual, phony targets. <https://www.gnu.org/software/make/manual/html_node/Phony-Targets.html>
- Gil Tene, "How NOT to Measure Latency" (coordinated omission, which metastable-lab's open-loop k6 avoids). <https://www.infoq.com/presentations/latency-response-time/>
- `data-models-lab/docs/findings/lab-structure-audit.md`: the naming scheme reused in §4b, applied in commit ba4290a.

## Changelog

- **2026-12-26**: Decided; applied as [`lab-template.md`](lab-template.md) and [`measurement-protocol.md`](measurement-protocol.md).
- **2026-12-26**: Created at 2febcf5: invariants, inventory, gaps, the template, the writing standard, the migration and options O1–O10.
