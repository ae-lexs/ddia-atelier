# ADR-001: Bound the database queue with load shedding as the primary overload protection

- **Status:** Accepted (lab decision, metastable-lab, DDIA Chapter 2)
- **Date:** 2026-12-20
- **Evidence:** `runs/` runs `trigger-control`, `trigger-retries`, `fix-deadline`, `fix-retry`, `fix-shed`, `fix-all`; comparison in `runs/compare-session4.csv`
- **Inputs from Session 2:** one uncached query ≈ 43.25 ms and miss ratio 0.2076, from the knee-v1 report (measured, not stored in `runs/`).
- **Environment:** one laptop, Docker Compose, service capped at 2 CPUs. Absolute numbers are specific to this machine; the claims are about shapes, ratios and rankings.

## 1. Decision

Protect the service against overload by **bounding the queue in front of the database pool** and rejecting cache misses beyond that bound with an immediate `503`:

- `LOAD_SHEDDING=true`, `MAX_DB_WAITERS = pool throughput × wait budget = 116 req/s × (0.250 s − 0.045 s) ≈ 23`.
- The bound applies only to misses. Cache hits never wait for the pool and are never shed.
- Keep two secondary layers on: **deadline propagation** on the server and a **retry budget with exponential backoff and full jitter** on the client. They don't make recovery faster once the queue is bounded, but they cover failure modes the bound doesn't (section 7).

## 2. Problem

The service is a read-through cache (Valkey) in front of Postgres with a pool of 5 connections and about 43 ms per query. Its capacity is set by the pool, not the CPU:

```
capacity = pool ÷ (query time × miss ratio) = 5 ÷ (0.04325 s × 0.2076) ≈ 557 req/s
```

At 400 req/s (about 72% utilisation) the system is healthy: goodput ÷ offered = 1.00, client p99 below 200 ms. It is also **vulnerable**. A single cache flush (`FLUSHALL`) with clients that retry immediately up to 3 times produced a **metastable failure**:

- Goodput ÷ offered stayed at 0.78–0.80 for the rest of the run: through phase C (400 req/s), D (cut to 280) and E (cut to 150, 27% of capacity).
- Up to 66,885 requests were in flight, with a pool wait p99 of 430 s.
- After the clients stopped, the server spent another ~540 s (694 s wall clock, including host sleep) finishing the 62,682 requests still in flight, 62,745 late completions that no one was waiting for. In total, 141,778 requests completed after their client had given up.

Against an SLO of 99% of requests answered within 250 ms, the SLI (goodput ÷ offered) over phase C was 0.7372: a **burn rate of 26.3**, which would spend a 30-day error budget in about 27 hours.

The same flush without retries recovered in 90 s. The trigger was identical in both runs. What differed was the **sustaining effect**: an unbounded FIFO queue in front of the pool, fed by retries.

## 3. Theoretical grounding

**Failure theory: metastability.** The model comes from Bronson et al. (HotOS 2021), extended with field evidence by Huang et al., "Metastable Failures in the Wild" (OSDI 2022): a system is *stable*, *vulnerable* or *metastable*, and a metastable failure is one sustained by a feedback loop after its trigger is removed. In this lab the loop has four steps:

1. Misses queue for the pool.
2. Waits pass the 250 ms client timeout.
3. Clients retry (amplification 1.40 attempts per request).
4. Retries miss again, because a key is cached only when its query finishes, and that query is minutes back in the queue.

The loop stays closed while demand on the pool exceeds capacity:

```
demand = attempts/s × miss ratio
phase C: 562.53 × 0.43 ≈ 242 q/s  > 116  → backlog grows
phase D: 392.90 × 0.43 ≈ 169 q/s  > 116  → backlog grows
phase E: 216.98 × 0.46 ≈ 100 q/s  < 116  → backlog drains, at ~16 req/s
```

Getting out needed far less load than getting in. That is **hysteresis**: the same 280 req/s was healthy in phase A and broken in phase D.

**Queueing theory: Little's Law.** L = λW turns a queue length into a waiting time. A bound of 23 waiters on a pool serving 116 req/s caps the wait at 23 ÷ 116 ≈ 0.2 s, inside the client timeout. So **every miss the pool accepts can still be answered in time**, and every answered miss refills the cache. The bound removes step 2 of the loop by construction.

**Why bounding the queue beats dropping expired work.** Both drop work. Shedding decides *before* the wait, so the pool's time goes only to queries that will be useful. Deadline propagation decides *after* the wait, so the wait is already spent, and the dropped misses never refill the cache.

## 4. Genealogy

