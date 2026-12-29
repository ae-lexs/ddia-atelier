# Postgres is slow in the first minutes after a restart

**Date:** 2026-12-29. **Window:** `runs/session2-20261228/no-reader`, the first one after the containers were restarted. No reader was connected.

**What happened.** For about 4 minutes commits were slow and the replay fell behind, then it caught up and ran normally. In the slow part the disk served many small reads and each WAL flush took several times longer. The numbers are in [`DESIGN.md`](../../reports/DESIGN.md), under "A separate finding".

**What it isn't.** It isn't a miss of the write target, which is defined with readers on. It isn't an effect of the chosen design that the lab can show either: session 1's window without readers had only the primary key and didn't start right after a restart.

**Likely cause, not proven:** the restart emptied a cache that WAL writes depend on.

**Open:** seen once. To test it, restart and repeat the window with only the primary key, then again with the caches warm.

## References

- PostgreSQL, WAL configuration. <https://www.postgresql.org/docs/19/wal-configuration.html>

## Changelog

- **2026-12-29**: Created.
