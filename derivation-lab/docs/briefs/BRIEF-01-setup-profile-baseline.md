# Brief 01: DDIA chapter 4 lab, setup, profile and baseline

## Context

This opens the chapter 4 lab (Storage and Retrieval) in `ae-lexs/ddia-atelier`.

**Question:** one Postgres table is the source of truth, and several readers need it in different shapes. For a given read target and freshness budget, which derived copy earns its place: an index, a materialized view or a columnar copy? Who pays for it, and when?

This session builds the source of truth, the write load, and a baseline **with no derived copy**. Every later cost is measured as a difference from that baseline, so the baseline is the deliverable.

Read `docs/lab-template.md` and `docs/measurement-protocol.md` (v1) first. This brief states only what they don't.

## Concepts the lab tests

| Concept | From | Measured as |
|---|---|---|
| Overhead has three axes: read, write, space. A derived copy adds a fourth, freshness | Athanassoulis et al., RUM (2016); freshness is this lab's addition | p95 or median read time, WAL bytes per trip, bytes on disk, staleness in seconds |
| The columns you index decide what an update costs | Suzuki, *The Internals of PostgreSQL* (HOT, vacuum) | HOT update ratio, WAL bytes per update, dead tuples |
| Deferred work comes back as maintenance | Dong et al., RocksDB (FAST 2021) | view refresh time; Parquet file count and size before and after compaction |
| Layout and execution engine are separate gains | Abadi et al. (SIGMOD 2008) | the same query on Postgres, on DuckDB over Postgres rows, and on DuckDB over Parquet |
| Add or remove one part at a time | Harizopoulos et al. (SIGMOD 2008) | the marginal cost of each derived copy against the baseline |

This session measures only the baseline side of these.

## Where

- New folder `derivation-lab/`, following the template. Commits go straight to `main`, prefixed `derivation-lab:`.
- Docker only, driven by `make`.

## Scope

### 1. Environment

- `compose.yaml` with **Postgres** and a **tools** container (Python, uv, locked). Use the Postgres version, 3 GiB memory limit and `shared_buffers=1GB` from `data-models-lab`, so the labs stay comparable.
- Set `wal_level=logical` now. A later session reads the change stream, and switching it on then would change the WAL volume the baseline is measured in.
- Keep `synchronous_commit=on` and autovacuum at its defaults. Record both in the README baseline.
- No MongoDB, Kafka, Debezium, Spark or RocksDB.

### 2. Data

- NYC TLC **yellow taxi** trip records, monthly Parquet: `https://d37ci6vzurychx.cloudfront.net/trip-data/yellow_tripdata_YYYY-MM.parquet`
- Zone lookup: `https://d37ci6vzurychx.cloudfront.net/misc/taxi_zone_lookup.csv`
- Source page: <https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page>
- Fetch the 6 most recent published months. Record URL, date, size and checksum per file. Check the page for its terms of use and state them in the README.

### 3. Profile → `reports/PROFILE.md`

Numbers and samples only, no recommendations.

- Per file: rows, bytes, schema. List schema differences between months.
- Per column: type, null rate, distinct count, range.
- Rows that can't be replayed as they are: drop-off at or before pickup, pickup outside the file's month, very long trips (give the distribution before choosing a cutoff), missing zones, negative fares, exact duplicates. Count each.
- Whether any column or combination identifies a trip.
- Trips started per second in real time: median, p95 and max by minute. Trips in progress at once: median and max.
- For each column, whether it can be known when the trip **starts** or only when it **ends**.

**Stop here.** Show me the profile, your proposed `core.trips` columns, the rows you would exclude with their counts, and how many months fit as history on this machine. Wait for my decisions before step 4.

### 4. Source of truth and replayer

- `core.trips`: one row per trip, a surrogate key, the primary key as the **only** index, default fillfactor. A `written_at` column holds the wall-clock time of the last write.
- `make load-history` bulk-loads the older months as finished trips.
- `make replay RATE=…` replays the newest month as live traffic:
  - a trip starts: one `INSERT` with only the fields known at pickup;
  - a trip ends: one `UPDATE` with drop-off, distance, fare and payment;
  - one commit per event;
  - open loop (protocol v1 §3.1): events are sent on schedule whether or not Postgres keeps up. Report the lag behind schedule, and never drop events silently.
- `RATE` is a multiple of real time. It exists to raise the write load. Freshness and latency are always in wall-clock seconds, never in replayed time.
- `make reset-replay` returns the table to its state after `load-history`, so every run starts from the same place.

### 5. Baseline

Three queries in `queries/`, each with the reader it serves:

| Query | Reader | Freshness budget |
|---|---|---|
| Q1: trips in progress now, by pickup zone | dispatcher | seconds |
| Q2: trips, revenue and average duration by pickup hour and zone, last 30 replayed days | operations dashboard | minutes |
| Q3: an aggregate over the full history, filtered on fields nobody would index | analyst | 1 hour (minutes until 2026-12-28) |

Measure with no derived copy in place:

- **Write side**, at 3 or more rates, up to the first one Postgres can't sustain: commit latency for inserts and updates separately, WAL bytes per trip, full-page images, HOT update ratio, dead tuples, table and index size.
- **Read side**, idle and then during a replay at a rate Postgres sustains: Q1 to Q3 under profile A. Run 100 warm runs wherever a p95 is reported.
- `EXPLAIN (ANALYZE, BUFFERS)` in a separate run.
- Two sessions, reported as a range (protocol v1 §1.4).

Results go to `reports/BASELINE.md`, with raw output in `runs/<run-id>/`. If profile B's windows or validity rules don't suit the replayer, state the deviation in the README.

### 6. README and root index

Fill the template's required sections. Working agreement so far:

| Artifact | Written by |
|---|---|
| The lab's concept (data derivation) and the seconds, minutes and 1-hour budgets | Alexis |
| Dataset, lab shape and the three derived copies | proposed by Claude, accepted by Alexis |
| This brief | Claude |

Add the lab to the root README's table.

## Candidate decisions

These are my starting points, not conclusions. If the profile or a measurement contradicts one, revise it and say so.

- Yellow taxi rather than the larger for-hire (HVFHV) files.
- 5 months of history plus 1 replayed month.
- One `core.trips` table, not separate start and end event tables.

## Done when

- From a clean clone, `make up fetch-data profile` reproduces `PROFILE.md`; after my decisions, `make load-history` and the baseline targets reproduce `BASELINE.md`.
- After a full replay, `core.trips` matches the source on row count and total fare, less the agreed exclusions.
- Two replays at the same rate end with the same row count and total fare.
- `BASELINE.md` names the highest rate Postgres sustained and which of Q1 to Q3 miss their target, once I have set the targets.

**Stop again after the baseline.** I set the numeric read targets and freshness budgets, and write my predictions, before any derived copy is built.

## Out of scope

- Any secondary index, materialized view, Parquet copy, DuckDB query or replication slot. Those are brief 02. An unread slot would also make Postgres retain WAL without limit.
- Tuning Postgres to improve the baseline.
- Dashboards, a web UI, cloud services, exactly-once processing and late events.
- Filling in predictions or decisions on my behalf.