- **Huang et al., "Metastable Failures in the Wild" (OSDI 2022)** — the primary source of this lab. It studies 22 metastable failures from 11 organisations and finds that at least 4 of 15 major AWS outages in a decade were metastable. Its vocabulary is used throughout this ADR: trigger, sustaining effect, vulnerable state, and work amplification such as retries. The lab deliberately reproduces a pattern the paper documents repeatedly: a trigger that lowers capacity (here, a cache flush) sustained by retries.
- **Bronson, Aghayev, Charapko and Zhu, "Metastable Failures in Distributed Systems" (HotOS 2021)** — the paper that named the class and gave the stable, vulnerable and metastable states that section 3 applies.
- **Erlang's loss systems (1917).** Telephone exchanges reject calls when all trunks are busy, rather than queueing them indefinitely. Load shedding at a full pool is the same "blocked calls cleared" discipline applied to connections.
- **Little (1961).** The law used to size the bound, and to predict the 540 s drain (62,682 ÷ 116).
- **Nagle (RFC 896, 1984) and Jacobson (1988).** "Congestion collapse": networks where retransmissions of delayed packets fill the links so that useful throughput falls towards zero while utilisation stays at 100%. The lab's phase D is the same shape, with database connections instead of links. Jacobson's response, exponential backoff on the sender, is the ancestor of the client-side layer kept here.
- **Nichols and Jacobson, CoDel (2012).** Controlling a queue by the *time* packets spend in it, not its length. This is the alternative bound noted in residual risk.
- **Brooker, "Exponential Backoff and Jitter" (AWS Architecture Blog, 2015).** The full-jitter formula used in the retry layer.
- **Google SRE book, chapters 21 and 22 (2016).** Client-side throttling, load shedding and cascading failures as operational practice.
- **Volpert, "Bluesky's Lossy Timelines" (2025).** The same decision made in product design rather than during an incident: deliberately drop some work (timeline writes for extreme fan-out) to protect latency for everyone else.

## 5. Trade-offs: who pays

| Choice | Who pays | How |
|---|---|---|
| **Load shedding (chosen)** | The rejected client | A fast `503` instead of a slow maybe. Near capacity it sheds a little even when healthy: one 15 s row in `fix-shed` fell below 0.99 with 8 sheds/s. |
| Deadline propagation | Every user, briefly | Dropped misses don't refill the cache, so recovery is slower for everyone (105 s against 30 s). |
| Retry budget + backoff | The individual client | A request that would have succeeded on an immediate retry now waits or fails (27,929 retries denied in phase C). |
| No protection | The database and its operator | Minutes of work for nobody, and a backlog that outlives the clients. 141,778 late completions. |

The decision concentrates the cost on a few requests, made visible and immediate, rather than spreading it over everyone as latency that times out anyway. That is a deliberate redistribution: the client that gets a `503` pays so that the system stays available to the rest. The operator also takes on a new burden: keeping `MAX_DB_WAITERS` consistent with the query time and the client timeout (section 7).

## 6. Alternatives considered

Same phase script and trigger in every run; 3 attempts per request except in the control.

| Run | Goodput ÷ offered (C / D / E) | Recovery in C | Peak in flight | Late completions | Drain after E |
|---|---|---|---|---|---|
| trigger-control (no retries) | 1.00 / 1.00 / 1.00 | 90 s | 996 | 7,698 | 1 s |
| trigger-retries (no fix) | 0.80 / 0.80 / 0.78 | never | 66,885 | 141,778 | ~540 s awake |
| fix-deadline | 1.00 / 1.00 / 1.00 | 105 s | 142 | 9,734 | 1 s |
| fix-retry | 0.79 / 1.00 / 1.00 | never | 3,222 | 44,706 | 1 s |
| **fix-shed** | **1.00 / 1.00 / 1.00** | **30 s** | **29** | **49** | **1 s** |
| fix-all | 1.00 / 1.00 / 1.00 | 30 s | 29 | 54 | 1 s |

Measured against the same SLO, phase C of **fix-shed** had an SLI of 0.9936, a **burn rate of 0.64**: below 1, so the flush and its 30 s recovery fit inside the error budget. trigger-retries burned at 26.3. (Burn rate = (1 − SLI) ÷ (1 − SLO), computed over the whole of phase C from the raw k6 series.)

- **Turn retries off.** Recovers (90 s), but only by giving up retries entirely, and it was still three times slower than shedding. Rejected as the primary protection: retries are legitimate client behaviour that the server can't control.
- **Deadline propagation alone.** Works and removes the backlog (peak 142, drain 1 s), but is the slowest of the working fixes, because dropped misses starve the cache refill: hit ratio 0.38 after 15 s against 0.51 with shedding. Kept as a secondary layer.
- **Retry budget with backoff alone.** Does not stop the failure. Amplification falls, but the queue is still unbounded (about 3,000 in flight), and the hit ratio stalls at 0.72–0.74. It recovered only after the load was cut to 280. It did lower the escape threshold, from below 150 to 280. Kept as a secondary layer.
- **All three.** As fast as shedding alone (30 s), and sheds 41% less (1,312 against 2,219 in phase C), because backoff stops `503`s from being retried at once. This is the configuration adopted: shedding as the mechanism, the other two as defence in depth.

