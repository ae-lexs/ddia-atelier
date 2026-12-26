# Drain after phase E: host sleep

`drain.csv` times the drain after phase E (end of E: 2026-12-12T15:07:48.6Z) to the first second with no request in flight (2026-12-12T15:19:22Z, 694 s after the end of E). `make phases` held its no-sleep assertion only until k6 exited, so the drain ran without it, and macOS put the host to sleep twice (`pmset -g log`, recorded in `host_sleeps`, Unix seconds):

| Sleep | From (after the end of E) | Duration |
|---|---|---|
| Idle Sleep | 7 s (09:07:56 local) | 3 s |
| Maintenance Sleep | 55 s (09:08:44 local) | 153 s |

While the host sleeps, the Docker VM is frozen: no request completes and no metric is written. The 694 s therefore include 156 s of frozen time. The `host_sleep_seconds_in_row` column of `drain.csv` gives each row's share; the rows at 120 s and 180 s carry the same in-flight value because no sample was written in between.

`drain.csv`, `host_sleeps` and this `summary.txt` were produced after the run, with the report and `scripts/host-sleeps.sh` added on 2026-12-12; `phases.csv` and `timeseries.csv` regenerated identically. Since then `make phases` waits for the drain inside the same `caffeinate` and records `host_sleeps` itself.
