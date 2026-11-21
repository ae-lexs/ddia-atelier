# snowset-cost — Findings, Session 1

## Papers behind this experiment
- **Vuppalapati et al., "Building An Elastic Query Engine on Disaggregated Storage" (NSDI 2020).**
  The primary source. It introduces the Snowset dataset and defines every concept used here:
  persistent vs. intermediate data, the write-through cache, virtual warehouses and T-shirt sizes,
  and the over-provisioning problem (avg. CPU ~51%, memory ~19%). Without this paper the
  columns in Snowset cannot be interpreted correctly.
  https://usenix.org/conference/nsdi20/presentation/vuppalapati
- **McSherry, Isard, Murray, "Scalability! But at what COST?" (HotOS 2015).**
  The question being tested: when does adding machines actually pay off versus one well-written thread?
- **Tigani, "Big Data Is Dead" (2023).**
  The claim being tested: most queries touch a small working set that fits on one machine.
  Read critically: the author sells a single-node product (MotherDuck), and his evidence comes from BigQuery customers.

## Setup
- Dataset: Snowset (Snowflake, Feb 2018): 69,182,074 queries, 2,000 Parquet files, 11 GB.
- Machine: DuckDB 1.5.6 in Docker, 10 threads, ~6.1 GiB memory limit.
- Path: `data/snowset-main.parquet/*.parquet`

## Definitions
- `read_bytes` = `persistentReadBytesS3 + persistentReadBytesCache` (customer tables only; intermediate data excluded).
- `write_bytes` = `persistentWriteBytesS3` only. The cache is write-through, so every write also lands in the cache; adding both would double count.
- **Big query** = `read_bytes` > 100 GB.

## Q1. What share of queries are big?
Hypothesis: ~1%.
```sql
SELECT
  count(*) AS total_queries,
  count_if(persistentReadBytesS3 + persistentReadBytesCache > 100 * 1e9) AS big_queries,
  100.0 * big_queries / total_queries AS pct_big
FROM 'data/snowset-main.parquet/*.parquet';
```
| total_queries | big_queries | pct_big |
|---|---|---|
| 69,182,074 | 116,517 | 0.168 |

**Result: 0.17%**, about 1 query in 600. The guess was six times too high.

## Q2. What share of all bytes read do big queries account for?
Hypothesis: ~10%.
```sql
WITH q AS (
  SELECT persistentReadBytesS3 + persistentReadBytesCache AS read_bytes
  FROM 'data/snowset-main.parquet/*.parquet'
)
SELECT
  sum(read_bytes) AS total_bytes,
  sum(read_bytes) FILTER (WHERE read_bytes > 100 * 1e9) AS big_bytes,
  100.0 * big_bytes / total_bytes AS pct_bytes_big
FROM q;
```
| total_bytes | big_bytes | pct_bytes_big |
|---|---|---|
| 98,305,381,154,229,931 | 62,391,869,846,990,083 | 63.47 |

**Result: 63.5%** (~62 of ~98 PB). 0.17% of queries do almost two thirds of the work.

## Q3. Big queries: reports (read-only) or pipelines (read-write)?
Hypothesis: mostly read-write.
```sql
WITH q AS (
  SELECT
    persistentReadBytesS3 + persistentReadBytesCache AS read_bytes,
    persistentWriteBytesS3 AS write_bytes
  FROM 'data/snowset-main.parquet/*.parquet'
)
SELECT
  CASE WHEN write_bytes = 0 THEN 'read-only' ELSE 'read-write' END AS category,
  count(*) AS queries,
  100.0 * sum(read_bytes) / sum(sum(read_bytes)) OVER () AS pct_of_big_bytes
FROM q
WHERE read_bytes > 100 * 1e9
GROUP BY category;
```
| category | queries | pct_of_big_bytes |
|---|---|---|
| read-only | 52,386 | 32.2 |
| read-write | 64,131 | 67.8 |

**Result: hypothesis confirmed.** Caveat: read-write does not strictly mean ETL; a query that reads a lot and writes a small summary also counts.

## Q4. When do big queries run? (hour of `createdTime`, likely UTC)
```sql
WITH q AS (
  SELECT
    hour(createdTime) AS hr,
    persistentReadBytesS3 + persistentReadBytesCache AS read_bytes,
    persistentWriteBytesS3 AS write_bytes
  FROM 'data/snowset-main.parquet/*.parquet'
)
SELECT hr,
  count_if(write_bytes = 0) AS read_only,
  count_if(write_bytes > 0) AS read_write
FROM q
WHERE read_bytes > 100 * 1e9
GROUP BY hr ORDER BY hr;
```
| hr | read_only | read_write | | hr | read_only | read_write |
|---|---|---|---|---|---|---|
| 0 | 2,346 | 2,999 | | 12 | 1,833 | 2,883 |
| 1 | 1,999 | 2,502 | | 13 | 2,431 | 2,554 |
| 2 | 1,870 | 2,534 | | 14 | 2,299 | 3,530 |
| 3 | 1,485 | 1,810 | | 15 | 1,984 | 3,072 |
| 4 | 1,431 | 2,122 | | 16 | 2,801 | 3,191 |
| 5 | 1,587 | 1,987 | | 17 | 2,961 | 2,643 |
| 6 | 1,473 | 2,653 | | 18 | 3,330 | 2,429 |
| 7 | 1,288 | 2,173 | | 19 | 2,888 | 2,776 |
| 8 | 1,541 | 2,551 | | 20 | 3,221 | 2,891 |
| 9 | 1,803 | 3,328 | | 21 | 3,175 | 2,393 |
| 10 | 1,466 | 3,752 | | 22 | 2,616 | 2,377 |
| 11 | 1,679 | 2,692 | | 23 | 2,879 | 2,289 |

