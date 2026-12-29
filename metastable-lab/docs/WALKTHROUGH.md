# Walk through the lab: a failure that outlives its cause

Build the queue that causes the failure, watch it hurt, then bound it. After that, read the lab's own runs to see what retries do to the same system. About 30 minutes, plus image downloads the first time.

Your own bursts are not measured results: they show the mechanism, and their times change from run to run. The numbers in the text are from [`runs/`](../runs/) and [ADR-001](../adr/ADR-001-overload-protection.md).

**What it resets, before you start:**

- `make seed` drops and recreates the `items` table and empties the cache.
- `make up` starts Prometheus, which deletes metrics older than 15 days, its default. If you have runs whose raw metrics you still need, export them first. The committed CSVs in `runs/` are not affected.

```mermaid
flowchart LR
    C["Clients<br/>give up after 250 ms"] --> S["Service"]
    S -- "hit: about 80%" --> V[("Cache<br/>Valkey")]
    S -- "miss" --> Q["Queue for a connection<br/>no limit"]
    Q --> P["5 connections"] --> DB[("Postgres<br/>about 43 ms per query")]
    DB -. "fills the cache" .-> V
```

## 0. Start it

From `metastable-lab/`:

```sh
make up
make seed
```

`make up` slows the database by 40 ms on purpose, so that five connections are easy to fill. Grafana is at <http://127.0.0.1:3000/d/metastable-lab>; leave it open.

## 1. A hit, a miss and a capacity

Ask for the same item three times:

```sh
for i in 1 2 3; do
  docker compose run --rm -T curl -s -o /dev/null -w '%{http_code} %{time_total}\n' http://service:8080/item/5000
done
```

**Look for** the first answer, a miss, taking many times longer than the next two.

Only misses use the database, so its capacity depends on how many there are:

```
capacity = connections ÷ (time per query × share of misses)
         = 5 ÷ (0.04325 s × 0.2076) ≈ 557 requests per second
```

Fill the cache to see that share, in 3 to 4 minutes:

```sh
make warm
```

**Look for** the hit ratio settling near 0.80. The cache is deliberately too small to hold everything.
**Who pays:** nobody yet. But the cache is now hiding most of the load from a database that couldn't carry it. If the hit ratio falls to 0, the same formula gives about 116 requests per second.

## 2. See the queue

Send 60 requests at once, for 60 different items, and sort them by time. Run it twice, so that the second time they are all in the cache:

```sh
burst() {
  docker compose run --rm -T curl -s -Z --parallel-immediate --parallel-max 60 -o /dev/null \
    -w '%{http_code} %{time_total}\n' 'http://service:8080/item/[1001-1060]' | sort -k2 -n
}
burst
burst
```

Now empty the cache, which is the lab's trigger, and send the same burst:

```sh
make flush-cache
burst
```

**Look for** a staircase: five requests finish, then the next five. The code is `200` on every line, and most took longer than 250 ms.
**Who pays:** the clients at the back. They would have given up already, yet the database did their work anyway. Nothing on the server calls this an error.

## 3. Add retries, by reading the lab's runs

A client that gives up and asks again adds more work to the same queue. In the lab, 400 requests per second met one cache flush twice: once with clients that never retry, once with clients that try up to 3 times.

```mermaid
flowchart LR
    F["Cache flushed<br/>once"] --> M["Misses queue"]
    M --> W["Waits pass 250 ms"]
    W --> R["Clients retry"]
    R --> M
```

```sh
grep -A5 '^phase  ' runs/trigger-control/summary.txt | awk '{print $1,$2,$3,$7,$8,$10,$11,$13}' | column -t
grep -A5 '^phase  ' runs/trigger-retries/summary.txt | awk '{print $1,$2,$3,$7,$8,$10,$11,$13}' | column -t
```

`goodput_ratio` is the share of requests answered in time. Phase B is before the flush and C after it. D and E cut the load to 280 and 150 requests per second.

**Look for** phases D and E in the second table. At 280 requests per second the system was healthy in phase A and is broken in phase D: same load, different state. That is a **metastable failure**. The trigger is long gone, and the retries and the queue keep each other going.
**Who pays:** every user, then the operator. Cutting the load to about a quarter of capacity wasn't enough to recover.

## 4. Bound the queue

If more than a few requests are waiting, the last ones can't be answered in time, so reject them at once. How many can wait?

```
waiters = queries per second × time a client can still spare
        = 116 × (0.250 − 0.045) ≈ 23
```

Turn it on, flush, and send the same burst:

```sh
LOAD_SHEDDING=true make service
make flush-cache
burst
```

**Look for** the two codes: about 28 requests fit (5 running and 23 waiting), so expect roughly 23 to 28 answers of `200`. The rest are `503`, and the slowest answer comes much sooner than in step 2.

Send the burst again, without a flush:

```sh
burst
```

**Look for** more `200`s than before. Every request that was let in finished and filled the cache, so the next wave has fewer misses. That is why a bounded queue recovers, and why it recovers fast.
**Who pays:** the clients that got a `503`. They pay at once and visibly, so that the others get an answer.

## 5. Compare the fixes

```sh
sed 's/,,/,-,/g' runs/compare-session4.csv | cut -d, -f1-7 | column -s, -t
```

**Look for** `recovery_C_s`, the seconds until 99% of requests were answered in time again (`-` means never while the load stayed at 400), and `peak_inflight`, the requests stuck in the service at once.

| Fix | What it does | Who pays |
|---|---|---|
| `fix-deadline` | Drops a request once its client has gone | Everyone, briefly: dropped misses don't refill the cache |
| `fix-retry` | Clients retry less, and wait first | The single client. The queue still has no limit, so it doesn't recover at full load |
| `fix-shed` | Bounds the queue | The rejected clients |
| `fix-all` | All three | The same; no faster than shedding alone, but it covers more kinds of failure |

The bound counts requests, but the promise is a time. If queries get slower, 23 waiters is too many, and nothing warns you ([ADR-001](../adr/ADR-001-overload-protection.md), section 7).

## 6. Optional: cause the failure yourself

**Untested here:** this is one of the lab's measured runs, so it wasn't repeated for this page. It takes about 16 minutes of load, plus the warm-up before it and up to 10 minutes for the queue to empty. On a laptop, keep the lid open.

```sh
make service
make phases RUN_ID=my-retries CLIENT_RETRIES=3
```

Watch goodput and in-flight requests in Grafana, then add `LOAD_SHEDDING=true` and a new `RUN_ID` to the second command. Results go to `results/`, which git ignores.

## 7. Put everything back

```sh
make service
make down
```

The first command turns shedding off; the second stops the stack and keeps its data. `make reset` would also delete the table and **every metric Prometheus holds**.

## References

- Lexiang Huang et al. "Metastable Failures in the Wild." *OSDI '22*. <https://www.usenix.org/conference/osdi22/presentation/huang-lexiang>
- Betsy Beyer et al. (eds.). *Site Reliability Engineering*, ch. 22, "Addressing Cascading Failures." <https://sre.google/sre-book/addressing-cascading-failures/>
- Prometheus, storage and its default retention. <https://prometheus.io/docs/prometheus/latest/storage/>
- curl, parallel transfers. <https://curl.se/docs/manpage.html>

## Changelog

- **2026-12-29**: Created. Every step except 6 run from a fresh clone.