## 7. Residual risk

1. **The bound is a count, but the guarantee is a time.** 23 waiters equals 0.2 s only while queries take ~43 ms. If queries slow to 100 ms, the same 23 waiters mean ~0.46 s of waiting, past the timeout, and the protection silently stops working. Mitigation to evaluate: bound by queue *time* (CoDel-style: reject when the head of the queue has waited longer than the budget).
2. **The bound has to follow the deadline.** A client timeout cut to 100 ms requires about 6 waiters (116 × 0.055 s). The cap is coupled to a client setting the server doesn't own.
3. **Cheap retry storms.** Without backoff, every `503` is retried at once. Shedding makes each retry cheap, but doesn't remove it. The secondary retry layer covers this; a client without it still amplifies.
4. **Duplicate misses are not coalesced.** Concurrent misses for the same hot key each run their own query. A plausible explanation for shedding beating the no-retries control is that a short queue holds fewer duplicates, but that is untested (measure distinct keys queried per second). Request coalescing (`singleflight`) would address it directly.
5. **The lab has one clean cause; real failures don't.** Cook's "How Complex Systems Fail" argues that complex systems run in a partly broken state all the time, that failures need several contributing causes, and that attributing a failure to a single root cause is a hindsight bias. This lab had one trigger, one sustaining effect and no operator. In production the same bound would meet cases it has not been tested against: a slow query and a flush at once, a deploy during the failure, or an operator restart that empties the caches again, the kind of well-meant action the metastability paper reports as a recurring trigger. Cook's point that change introduces new forms of failure applies to this decision itself: a mis-set `MAX_DB_WAITERS` sheds healthy traffic.
6. **The tail was measured but not treated.** Hedged requests (Dean and Barroso) were out of scope because they need a fan-out service. With fan-out, a per-shard p99 becomes the common case for users, and this decision says nothing about it.
7. **Lab limits.** A single laptop, a client-side budget kept per k6 VU rather than globally, a 40 ms latency injected by Toxiproxy rather than real database work, and recovery times measured to the nearest 15 s.

## References

- Lexiang Huang et al., "Metastable Failures in the Wild", *OSDI '22*. <https://www.usenix.org/conference/osdi22/presentation/huang-lexiang>
- Nathan Bronson, Abutalib Aghayev, Aleksey Charapko, Timothy Zhu, "Metastable Failures in Distributed Systems", *HotOS '21*. DOI [10.1145/3458336.3465286](https://doi.org/10.1145/3458336.3465286)
- A. K. Erlang, "Solution of some problems in the theory of probabilities of significance in automatic telephone exchanges", *Elektroteknikeren* 13, 1917.
- John D. C. Little, "A Proof for the Queuing Formula: L = λW", *Operations Research* 9(3), 1961. DOI [10.1287/opre.9.3.383](https://doi.org/10.1287/opre.9.3.383)
- John Nagle, RFC 896, "Congestion Control in IP/TCP Internetworks", 1984. <https://www.rfc-editor.org/rfc/rfc896>
- Van Jacobson, "Congestion Avoidance and Control", *SIGCOMM '88*. DOI [10.1145/52324.52356](https://doi.org/10.1145/52324.52356)
- Kathleen Nichols, Van Jacobson, "Controlling Queue Delay", *ACM Queue* 10(5), 2012. <https://queue.acm.org/detail.cfm?id=2209336>
- Marc Brooker, "Exponential Backoff And Jitter", AWS Architecture Blog, 2015. <https://aws.amazon.com/blogs/architecture/exponential-backoff-and-jitter/>
- Betsy Beyer et al. (eds.), *Site Reliability Engineering*, O'Reilly, 2016: Ch. 21 "Handling Overload" <https://sre.google/sre-book/handling-overload/>; Ch. 22 "Addressing Cascading Failures" <https://sre.google/sre-book/addressing-cascading-failures/>
- Jaz (Jake Volpert), "When Imperfect Systems are Good, Actually: Bluesky's Lossy Timelines", 2025. <https://jazco.dev/2025/02/19/imperfection/>
- Richard I. Cook, "How Complex Systems Fail", 1998. <https://how.complexsystems.fail/>
- Jeffrey Dean, Luiz André Barroso, "The Tail at Scale", *Communications of the ACM* 56(2), 2013. DOI [10.1145/2408776.2408794](https://doi.org/10.1145/2408776.2408794)

## Changelog

- **2026-12-26**: References and Changelog sections added; evidence paths now `runs/` (was `results-archive/`). Decision text unchanged.
- **2026-12-20**: Accepted (ddcdf26); exact shed totals, capacity 116, input sources (74c8da5); metastability papers cited first (8dba676).
