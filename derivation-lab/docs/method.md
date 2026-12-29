# How the lab measures

What differs from, or adds to, [protocol v1](../../docs/measurement-protocol.md). Reads follow its profile A; the replay is open loop, profile B.

## The replay

- **`RATE` compresses time.** It is a multiple of real time: it raises the write rate, but not the number of trips in progress.
- **Offered load follows the city's day.** A window at `RATE=1000` covers 7 replayed days, so its write rate rises and falls 7 times.
- **One statement per commit,** over a fixed number of connections (`WORKERS`, 4 in every window). A trip's `INSERT` and `UPDATE` use the same connection, in order. The highest sustained rate describes this setup, not Postgres's own limit.
- **Late events are sent late, never dropped,** and the lag is reported. **Sustained** means the last event finished within 5 s of its schedule and the median lag in the last minute was at most 1 s.
- **Every replay is checked:** rows, finished trips and total fare must equal the source's. One full replay of October does the same for the month.

## Windows

- **Deviation from profile B:** every rate is measured over a window that starts at the same October timestamp, with the trips already in progress at that moment seeded first. A window lasts at least 10 wall-clock minutes, so it includes a checkpoint (`checkpoint_timeout` is 5 min). A report says so when it uses a shorter, exploratory one.
- **Quiet machine:** a window is invalid if any of these hold:
  - the 1-minute load at its start is over 2 in the Docker VM or over 4 on the host;
  - anything but the lab used more than 0.5 cores of the VM on average;
  - another container was running;
  - the host slept.
- **The load is checked after the replayer has prepared its events,** just before the clock starts. Until 2026-12-28 it was checked before; the preparation raised it, and two windows are invalid for it. The load at the end is recorded, but includes the window's own work.
- **Commits are as durable as Docker Desktop's virtual disk,** so commit latency compares windows, not machines ([`OPTIONS.md`](../reports/OPTIONS.md), section 7).

## The table

- **History is loaded with `COPY … FREEZE`,** so `VACUUM` skips its pages. Otherwise it would list the few free bytes at the end of each history page, and October's inserts would go there instead of to new pages.
- **Fillfactor 47 applies to live trips only.** The table is altered after the history is loaded at 100 and before seeding, so the history keeps its size. A lower fillfactor also makes Postgres prune a page earlier, not only leave room on it; the comparison measures the two together.
- **Inserted rows trigger autovacuum here,** not dead rows or analyze. The insert threshold scales with the part of the table that isn't frozen, so a few thousand new trips are enough. Each window records the scores (`pg_stat_autovacuum_scores`).
- **Deferred cost** is autovacuum's work during the window plus a manual `VACUUM (VERBOSE)` after it: time and WAL for both, and their sum. Autovacuum stays at its defaults.
- **WAL per statement** comes from `pg_stat_statements`, commit records excluded; WAL per trip counts everything written during the window.

## The readers

- **Freshness is in wall-clock seconds,** never in replayed time. For Q1, the number of events the answer is behind is reported too.
- **Staleness on the screen** is an answer's age on arrival plus the time until the next question. The paced reader asked Q1 every 5 s until session 2, and every 2 s in it; Q2 every 30 s and Q3 every 5 min.
- **Q3 reports buffers hit and read:** the table is close to the container's memory limit and may be partly cached.
- **DuckDB uses 3 threads,** as many processes as a Postgres scan gets here.

## Comparing the dashboard's options

- **"More efficient", for its two copies** (Claude's definition, written on 2026-12-28 before the windows): fewer CPU-seconds, server and client together, to keep the copy up to date for 10 minutes and answer the dashboard's 20 reads. For the Parquet copy that includes the index its export needs. If the ranges overlap, neither is more efficient. Commit times, WAL and bytes held are reported beside it, not mixed in.
- **The Parquet copy's index is BRIN on `written_at`.** Three candidates were compared in short windows that aren't results; BRIN relies on new row versions landing near each other in the table.

  | Index for the export | Size | WAL per trip end |
  |---|---|---|
  | None: the dispatcher index alone | – | 340 B |
  | BRIN on `written_at` | 0.1 MB | 365 B |
  | B-tree, trips finished since the copy was built | 2 MB | 424 B |
  | B-tree, all finished trips | 128 MB | 424 B |

- **Two indexes or the view** (proposed by Claude, accepted by Alexis; written on 2026-12-28 before the windows): two indexes and no copy if Q2's median is at most 1 s and commit p95 at most 0.99 ms. It is too close to call if either is within 10% of its limit, or if Q2's median in the window and idle fall on different sides of 1 s.
- **More `work_mem` for the dashboard** (proposed by Claude, accepted by Alexis on 2026-12-28): no copy if Q2's median is at most 0.9 s, idle and in a 3-minute window, and commit p95 is within its limit.

## References

- [Protocol v1](../../docs/measurement-protocol.md).
- PostgreSQL: [`COPY … FREEZE`](https://www.postgresql.org/docs/current/sql-copy.html), [`fillfactor`](https://www.postgresql.org/docs/current/sql-createtable.html), [`pg_stat_statements`](https://www.postgresql.org/docs/current/pgstatstatements.html), [table statistics](https://www.postgresql.org/docs/current/monitoring-stats.html)

## Changelog

- **2026-12-29**: The two rules' authorship corrected: proposed by Claude, accepted by Alexis.
- **2026-12-29**: Moved here from the README's Method.
