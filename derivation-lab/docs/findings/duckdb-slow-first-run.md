# The analyst's question can be slow the first time in a new DuckDB shell

**Date:** 2026-12-29. **Status:** open, cause not known.

**What was run.** Q3 without one of its averages, as in step 7 of the [walkthrough](../WALKTHROUGH.md), on the Parquet copy it exports (18,166,267 trips, 437 MB). DuckDB 2.0.1's own shell, in a new container each time, with its default settings. Postgres was stopped during Claude's four shells. These are single runs with DuckDB's `.timer`, not measured windows, and their raw output isn't in `runs/`.

**What happened.** In four new shells, the first run took 11.6 to 22.7 s. In the three where the question was repeated, the later runs took 0.1 to 1.0 s.

| Shell | Run | Time you wait (`real`), s | DuckDB's own work (`user`), s | Operating system (`sys`), s | Share of CPU time in the operating system |
|---|---|---|---|---|---|
| Claude, 1 | first | 11.643 | 0.950 | 88.074 | 99% |
| Claude, 2 | first | 13.893 | 1.083 | 104.708 | 99% |
| | second | 1.040 | 1.018 | 7.045 | 87% |
| | third | 0.153 | 0.831 | 0.314 | 27% |
| | fourth | 0.105 | 0.733 | 0.085 | 10% |
| Claude, 3 | first | 22.701 | 1.218 | 192.336 | 99% |
| | second | 0.295 | 1.137 | 0.957 | 46% |
| | third | 0.215 | 0.911 | 0.536 | 37% |
| | fourth | 0.194 | 0.868 | 0.361 | 29% |
| Claude, 4 | first | 16.303 | 1.259 | 99.682 | 99% |
| | second | 0.614 | 1.151 | 1.263 | 52% |
| | third | 0.278 | 1.016 | 0.167 | 14% |
| | fourth | 0.400 | 1.085 | 0.617 | 36% |
| Alexis | first, a few minutes after the export | 0.325 | 0.859 | 1.790 | 68% |

`user` and `sys` add up every core, so they can be larger than the time you wait. DuckDB's own work is about the same in every run, 0.7 to 1.3 s. The extra time is in the operating system.

**It doesn't always happen.** Alexis's first run was fast. What was different isn't known.

**What it means for [ADR-001](../../adr/ADR-001-serve-the-dashboard-from-a-view.md).** The decision doesn't change: Q3 stays on the table. But the ADR names DuckDB as where Q3 goes if a trigger fires, and all four slow first runs missed the analyst's 5 s target. That target is judged by the median, which can hide a slow first run. So measure first runs before moving Q3 to DuckDB. These runs aren't directly comparable to the ADR's Parquet windows, which kept DuckDB to 3 threads.

**Perhaps related, not tested:** Postgres was also slow [in the first minutes after a restart](postgres-slow-after-restart.md). The two may or may not share a cause.

## References

- DuckDB, command-line client. <https://duckdb.org/docs/stable/clients/cli/overview>

## Changelog

- **2026-12-29**: Created.
