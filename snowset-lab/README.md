# snowset-lab

**Question:** do the COST argument (McSherry et al., 2015) and "Big Data Is Dead" (Tigani, 2023) hold on Snowflake's Snowset trace, about 70 million queries over 14 days in February 2018? Companion to *Designing Data-Intensive Applications* (2nd ed.), chapter 1.

**Primary source:** Vuppalapati et al., "Building An Elastic Query Engine on Disaggregated Storage", *NSDI '20*, which introduces the dataset.

## Start here

**In short:** a public record of 69 million real database queries, read on one machine. You'll see how few of them read a lot of data, and where adding machines stops paying.

| I want to… | Go to | Needs |
|---|---|---|
| Understand it by doing | **[Walkthrough](docs/WALKTHROUGH.md)** | 20 to 30 minutes, after an 8.2 GB download |
| Check the numbers | [Session 1 findings](docs/findings/snowset-session-1.md) | nothing |
| Run the experiments | [Run it](#run-it) | Docker, 19 GB of disk |

## Status

Phase 1 (DuckDB, single node): session 1 answered six questions ([findings](docs/findings/snowset-session-1.md)). Phase 2, the same analysis on Spark (Databricks Free Edition), has not started.

## Concepts and readings

The three papers behind the experiment, and the column definitions used (`read_bytes`, `write_bytes`, "big query"), are at the top of the [session 1 findings](docs/findings/snowset-session-1.md#papers-behind-this-experiment).

## Method

Every query reads the Parquet files directly with DuckDB, in one container, and is run once. No runtimes are reported yet. Phase 2's runtime comparison will follow [protocol v1](../docs/measurement-protocol.md), profile A.

## Environment and baseline

The single machine of the COST comparison is the Docker Desktop VM, not the Mac. Docker caps what containers can use, and DuckDB sizes itself to that cap.

| Resource | Value | How measured |
|---|---|---|
| CPUs | 10 | `docker info` → `NCPU`; `nproc` in the container |
| VM memory | 8,126,672 kB (≈7.75 GiB) | `/proc/meminfo` in the container |
| Container limits | none: the container gets the whole VM | `compose.yaml` |
| DuckDB `threads` | 10 (default: all cores) | `current_setting('threads')` |
| DuckDB `memory_limit` | 6.1 GiB (default: 80% of RAM) | `current_setting('memory_limit')` |
| DuckDB spill | `.tmp/` in the bind-mounted lab folder, capped at 90% of free disk | `current_setting('temp_directory')`, `current_setting('max_temp_directory_size')` |
| Measured | 2026-11-21, DuckDB 1.5.6 | |

A query that spills writes to the host through the bind mount, which is slower than disk inside the VM. Its runtime has to say so.

| Piece | Version |
|---|---|
| Base image | `ghcr.io/astral-sh/uv:0.9.5-python3.12-bookworm-slim` |
| DuckDB, Python and CLI | 1.5.6 each, kept in lockstep: `DUCKDB_VERSION` in the `Dockerfile`, then `make add PKG=duckdb==<version>` |
| JupyterLab | 4.3.0 |
| pandas, matplotlib | 2.2.3, 3.9.2 |
| curl (download only) | `curlimages/curl:8.17.0` |

**Host dependencies:** none beyond Docker and `make`.

## Run it

From an empty checkout, run the first four commands in order.

| Command | What it does |
|---|---|
| `make fetch-data` | Download the Snowset archive into `data/` (8.2 GB); resumable, so re-run it if interrupted |
| `make extract` | Unpack it into `data/snowset-main.parquet/` (once) |
| `make sql [FILE=sql/q.sql]` | The DuckDB CLI, or run one file |
| `make up` | JupyterLab at <http://127.0.0.1:8888/lab> |
| `make build`, `make restart` | Rebuild the image after changing dependencies; stop and start JupyterLab |
| `make down` / `make reset` | Stop / also delete the image and the `.tmp/` spill; `data/` is kept by both |
| `make ps`, `make logs` | The container and its logs |
| `make shell`, `make python`, `make run SCRIPT=…` | A shell, a REPL, a script |
| `make add PKG=name==ver`, `make remove PKG=name`, `make lock` | Change dependencies; never `pip install` in the container |

## Working agreement

Agreed at the start (2026-11-21): Claude does the setup and plumbing; Alexis writes the analysis queries and draws the conclusions. What happened:

| Artifact | Written by |
|---|---|
| Docker workspace, Makefile, uv lock, DuckDB pin, the baseline measurement | Claude (f18902c, a7d056e) |
| Q1–Q6 hypotheses and queries, in the session 1 findings | not recorded |
| The findings' "Reasoning and interpretation" | drafted with Claude from the session discussion (as labeled there) |
| The findings' "Design decisions" and "Open questions" | not recorded |
| The walkthrough | Claude |

## Data

| File | Size | Status |
|---|---|---|
| `snowset-main.parquet.tar.gz` | 8,202,394,513 bytes | downloaded and extracted: one row per query, 2,000 Parquet files |
| `ts-explosion.parquet.tar.gz` | 3,002,710,180 bytes | not downloaded: one row per (timestamp, active query) |

Source and license: [Snowset](https://github.com/resource-disaggregation/snowset), Apache-2.0. Its [`download.md`](https://github.com/resource-disaggregation/snowset/blob/master/download.md) lists the links and its [`schema.md`](https://github.com/resource-disaggregation/snowset/blob/master/schema.md) the columns. `data/` is in neither the image (`.dockerignore`) nor git (`.gitignore`); the container sees it through the bind mount.

## Layout

```
.
├── Dockerfile, compose.yaml, Makefile   # uv + Python 3.12 + DuckDB CLI; /work is this folder
├── pyproject.toml, uv.lock              # pinned dependencies
├── docs/                                # WALKTHROUGH.md; findings/, one file each, indexed in README.md
├── sql/, notebooks/                     # empty so far: session 1's queries are in its findings
└── data/                                # the Snowset archive and its Parquet files (git-ignored)
```

Paths inside the container are relative to `/work`, so `data/…` names the same files from the CLI, from Python and on the host.

## Results

- Big queries (over 100 GB read) are a small share of all queries but read most of the bytes ([Q1, Q2](docs/findings/snowset-session-1.md#q1-what-share-of-queries-are-big)).
- Big queries are mostly read-write; read-write load is flat across the day, read-only load follows the working day ([Q3, Q4](docs/findings/snowset-session-1.md#q3-big-queries-reports-read-only-or-pipelines-read-write)).
- Most queries ran on 1- or 2-node warehouses ([Q5](docs/findings/snowset-session-1.md#q5-which-warehouse-sizes-did-customers-use-all-queries)).
- Node-seconds per big query stay about flat up to 16 nodes, then rise with no speed gain ([Q6](docs/findings/snowset-session-1.md#q6-where-did-big-queries-run-and-how-long-did-they-take)).

## Findings

[`docs/findings/README.md`](docs/findings/README.md).

## If I came back

- `data/` is local only (about 19 GB with the archive). `make fetch-data && make extract` rebuilds it.
- The next questions are the open list at the end of the [session 1 findings](docs/findings/snowset-session-1.md#open-questions).
- Write new queries as files in `sql/` and run them with `make sql FILE=…`, so the findings link to code instead of copying it.
- A runtime that spilled to `.tmp/` is not comparable with one that didn't.

## References

### Readings

- Midhul Vuppalapati et al. "Building An Elastic Query Engine on Disaggregated Storage." *NSDI '20*, pp. 449–462. <https://www.usenix.org/conference/nsdi20/presentation/vuppalapati>
- Frank McSherry, Michael Isard, Derek G. Murray. "Scalability! But at what COST?" *HotOS XV*, 2015. <https://www.usenix.org/conference/hotos15/workshop-program/presentation/mcsherry>
- Jordan Tigani. "Big Data Is Dead." MotherDuck blog, 2023. <https://motherduck.com/blog/big-data-is-dead/>
- Benjamin H. Sigelman et al. "Dapper, a Large-Scale Distributed Systems Tracing Infrastructure." Google Technical Report, 2010. <https://research.google/pubs/dapper-a-large-scale-distributed-systems-tracing-infrastructure/>
- Alexandre Verbitski et al. "Amazon Aurora: Design Considerations for High Throughput Cloud-Native Relational Databases." *SIGMOD '17*. <https://doi.org/10.1145/3035918.3056101>
- Martin Fowler. "Datensparsamkeit." 2013. <https://martinfowler.com/bliki/Datensparsamkeit.html>

### Other sources

- Snowset dataset (Apache-2.0): <https://github.com/resource-disaggregation/snowset>
- DuckDB, reading Parquet files: <https://duckdb.org/docs/stable/data/parquet/overview>
- DuckDB CLI: <https://duckdb.org/docs/stable/clients/cli/overview>
- uv in Docker: <https://docs.astral.sh/uv/guides/integration/docker/>

## Changelog

- **2026-12-29**: "Start here" at the top; working agreement below "Run it"; `make download` is now `make fetch-data`.
- **2026-12-29**: `docs/WALKTHROUGH.md`.
- **2026-12-29**: Readings separated from other sources, three added; "Run it" as one table.
- **2026-12-26**: Renamed from `snowset-cost`; README to the lab template; findings in `docs/findings/`; `reset`, `ps`, containerized download.
- **2026-11-21**: Session 1 findings, Q1–Q6 (3696c46).
- **2026-11-21**: Measured single-machine baseline; DuckDB spill folder git-ignored (a7d056e).
- **2026-11-21**: Docker workspace: uv, DuckDB 1.5.6 (Python and CLI), JupyterLab (f18902c).