**Result:** read-only follows the (US) working day, ~2.5× swing. Read-write is flat, with spikes at 10 and 14 UTC (likely scheduled jobs). Matches Figure 2 of the Snowflake paper. The earlier idea of "a big cluster at night for ETL" was **wrong**.

## Q5. Which warehouse sizes did customers use? (all queries)
Hypothesis: mostly 4–8 nodes.
```sql
WITH q AS (
  SELECT warehouseSize,
    persistentReadBytesS3 + persistentReadBytesCache AS read_bytes,
    persistentWriteBytesS3 AS write_bytes
  FROM 'data/snowset-main.parquet/*.parquet'
)
SELECT warehouseSize,
  count_if(read_bytes > 0 AND write_bytes = 0) AS read_only,
  count_if(read_bytes = 0 AND write_bytes > 0) AS write_only,
  count_if(read_bytes > 0 AND write_bytes > 0) AS read_write
FROM q GROUP BY warehouseSize ORDER BY warehouseSize;
```
| size | read_only | write_only | read_write |
|---|---|---|---|
| 1 | 5,316,194 | 2,642,589 | 17,726,402 |
| 2 | 3,118,770 | 2,867,192 | 9,083,918 |
| 4 | 2,095,461 | 836,696 | 4,514,345 |
| 8 | 2,303,706 | 1,218,906 | 4,675,429 |
| 16 | 5,541,250 | 1,408,410 | 3,269,232 |
| 32 | 486,515 | 35,599 | 264,890 |
| 64 | 105,314 | 104,127 | 274,912 |
| 128 | 5,128 | 280 | 5,868 |

**Result: hypothesis wrong.** Sizes double (node counts). ~38% of queries ran on 1-node warehouses, ~60% on 1–2. Most small work is read-write. Unexplained spike: 5.5M read-only queries on 16 nodes.

## Q6. Where did big queries run, and how long did they take?
```sql
WITH q AS (
  SELECT warehouseSize, execTime,
    persistentReadBytesS3 + persistentReadBytesCache AS read_bytes,
    persistentWriteBytesS3 AS write_bytes
  FROM 'data/snowset-main.parquet/*.parquet'
)
SELECT warehouseSize,
  count_if(write_bytes = 0) AS big_read_only,
  count_if(write_bytes > 0) AS big_read_write,
  round(median(execTime) / 1000, 1) AS median_exec_s
FROM q WHERE read_bytes > 100 * 1e9
GROUP BY warehouseSize ORDER BY warehouseSize;
```
| size | big_read_only | big_read_write | median_exec_s | ≈ node-seconds (size × time) |
|---|---|---|---|---|
| 1 | 547 | 746 | 2,642.6 | 2,643 |
| 2 | 5,215 | 2,553 | 922.4 | 1,845 |
| 4 | 5,983 | 8,619 | 458.0 | 1,832 |
| 8 | 16,178 | 20,414 | 270.6 | 2,165 |
| 16 | 8,624 | 16,721 | 100.1 | 1,602 |
| 32 | 12,959 | 9,243 | 88.6 | 2,835 |
| 64 | 219 | 4,119 | 140.9 | 9,018 |
| 128 | 2,661 | 1,716 | 99.0 | 12,672 |

**Result:** big queries cluster at 8–32 nodes. Cost (node-seconds, roughly what Snowflake bills) is about flat from 1 to 16 nodes, then rises 4–8× with no speed gain: **the COST knee, in Snowflake's own billing.**
Caveats: different queries at each size, so this is a correlation, not a scaling curve. Assumes `execTime` is in milliseconds.

## Reasoning and interpretation
*(Drafted with Claude from the session discussion; revise where I disagree.)*

1. **Tigani and Snowflake are both right, about different units.** Counted by queries, almost everything fits on one machine (99.83%). Counted by bytes, most of the work is a tiny tail of huge queries (63.5%). Any sizing argument must say which unit it uses.
2. **The tail is mostly pipelines, and pipelines are steady.** Read-write dominates the big bytes and runs flat across the day. Read-only follows people and is bursty. So ETL is predictable baseload, and analytics is where elasticity pays off.
3. **Over-provisioning is not about picking big warehouses.** Most queries ran on 1–2 nodes. The waste in the paper comes from idle time between queries, not from oversized choices.
4. **Scaling has a knee.** Up to ~16 nodes, doubling nodes roughly halves time, so cost stays flat. Past that, you pay more for nothing. This is McSherry's point, measured in dollars instead of cores.
5. **Who pays (political economy).** Size for the tail, and everyone pays for idle nodes. Size for the typical query, and the cost lands on whoever waits for the big jobs. If those are ETL, the delay spreads to every dashboard downstream.

## Design decisions
- Separate analytics and ETL warehouses. Reason: performance isolation. (Permissions don't depend on warehouses in Snowflake; all of a customer's warehouses share the same tables.)
- ETL gets fixed sizes: a **4-node** warehouse for small loads and a **16-node** warehouse for heavy jobs.
- Route ETL jobs by each pipeline's **historical bytes read**. A query's size can't be predicted from its SQL text (the cardinality problem the Snowflake paper describes), but scheduled jobs repeat.
- Analytics gets an elastic warehouse that scales with the working day.

## Open questions
- Why 4 nodes for small ETL rather than 1–2? Needs the concurrency argument, or data on concurrent loads.
- Size the analytics warehouse.
- Explain the 16-node read-only spike.
- Read/write ratio of big read-write queries (true ETL vs. heavy summaries).
- Phase 2: run the same analysis on Spark (Databricks Free Edition) for the actual COST comparison.
