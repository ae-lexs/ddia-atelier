# snowset-cost

**Goal:** test the COST argument (McSherry 2015) and Tigani's "Big Data Is Dead" on Snowflake's Snowset dataset (~70M queries, 14 days, Feb 2018).

**Dataset repo:** <https://github.com/resource-disaggregation/snowset>

## Setup rules

- Everything runs in Docker; install nothing on the host.
- Use DuckDB (Python) reading the Parquet files directly.

## Phases

**Phase 1: DuckDB, single node**
- Load Snowset, inspect the schema, document the columns.
- Hypothesis to test: ~1% of queries read more than 100 GB of persistent data each.

**Phase 2 (later):** the same analysis with Spark on Databricks Free Edition, comparing cost and runtime.

## Working agreement

Claude does the setup and plumbing. Claude does **not** write the analysis queries or draw conclusions; I write those myself.

---

## Environment

| Piece | Version | Notes |
|---|---|---|
| Base image | `ghcr.io/astral-sh/uv:0.9.5-python3.12-bookworm-slim` | uv + Python 3.12 |
| DuckDB (Python) | 1.5.6 | from `pyproject.toml` / `uv.lock` |
| DuckDB CLI | 1.5.6 | official Linux binary, pinned in the `Dockerfile` |
| JupyterLab | 4.3.0 | |
| pandas, matplotlib | 2.2.3, 3.9.2 | for turning results into DataFrames and plots |

The Python package and the CLI are pinned to the same DuckDB version. When you upgrade one, upgrade the other: `DUCKDB_VERSION` in the `Dockerfile`, then `make add PKG=duckdb==<version>`.

Python dependencies are managed with [uv](https://docs.astral.sh/uv/). Never use `pip install` inside the container; use `make add` / `make remove`, which update `pyproject.toml` and `uv.lock` and rebuild the image.

### The single machine (COST baseline)

The "single machine" is the Docker Desktop VM, not the Mac. Docker Desktop caps the CPUs and RAM that containers can use, and DuckDB sizes itself to that cap. These are the measured values every Phase 1 runtime is relative to:

| Resource | Value | How it was measured |
|---|---|---|
| CPUs | 10 | `docker info` → `NCPU`; `nproc` in the container |
| RAM (VM) | 8,126,672 kB (≈7.75 GiB) | `/proc/meminfo` in the container |
| DuckDB `threads` | 10 | `current_setting('threads')` (default = all cores) |
| DuckDB `memory_limit` | 6.1 GiB | `current_setting('memory_limit')` (default = 80% of RAM) |
| DuckDB spill directory | `.tmp` → `/work/.tmp` → `snowset-cost/.tmp/` on the host | `current_setting('temp_directory')` |
| Spill size cap | 90% of available disk | `current_setting('max_temp_directory_size')` |

Measured 2026-11-21 with DuckDB 1.5.6. Re-measure if you change Docker Desktop's resource settings, and record the values next to any runtime.

When a query needs more than `memory_limit`, DuckDB spills to the temp directory instead of failing. Here the spill lands on the host through the bind mount, which is slower than disk inside the VM, so a query that spills has to say so when its runtime is reported. `.tmp/` is git-ignored.

## Data

| File | Size | Status |
|---|---|---|
| `snowset-main.parquet.tar.gz` | 8,202,394,513 bytes (8.2 GB) | main dataset: one row per query |
| `ts-explosion.parquet.tar.gz` | 3,002,710,180 bytes (3.0 GB) | not downloaded; one row per (timestamp, active query) |

The data stays out of the image and out of git. `.dockerignore` excludes `data/` and the `Dockerfile` copies only `pyproject.toml` and `uv.lock`. The container sees the dataset through the bind mount (`.:/work`), and `.gitignore` excludes `data/`.

The download links are listed in the dataset repo's [`download.md`](https://github.com/resource-disaggregation/snowset/blob/master/download.md), and the column descriptions in [`schema.md`](https://github.com/resource-disaggregation/snowset/blob/master/schema.md). Everything under `data/` is git-ignored.

```bash
make download   # resumable; re-run it if it is interrupted
make extract    # unpack the .tar.gz into data/ (once)
```

## Commands

| Command | What it does |
|---|---|
| `make sql` | Open the DuckDB CLI (in-memory) |
| `make sql FILE=sql/q.sql` | Run a SQL file with the CLI |
| `make up` / `make down` | Start / stop JupyterLab at <http://127.0.0.1:8888/lab> |
| `make shell` | Open a bash shell in the container |
| `make python` | Open a Python REPL |
| `make run SCRIPT=path.py` | Run a Python script |
| `make download` / `make extract` | Fetch and unpack the dataset |
| `make add PKG=name==ver` / `make remove PKG=name` | Change Python dependencies |
| `make lock` / `make build` / `make clean` | Re-lock / rebuild / remove the image |

Run `make` with no arguments to list them all.

## Layout

```
.
├── Dockerfile       # uv + Python 3.12 + DuckDB CLI; installs from uv.lock
├── compose.yaml     # mounts this folder at /work; JupyterLab on 127.0.0.1:8888
├── Makefile
├── pyproject.toml   # direct dependencies, pinned
├── uv.lock          # full resolved dependency tree (commit it)
├── sql/             # .sql files for the CLI
├── notebooks/       # Jupyter notebooks
└── data/            # Snowset archive + extracted Parquet (git-ignored)
```

Paths inside the container are relative to `/work`, which is this folder. For example, `data/…` refers to the same files from the CLI, from Python and on the host.

## References

- Frank McSherry, Michael Isard, Derek G. Murray. "Scalability! But at what COST?" *HotOS XV*, 2015. <https://www.usenix.org/conference/hotos15/workshop-program/presentation/mcsherry>
- Jordan Tigani. "Big Data Is Dead." MotherDuck blog, 2023. <https://motherduck.com/blog/big-data-is-dead/>
- Midhul Vuppalapati et al. "Building An Elastic Query Engine on Disaggregated Storage." *NSDI '20*, pp. 449–462. <https://www.usenix.org/conference/nsdi20/presentation/vuppalapati>
- Snowset dataset (Apache-2.0): <https://github.com/resource-disaggregation/snowset>
- DuckDB, reading Parquet files: <https://duckdb.org/docs/stable/data/parquet/overview>
- DuckDB CLI: <https://duckdb.org/docs/stable/clients/cli/overview>
- uv in Docker: <https://docs.astral.sh/uv/guides/integration/docker/>

## Changelog

- **2026-11-21**: Recorded the measured single-machine baseline (CPUs, RAM, DuckDB threads, memory limit, spill directory). Git-ignored DuckDB's `.tmp/` spill folder. Documented how the data is kept out of the image and git.
- **2026-11-21**: Initial scaffold. Docker-only workspace with uv, DuckDB 1.5.6 (Python + CLI) and JupyterLab. Started the main Snowset Parquet download.

## Findings
- [Session 1: query skew, workload types, warehouse sizing](docs/findings-session-1.md)
