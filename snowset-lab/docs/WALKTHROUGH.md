# Walk through the lab: who needs a big machine?

Rebuild the lab's argument yourself, one query at a time: almost every query fits on one machine, most of the bytes don't, and past a certain size more machines only cost more. About 20 to 30 minutes once the data is unpacked. Each query took under 10 seconds.

Nothing here is a measured result. The numbers in the text are from the [session 1 findings](findings/snowset-session-1.md).

**What it changes:** nothing is deleted. Every step after the setup only reads. `make extract` writes `data/snowset-main.parquet/` again if it is already there.

```mermaid
flowchart LR
    D["Snowset<br/>one row per query, 2018"] --> Q1["1. Count queries,<br/>then count bytes"]
    Q1 --> Q2["2. Who runs<br/>the big ones, and when"]
    Q2 --> Q3["3. What more nodes<br/>buy, and cost"]
    Q3 --> Q4["4. Who pays"]
```

## 0. Get the data

From `snowset-lab/`:

```sh
make fetch-data
make extract
make sql
```

- `make fetch-data` downloads 8.2 GB, and can be run again if it stops. **Untested here:** the archive was already on the machine.
- `make extract` unpacks 2,000 files, 11 GB. It can take more than half an hour. **Partly tested:** it was stopped after its first files, and the rest of this page ran on files unpacked earlier.
- `make sql` builds the image the first time and opens DuckDB, a database that reads the files directly. Nothing is loaded.

In DuckDB:

```sql
.timer on
CREATE VIEW q AS
SELECT warehouseSize AS nodes, execTime / 1000 AS exec_s, hour(createdTime) AS hr,
       persistentReadBytesS3 + persistentReadBytesCache AS read_bytes,
       persistentWriteBytesS3 AS write_bytes
FROM 'data/snowset-main.parquet/*.parquet';
```

The view stores nothing and lives until you leave. A **node** is one machine; a **warehouse** is the group of nodes a customer rents to run queries. `read_bytes` counts customer tables only, from remote storage or from the cache.

## 1. Count queries, then count bytes

A big query here reads more than 100 GB.

```sql
SELECT read_bytes > 100e9 AS big, count(*) AS queries,
       round(100.0 * count(*) / sum(count(*)) OVER (), 2) AS pct_of_queries,
       round(100.0 * sum(read_bytes) / sum(sum(read_bytes)) OVER (), 1) AS pct_of_bytes
FROM q GROUP BY big ORDER BY big;
```

**Look for** the two percentages on the `true` row: 0.17% of the queries read 63.5% of the bytes. "Big Data Is Dead" is right if you count queries, and wrong if you count bytes.

The 100 GB line was a choice. Move it, and see whether the argument depends on it:

```sql
SELECT cutoff_gb,
       round(100.0 * count(*) FILTER (WHERE read_bytes > cutoff_gb * 1e9) / count(*), 2) AS pct_of_queries,
       round(100.0 * sum(read_bytes) FILTER (WHERE read_bytes > cutoff_gb * 1e9) / sum(read_bytes), 1) AS pct_of_bytes
FROM q, (VALUES (10), (100), (1000)) AS t(cutoff_gb)
GROUP BY cutoff_gb ORDER BY cutoff_gb;
```

**Who pays:** size the system for the few, and everyone pays for idle machines. Size it for the many, and whoever waits for the big jobs pays.

## 2. Who runs the big queries, and when

A query that writes nothing is probably a person or a report. One that also writes is probably a pipeline, though not always.

```sql
SELECT hr, count(*) FILTER (WHERE write_bytes = 0) AS read_only,
       count(*) FILTER (WHERE write_bytes > 0) AS read_write
FROM q WHERE read_bytes > 100e9 GROUP BY hr ORDER BY hr;
```

**Look for** the quietest and busiest hour in each column. Read-only work swings about 2.5 times over the day, most likely with the US working day (the hours are probably UTC). Read-write work is flatter, with spikes at 10 and 14 that look like scheduled jobs.

**Who pays:** if both share a warehouse, the people reading reports wait for the pipelines. Separate warehouses cost more machines and buy isolation.

## 3. What more nodes buy, and cost

Snowflake bills roughly by node-seconds: nodes multiplied by time. If doubling the nodes halves the time, the bill stays flat and the extra speed is free.

```sql
SELECT nodes, count(*) AS big_queries, round(median(exec_s), 1) AS median_s,
       round(nodes * median(exec_s)) AS node_seconds
FROM q WHERE read_bytes > 100e9 GROUP BY nodes ORDER BY nodes;
```

**Look for** where `median_s` stops falling and `node_seconds` starts to climb. Up to 16 nodes the bill is about flat. At 64 and 128 it is several times higher, and the answer isn't faster.

```mermaid
flowchart LR
    A["1 to 16 nodes<br/>faster, same bill"] --> B["32 nodes<br/>barely faster, higher bill"] --> C["64 and 128 nodes<br/>not faster, several times the bill"]
```

Now doubt it. These are different queries at each size, not one query tried on every size:

```sql
SELECT nodes, count(*) AS big_queries, round(median(read_bytes) / 1e9) AS median_gb_read,
       round(nodes * median(exec_s)) AS node_seconds
FROM q WHERE read_bytes > 100e9 GROUP BY nodes ORDER BY nodes;
```

**Look for** a size whose queries read much more than the others. Part of its higher bill is bigger work, not wasted machines.

**Who pays:** the customer, on every query past the knee, for speed that never arrives.

## 4. Turn it into a design

Answer these for a system you know, before opening the findings' [design decisions](findings/snowset-session-1.md#design-decisions):

1. Which unit are you sizing for: queries, bytes, or the person waiting?
2. Which work is steady, and which follows people? Only the second gains much from machines that come and go.
3. Where is your knee, and who sees the bill when you go past it?

This trace can't answer the COST paper's own question: how one well-written thread compares with the cluster. That needs the same work run on both, which is the lab's phase 2 and hasn't started.

## 5. Leave

```
.quit
```

Nothing keeps running. `make reset` deletes the image and DuckDB's spill folder, and keeps `data/`. To get back the 19 GB, delete the contents of `data/` yourself; you would then have to download them again.

## References

- Midhul Vuppalapati et al. "Building An Elastic Query Engine on Disaggregated Storage." *NSDI '20*. <https://www.usenix.org/conference/nsdi20/presentation/vuppalapati>
- Frank McSherry, Michael Isard, Derek G. Murray. "Scalability! But at what COST?" *HotOS XV*, 2015. <https://www.usenix.org/conference/hotos15/workshop-program/presentation/mcsherry>
- Jordan Tigani. "Big Data Is Dead." 2023. <https://motherduck.com/blog/big-data-is-dead/>
- Snowset, column descriptions. <https://github.com/resource-disaggregation/snowset/blob/master/schema.md>

## Changelog

- **2026-12-29**: Created. Steps 1 to 3 run from a fresh clone.
