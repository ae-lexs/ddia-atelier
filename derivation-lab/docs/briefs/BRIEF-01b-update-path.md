# Brief 01b: addendum to brief 01, the update path

1. UPDATE-PATH.md is in my Downloads folder. Copy it to
   derivation-lab/docs/UPDATE-PATH.md and link it from the README's
   "Concepts and readings".

2. Fillfactor. Build core.trips so the fillfactor is a parameter of
   `make load-history`. Default: 100. Propose one lower value from the
   measured sizes of an in-progress row and a finished row, and show me the
   arithmetic before the baseline.

3. Baseline runs, per session:
   - fillfactor 100: all three rates;
   - lower fillfactor: the middle rate only.
   RATE keeps the order of inserts and updates, so the HOT share should not
   depend on it. The three rates at fillfactor 100 test that. If the share
   does change with rate, tell me before adding runs.
   At both fillfactors, report n_tup_upd, n_tup_hot_upd, n_tup_newpage_upd,
   WAL bytes per trip end, table size, and Q3 idle. The free space may make
   updates cheaper, but it makes the table bigger to scan.
   The primary key stays the only index.

4. Create docs/predictions.md with this entry, dated 2026-12-28:
   "With the dispatcher index (WHERE dropoff_at IS NULL), close to 0% of
   trip-end updates are HOT." Written by: Alexis, after discussing the
   mechanism with Claude. Tested in brief 02.
   Before the baseline, ask me for my prediction of the HOT share with only
   the primary key, at both fillfactors. Don't suggest a value.

5. Record the load average at the start and end of every window. Propose a
   limit above which a window is invalid.

Start step 4 now: build and test the loader and replayer while the machine is
busy. Don't measure anything we'll cite. Stop when the baseline is ready to
run, and I'll pause the other session.
