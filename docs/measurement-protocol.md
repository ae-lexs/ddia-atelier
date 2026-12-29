# Measurement protocol, v1

Every lab that reports a number cites this protocol by version and section, for example "protocol v1 §2", instead of restating it. A lab states only how it deviates from the protocol.

**Version:** 1, 2026-12-26.
**Scope:** results published from this date. Numbers already published in ADRs and reports (metastable-lab ADR-001, data-models-lab ADR-001 and ADR-002) predate v1 and stand as published. They are historical, and nobody re-labels them.

## 1. Rules for every profile

1. **The machine is part of the result.** Record the lab's baseline rows (README, "Environment and baseline"): CPUs, VM memory, per-container CPU and memory limits, the engine's own memory settings, the date measured and how. A changed limit is a changed system.
2. **Medians always.** Every reported latency has a median.
3. **Tails only with 100 or more samples.** A p95 or p99 from fewer samples is not reported as a tail. With 10 runs, the p95 sits between the 9th and the 10th value: report the max instead, labeled as the max.
4. **Ranges across sessions.** A number that a decision depends on is reported as the range over at least two sessions, never as one run. On a laptop, run-to-run variance can exceed the gap being measured.
   - **Explore short, confirm long.** Explore the options with windows of 2 to 3 minutes, and label their numbers exploratory. Then run the full-length windows on the chosen design only, in two sessions.
   - **What an exploratory number can decide.** It may rule an option out only when the option loses by clearly more than the variation between runs. Close options stay open, or are decided for another stated reason.
   - **An ADR's targets rest on the full-length runs.**
5. **Raw output is committed.** The runs a report or ADR cites are copied to `runs/<run-id>/` and committed. Scratch output stays in the git-ignored `results/` or `logs/`.
6. **Units are named.** Time is client wall time unless the cell says otherwise. Work is in the store's own unit (rows, documents and keys, db hits) and compared only within one store.

## 2. Profile A: repeated queries

For a fixed query run against a store: data-models-lab, snowset-lab, derivation-lab's reads.

1. **Cold, then warm.** Restart the engine's container, then run once cold and then 10 or more times warm. "Cold" means the engine's own cache is empty. The VM's page cache is not dropped, and the report says so.
2. **One uniform client harness per lab.** Time is `perf_counter` (or the equivalent) around sending the statement through the store's driver and reading every row. The connection is open before the clock starts. Writes include their commit.
3. **No instrumentation while timing.** Profiling (`EXPLAIN ANALYZE`, `explain`, `PROFILE`) is a separate run, and it is the source of the work counts.
4. **A tail needs 100 warm runs** (§1.3). The default run, 1 cold and 10 warm, reports the cold time, the warm median and the warm max.
5. **Counts are checked.** Where the same question runs in several stores, the result counts must match. A mismatch fails the run.

## 3. Profile B: open-loop load

For a service under offered load: metastable-lab, derivation-lab's replay.

1. **Open loop.** Arrivals follow a constant-arrival-rate schedule whatever the service does, so there is no coordinated omission. The schedule sizes the VU pool so that it never runs dry: a dropped iteration is a measurement error, not a result.
2. **The state is controlled.** Warm the cache until the hit ratio is stable: the last 3 rounds all lie within ±0.01 of their mean. Then wait until nothing is in flight.
3. **Windows skip transitions.** A sweep step's row covers the last 45 s of its 60 s. A phase row covers the phase's last 60 s. Time series use rows that never straddle a phase change.
4. **Quantiles come from histograms.** p50 and p99 come from native histograms over the window, never from averages. A window holds hundreds of requests per second, so §1.3 holds at the rates used. A window with fewer than 100 samples reports no tail.
5. **Validity.** A run is invalid if any of these hold:
   - any phase dropped more than 0.5% of its scheduled iterations;
   - the load generator ran more than 5 s past its schedule;
   - the stored count of original requests differs from the generator's own count by more than 0.5%;
   - the host slept during the run.

   An invalid run is kept, labeled invalid, and never cited.
6. **Ratios over absolutes.** Claims are about shapes, ratios and rankings: goodput ÷ offered, amplification, recovery time. Absolute rates belong to the machine.

## References

- Gil Tene, "How NOT to Measure Latency" (coordinated omission). <https://www.infoq.com/presentations/latency-response-time/>
- k6, constant-arrival-rate executor. <https://grafana.com/docs/k6/latest/using-k6/scenarios/executors/constant-arrival-rate/>
- Prometheus, native histograms. <https://prometheus.io/docs/specs/native_histograms/>
- PostgreSQL, `EXPLAIN`. <https://www.postgresql.org/docs/current/sql-explain.html>
- `docs/lab-structure-audit.md` §4f: the decision to share one protocol.

## Changelog

- **2026-12-29**: §1.4: short exploratory windows, what they can decide, and full-length windows in two sessions on the chosen design only. For results from this date; published results keep their wording.
- **2026-12-29**: `derivation-lab` named under both profiles; no rule changed.
- **2026-12-26**: v1. Profile A from data-models-lab's protocol, profile B from metastable-lab's phase report; 100-sample rule for tails.
