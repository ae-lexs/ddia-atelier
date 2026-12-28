# derivation-lab

**Question:** one Postgres table is the source of truth, and several readers need it in different shapes. For a given read target and freshness budget, which derived copy earns its place: an index, a materialized view or a columnar copy? Who pays for it, and when? Companion to *Designing Data-Intensive Applications* (2nd ed.), chapter 4 (Storage and Retrieval).

**Primary source:** Manos Athanassoulis et al., "Designing Access Methods: The RUM Conjecture", *EDBT 2016*.

## Status

Six months of trips are downloaded and profiled: [`reports/PROFILE.md`](reports/PROFILE.md). The loading rules are decided (see Data). The table, the replayer and the baseline are not built yet.

## Working agreement

| Artifact | Written by |
|---|---|
| The lab's concept (data derivation) and the seconds and minutes budgets | Alexis |
| Dataset, lab shape and the three derived copies | proposed by Claude, accepted by Alexis |
| Brief 01 | Claude |
| Loading rules and measurement windows (Data, Method) | proposed by Claude, accepted by Alexis with conditions |
| Compose file, fetch and profile scripts, `PROFILE.md`, this README | Claude |

## Method

Reads follow [protocol v1](../docs/measurement-protocol.md), profile A; the replay is open loop, profile B.

- **`RATE` compresses time.** It is a multiple of real time: it raises the write rate, but not the number of trips in progress.
- **Freshness is in wall-clock seconds,** never in replayed time. For Q1, the number of events the answer is behind is reported too.
- **Deviation from profile B, windows:** every rate is measured over a window that starts at the same October timestamp, with the trips already in progress at that moment seeded first. A window lasts at least 10 wall-clock minutes, so it includes a checkpoint (`checkpoint_timeout` is 5 min).
- **Deferred cost:** autovacuum stays at its defaults, and each window reports whether it ran. `VACUUM (VERBOSE)` runs after each window, and its time and WAL are reported separately.
- **Q3 reports buffers hit and read:** the table is close to the container's memory limit and may be partly cached.
- One full replay of October checks row count and total fare against the source.

## Environment and baseline

| Resource | Value | How measured |
|---|---|---|
| CPUs | 10 | `docker info` |
| VM memory | 8,321,712,128 bytes (≈7.75 GiB) | `docker info` |
| Container limits | Postgres 3 GiB memory, no CPU limit; tools: none | `compose.yaml` |
| Engine memory | `shared_buffers` 1 GB; `work_mem` 4 MB (default) | `pg_settings` |
| WAL | `wal_level=logical`, `synchronous_commit=on`, `fsync=on`, `full_page_writes=on`, `checkpoint_timeout` 5 min, `max_wal_size` 1 GB; all but `wal_level` are defaults | `pg_settings` |
| Autovacuum | on, all defaults (`autovacuum_vacuum_scale_factor` 0.2) | `pg_settings` |
| Measured | 2026-12-28 | |

`wal_level=logical` is set before any measurement because it changes the WAL volume the baseline is measured in, and a later session reads the change stream.

| Piece | Version |
|---|---|
| Postgres | 19.0 |
| Tools image | Python 3.15.3, uv 0.14.0; `polars` 2.2.0, `psycopg` 3.3.11, locked in `tools/uv.lock` |

**Host dependencies:** none beyond Docker and `make`. No port is published.

## Run it

```sh
make up          # Postgres healthy; builds the tools image
make fetch-data  # six months of trips and the zone lookup into data/raw/ (about 400 MB)
make profile     # data/raw/ -> reports/PROFILE.md (about 1 min)
```

| Command | What it does |
|---|---|
| `make down` / `make reset` | Stop, keeping the volume / stop and delete it |
| `make ps`, `make logs`, `make psql` | Services and their health; the Postgres log; a shell in the database |
| `make lock` | Re-resolve `tools/uv.lock` |

## Data

| Dataset | Source | Terms | Status |
|---|---|---|---|
| Yellow taxi trip records, 2026-05 to 2026-10, monthly Parquet | [NYC TLC trip record data](https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page) | see below | profiled |
| Taxi zone lookup, CSV | the same page | see below | profiled |

- **Pinned:** [`ingest/sources.json`](ingest/sources.json) holds each file's URL, size, sha256 and download date. `make fetch-data` fails if a published file no longer matches, because the TLC republishes past months.
- **Terms, read on 2026-12-28:** the trip data page names no data license. It says the data was collected by technology providers, was not created by the TLC, and that the TLC "makes no representations as to the accuracy of these data". The [NYC.gov terms of use](https://www.nyc.gov/main/terms-of-use) provide the site's content "as is" and reserve all rights to the City. The files are therefore downloaded, never committed; the repo holds only counts and a few sample rows.

**Loading rules.** May to September are history, October is replayed. Rows are excluded in this order; the evidence is in [`PROFILE.md`](reports/PROFILE.md) §3 and §4.1.

| Rule | May–Sep | Oct | Total |
|---|---|---|---|
| Drop-off at or before pickup (this removes vendor 7) | 235,573 | 53,808 | 289,381 |
| Pickup outside the file's month | 114 | 34 | 148 |
| Longer than 6 h | 3,845 | 698 | 4,543 |
| Negative fare or total | 73,103 | 16,445 | 89,548 |
| Second copy: same vendor, times and zones. The row with `payment_type` 0 stays, then the lower `total_amount` | 273,392 | 129,889 | 403,281 |
| **Kept** | **18,084,926** | **4,165,220** | **22,250,146** |

- **Refunds:** only the negative row of a refunded trip is dropped, because the trip happened. Fare revenue is therefore overstated by about 0.4% (79,575 trips, $1.87M).
- **Assumption:** `passenger_count` is known when the trip starts. The TLC's dictionary doesn't say when it is entered.

## Layout

```
.
├── compose.yaml, Makefile, .env.example   # Postgres and a tools container
├── tools/          # the tools image: Dockerfile, pyproject.toml, uv.lock
├── ingest/         # fetch.py, its pinned sources.json, profile.py
├── reports/        # PROFILE.md
├── docs/briefs/    # brief 01
└── data/raw/, logs/   # downloads and scratch output (git-ignored)
```

## Results

- From July on, vendor 1 records its app-dispatched trips twice, and in one week of May it did the same with a doubled total; vendor 7 never records a duration: [`reports/PROFILE.md`](reports/PROFILE.md), §3 and §4.1.

## If I came back

- `data/raw/` is git-ignored; `make fetch-data` restores it.
- Next: brief 01 step 4, once its addendum is in `docs/briefs/`. The baseline needs a quiet machine.
- To move to other months, edit the URLs in `ingest/sources.json` and run `docker compose run --rm -e PIN=1 tools python -I ingest/fetch.py`.

## References

- Martin Kleppmann and Chris Riccomini, *Designing Data-Intensive Applications*, 2nd ed., O'Reilly, chapter 4.
- NYC TLC, trip record data: <https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page>; yellow trips data dictionary, 2026-11-05: <https://www.nyc.gov/assets/tlc/downloads/pdf/data_dictionary_trip_records_yellow.pdf>
- NYC.gov, terms of use: <https://www.nyc.gov/main/terms-of-use>
- PostgreSQL, `wal_level`: <https://www.postgresql.org/docs/current/runtime-config-wal.html>

## Changelog

- **2026-12-28**: Loading rules and measurement windows decided.
- **2026-12-28**: Created: Postgres and tools containers, six pinned months of yellow taxi trips, `PROFILE.md`.
