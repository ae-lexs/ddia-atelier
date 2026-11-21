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

**Resource note:** Docker Desktop on this machine gives containers 10 CPUs and about 7.75 GiB of RAM. DuckDB streams Parquet and can spill to disk, so the dataset does not need to fit in memory, but this limit is the single-node hardware the COST comparison runs on. Record it alongside any runtime you measure.

## Data

| File | Size | Status |
|---|---|---|
| `snowset-main.parquet.tar.gz` | 8,202,394,513 bytes (8.2 GB) | main dataset: one row per query |
| `ts-explosion.parquet.tar.gz` | 3,002,710,180 bytes (3.0 GB) | not downloaded; one row per (timestamp, active query) |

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

- **2026-11-21**: Initial scaffold. Docker-only workspace with uv, DuckDB 1.5.6 (Python + CLI) and JupyterLab. Started the main Snowset Parquet download.
