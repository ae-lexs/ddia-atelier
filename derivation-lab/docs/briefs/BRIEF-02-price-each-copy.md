# Brief 02: price each derived copy

## Context

The baseline shows that readers sharing Postgres with live traffic hurt the writes: with a non-stop reader, median commits went from 0.19 to 0.60 ms, p95 from 0.49 to 3.19 ms, and a third of the scheduled events were not sent in the window (`reports/READER.md`).

**Question:** for each reader, what is the cheapest change that meets its target without pushing the writes past theirs?

Doing nothing is a valid answer. So is limiting the reader.

## Targets

| | Answer within | Can be stale by |
|---|---|---|
| Q1, dispatcher | 100 ms | 5 seconds |
| Q2, operations dashboard | 1 second | 5 minutes |
| Q3, analyst | 5 seconds | 1 hour |

**Writes, with readers on:** the replay stays on schedule, and p95 commit time is at most twice its no-reader value.

The write target and the analyst's 1 hour are confirmed: proposed by Claude, accepted by Alexis on 2026-12-28. The other values are Claude's proposals, used as working targets; I review them at the stop after Part A. Record that split in the README's working agreement. Start Part A without waiting for me.

Response times are medians, or p95 where there are 100 or more runs.

## Part A: before adding a copy

All windows: RATE 2000, fillfactor 100, 10 minutes, same rules as the baseline.

1. **Paced reader.** The non-stop reader is a worst case. Build one that asks at a plausible pace: Q1 every 5 s, Q2 every 30 s, Q3 every 5 min. It is the reader for every window below. Run it with no copies.
2. **Limit the reader.** The same, with parallel query turned off for the reader's connection only. The reader waits longer and nothing has to be kept in sync.
3. **Dispatcher index.** `(pickup_zone) WHERE dropoff_at IS NULL`. Report the HOT share against my prediction (close to 0%). Then a 2-minute run at fillfactor 47, for its HOT share and WAL per trip end only.

**Stop.** Show me the results and say which targets are still missed. If none are, say so: Part B may not be needed for protection, only for learning.

## Part B: copies for the dashboard and the analyst

4. **Materialized view for Q2**, refreshed on a schedule that keeps it inside 5 minutes. Report what each refresh costs the writers, and how that cost grows with history.
5. **Parquet copy, queried with DuckDB**, for Q2 and Q3.
   - Export only **finished** trips, in batches, by `written_at`. A finished trip never changes again, so the files are append-only and need no merging of versions.
   - `written_at` is set before the commit, so a slow commit can land behind the export's position and be skipped. Show whether this happens, and prevent it.
   - After each window, reconcile row count and total fare against Postgres.
   - Run it at two intervals, 1 and 5 minutes. Report file count and size, and what merging small files costs.
   - Say how Q2 and Q3 differ from the Postgres answers, if in-progress trips are counted there.
   - Run one query of each on DuckDB over the Postgres rows, to separate the gain from the file layout and the gain from the engine.
6. **The chosen design under stress.** Run the option you would recommend with the non-stop reader, against the window in `reports/READER.md`.

**Stop.** I decide, and then we write the ADR.

## What to report for each option

One table, one row per option, each value next to the baseline's:

| Question | Measured as |
|---|---|
| How does it stay in sync? | inside the write, on a schedule, or not needed |
| Who pays? | commit median and p95, events on schedule, WAL per trip end, CPU-seconds per query and per refresh or export |
| How stale does it get? | worst and median staleness in the window |
| What does it cost to hold? | bytes on disk |
| How long to rebuild? | seconds, from the source alone |
| If an update is lost, who notices? | what detects it, and what repairs it |

## Limits to state in the report

- **Everything shares one laptop.** The likely cause of the slowdown is CPU and memory traffic, so moving a reader to another container doesn't isolate the writers. CPU-seconds per query shows how much a copy reduces the work. The benefit of separate hardware is not measured here, so don't claim it.
- **Flushes here take 0.043 ms.** Check what a flush means on this Docker setup and whether it reaches the disk. If it doesn't, or if you can't tell, mark the slowdown ratios as specific to this machine.

## Candidate decisions

Revise these if the evidence contradicts them, and say so.

- No read replica. Its benefit is separate hardware, which this machine can't show, and the query does the same work there. The ADR covers it as an alternative.
- No change stream or Debezium. Exporting finished trips meets the budgets with less to run. Chapter 12 covers the rest.
- Don't investigate why Q1 has two speeds. It misses its target at both, and the index removes the scan. If the index doesn't fix it, investigate then.

## Baseline session 2

Run it on another day, only for the numbers the ADR will cite: the no-reader window, the paced reader, and the chosen design. Until then, mark every number as one session.

## Out of scope

Spark, Kafka, cloud services, dashboards, tuning Postgres beyond item 2, and filling in decisions or predictions on my behalf.
