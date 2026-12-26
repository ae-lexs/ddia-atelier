# Postgres's third hop: where `q3_depth_sweep.sql` spends its time

ADR-001 §3 said that, at the third hop, Postgres costs more per row than Neo4j because "a hash join over a growing frontier, plus the `NOT IN` set difference, costs more per row as the frontier grows". The precision pass asked whether the plan bears that out: if temp blocks are written, cite them as the mechanism; if not, mark the claim as a hypothesis.

**How it was run:** `EXPLAIN (ANALYZE, BUFFERS, SETTINGS)` of the single statement in [`q3_depth_sweep.sql`](../../queries/postgres/q3_depth_sweep.sql) (k = 1, 2, 3 together), twice in a row against the lab's Postgres 19.0, `shared_buffers` 1 GB, `work_mem` 4 MB (default), with `core.artwork_doc` present. The query file was not edited; the statement was wrapped in `EXPLAIN` in a separate script. The second, warm run is shown. Instrumented time is 358 ms, against 250.2 ms median uninstrumented in P4.

## What it found

- **Temp blocks are written.** The HashAggregate that deduplicates the third hop's 275,160 rows into 175,626 works runs in 5 batches: 597 temp blocks written, 247 read, 3,376 kB on disk. The planner expected 1,825 rows.
- **The hop is index probes, not a hash join.** Two nested loops probe `artwork_constituent` and `artwork_acquisition` once per second-hop entity: 4,789 constituents → 131,412 rows, 688 parties → 143,748 rows. Together they make 428,640 shared-buffer hits.
- **Timeline.** The second-hop entity frontier (`e2`) is complete at about 143 ms, and the third hop's count at about 314 ms. The `NOT IN` filter against hop 2 (a hashed subplan) removes 21,429 rows in about 17 ms.
- **The cold run (run 1)** read 7,215 blocks from outside the buffer cache and wrote the same 597 temp blocks.

**Consequence for the ADR:** the spill is cited as a measured part of the mechanism. The "hash join" wording is replaced by what the plan shows. How much of the 11× growth the spill explains is not isolated; that would take a rerun with a larger `work_mem`, which this pass did not do.

## The plan (warm run)

```
                                                                                           QUERY PLAN
------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
 Result  (cost=19220.16..19220.17 rows=1 width=24) (actual time=357.659..357.681 rows=1.00 loops=1)
   Buffers: shared hit=475467, temp read=247 written=597
   CTE anchor
     ->  Index Scan using artwork_source_id_source_object_id_key on artwork  (cost=0.42..8.44 rows=1 width=16) (actual time=0.021..0.021 rows=1.00 loops=1)
           Index Cond: ((source_id = 'met'::text) AND (source_object_id = '45434'::text))
           Index Searches: 1
           Buffers: shared hit=4
   CTE e0
     ->  Unique  (cost=42.15..42.17 rows=3 width=48) (actual time=0.127..0.133 rows=3.00 loops=1)
           Buffers: shared hit=25
           ->  Sort  (cost=42.15..42.16 rows=3 width=48) (actual time=0.126..0.130 rows=3.00 loops=1)
                 Sort Key: ('c'::text), ac.constituent_id
                 Sort Method: quicksort  Memory: 25kB
                 Buffers: shared hit=25
                 ->  Append  (cost=0.86..42.13 rows=3 width=48) (actual time=0.066..0.113 rows=3.00 loops=1)
                       Buffers: shared hit=22
                       ->  Nested Loop  (cost=0.86..25.34 rows=2 width=48) (actual time=0.066..0.068 rows=1.00 loops=1)
                             Buffers: shared hit=12
                             InitPlan expr_1
                               ->  CTE Scan on anchor  (cost=0.00..0.02 rows=1 width=16) (actual time=0.022..0.023 rows=1.00 loops=1)
                                     Storage: Memory  Maximum Storage: 17kB
                                     Buffers: shared hit=4
                             ->  Index Only Scan using artwork_constituent_pkey on artwork_constituent ac  (cost=0.42..8.46 rows=2 width=16) (actual time=0.047..0.048 rows=1.00 loops=1)
                                   Index Cond: (artwork_id = (InitPlan expr_1).col1)
                                   Heap Fetches: 0
                                   Index Searches: 1
                                   Buffers: shared hit=8
                             ->  Index Scan using constituent_pkey on constituent c  (cost=0.41..8.43 rows=1 width=16) (actual time=0.018..0.018 rows=1.00 loops=1)
                                   Index Cond: (constituent_id = ac.constituent_id)
                                   Filter: (NOT is_anonymous)
                                   Index Searches: 1
                                   Buffers: shared hit=4
                       ->  Nested Loop  (cost=0.73..16.77 rows=1 width=48) (actual time=0.039..0.044 rows=2.00 loops=1)
                             Buffers: shared hit=10
                             InitPlan expr_2
                               ->  CTE Scan on anchor anchor_1  (cost=0.00..0.02 rows=1 width=16) (actual time=0.001..0.001 rows=1.00 loops=1)
                                     Storage: Memory  Maximum Storage: 17kB
                             ->  Index Scan using artwork_acquisition_pkey on artwork_acquisition aq  (cost=0.42..8.44 rows=1 width=16) (actual time=0.029..0.030 rows=2.00 loops=1)
                                   Index Cond: (artwork_id = (InitPlan expr_2).col1)
                                   Index Searches: 1
                                   Buffers: shared hit=4
                             ->  Index Scan using party_pkey on party p  (cost=0.29..8.31 rows=1 width=16) (actual time=0.005..0.005 rows=1.00 loops=2)
                                   Index Cond: (party_id = aq.party_id)
                                   Filter: (party_kind = ANY ('{person,collection}'::text[]))
                                   Index Searches: 2
                                   Buffers: shared hit=6
   CTE hop1
     ->  Unique  (cost=668.56..669.47 rows=182 width=16) (actual time=3.352..3.750 rows=2690.00 loops=1)
           Buffers: shared hit=553
           ->  Sort  (cost=668.56..669.02 rows=182 width=16) (actual time=3.351..3.482 rows=4924.00 loops=1)
                 Sort Key: ac_1.artwork_id
                 Sort Method: quicksort  Memory: 269kB
                 Buffers: shared hit=553
                 ->  Append  (cost=4.68..661.73 rows=182 width=16) (actual time=0.182..2.882 rows=4924.00 loops=1)
                       Buffers: shared hit=550
                       ->  Nested Loop  (cost=4.68..129.17 rows=33 width=16) (actual time=0.181..0.490 rows=428.00 loops=1)
                             Buffers: shared hit=74
                             ->  CTE Scan on e0  (cost=0.00..0.07 rows=1 width=16) (actual time=0.128..0.131 rows=1.00 loops=1)
                                   Filter: (k = 'c'::text)
                                   Rows Removed by Filter: 2
                                   Storage: Memory  Maximum Storage: 17kB
                                   Buffers: shared hit=25
                             ->  Bitmap Heap Scan on artwork_constituent ac_1  (cost=4.68..128.77 rows=33 width=32) (actual time=0.052..0.326 rows=428.00 loops=1)
                                   Recheck Cond: (constituent_id = e0.id)
                                   Heap Blocks: exact=46
                                   Buffers: shared hit=49
                                   ->  Bitmap Index Scan on artwork_constituent_constituent_id_idx  (cost=0.00..4.67 rows=33 width=0) (actual time=0.019..0.020 rows=428.00 loops=1)
                                         Index Cond: (constituent_id = e0.id)
                                         Index Searches: 1
                                         Buffers: shared hit=3
                       ->  Nested Loop  (cost=5.58..531.65 rows=149 width=16) (actual time=0.076..2.193 rows=4496.00 loops=1)
                             Buffers: shared hit=476
                             ->  CTE Scan on e0 e0_1  (cost=0.00..0.07 rows=1 width=16) (actual time=0.000..0.002 rows=2.00 loops=1)
                                   Filter: (k = 'p'::text)
                                   Rows Removed by Filter: 1
                                   Storage: Memory  Maximum Storage: 17kB
                             ->  Bitmap Heap Scan on artwork_acquisition aq_1  (cost=5.58..530.10 rows=149 width=32) (actual time=0.063..0.985 rows=2248.00 loops=2)
                                   Recheck Cond: (party_id = e0_1.id)
                                   Heap Blocks: exact=468
                                   Buffers: shared hit=476
                                   ->  Bitmap Index Scan on artwork_acquisition_party_id_idx  (cost=0.00..5.54 rows=149 width=0) (actual time=0.044..0.044 rows=2254.00 loops=2)
                                         Index Cond: (party_id = e0_1.id)
                                         Index Searches: 2
                                         Buffers: shared hit=8
   CTE e1
     ->  HashAggregate  (cost=2620.16..2626.92 rows=676 width=48) (actual time=19.939..19.983 rows=306.00 loops=1)
           Group Key: ('c'::text), ac_2.constituent_id
           Batches: 1  Memory Usage: 57kB
           Buffers: shared hit=40560
           ->  Append  (cost=0.84..2616.78 rows=676 width=48) (actual time=0.020..19.100 rows=6624.00 loops=1)
                 Buffers: shared hit=40560
                 ->  Nested Loop  (cost=0.84..1017.78 rows=436 width=48) (actual time=0.020..9.500 rows=1680.00 loops=1)
                       Buffers: shared hit=14593
                       ->  Nested Loop  (cost=0.42..822.54 rows=438 width=16) (actual time=0.013..7.008 rows=1737.00 loops=1)
                             Buffers: shared hit=8071
                             ->  CTE Scan on hop1 h  (cost=0.00..3.64 rows=182 width=16) (actual time=0.000..0.169 rows=2690.00 loops=1)
                                   Storage: Memory  Maximum Storage: 138kB
                             ->  Index Only Scan using artwork_constituent_pkey on artwork_constituent ac_2  (cost=0.42..4.48 rows=2 width=32) (actual time=0.002..0.002 rows=0.65 loops=2690)
                                   Index Cond: (artwork_id = h.artwork_id)
                                   Heap Fetches: 0
                                   Index Searches: 2690
                                   Buffers: shared hit=8071
                       ->  Index Scan using constituent_pkey on constituent c_1  (cost=0.41..0.45 rows=1 width=16) (actual time=0.001..0.001 rows=0.97 loops=1737)
                             Index Cond: (constituent_id = ac_2.constituent_id)
                             Filter: (NOT is_anonymous)
                             Rows Removed by Filter: 0
                             Index Searches: 1737
                             Buffers: shared hit=6522
                 ->  Nested Loop  (cost=0.71..1595.62 rows=240 width=48) (actual time=0.026..9.311 rows=4944.00 loops=1)
                       Buffers: shared hit=25967
                       ->  Nested Loop  (cost=0.42..1517.99 rows=251 width=16) (actual time=0.014..6.107 rows=5109.00 loops=1)
                             Buffers: shared hit=10761
                             ->  CTE Scan on hop1 h_1  (cost=0.00..3.64 rows=182 width=16) (actual time=0.000..0.132 rows=2690.00 loops=1)
                                   Storage: Memory  Maximum Storage: 138kB
                             ->  Index Scan using artwork_acquisition_pkey on artwork_acquisition aq_2  (cost=0.42..8.31 rows=1 width=32) (actual time=0.002..0.002 rows=1.90 loops=2690)
                                   Index Cond: (artwork_id = h_1.artwork_id)
                                   Index Searches: 2690
                                   Buffers: shared hit=10761
                       ->  Index Scan using party_pkey on party p_1  (cost=0.29..0.31 rows=1 width=16) (actual time=0.000..0.000 rows=0.97 loops=5109)
                             Index Cond: (party_id = aq_2.party_id)
                             Filter: (party_kind = ANY ('{person,collection}'::text[]))
                             Rows Removed by Filter: 0
                             Index Searches: 5109
                             Buffers: shared hit=15206
   CTE hop2
     ->  HashAggregate  (cost=1976.96..1982.43 rows=547 width=16) (actual time=34.696..35.921 rows=21429.00 loops=1)
           Group Key: ac_3.artwork_id
           Batches: 1  Memory Usage: 1305kB
           Buffers: shared hit=46274
           ->  Append  (cost=4.68..1975.59 rows=547 width=16) (actual time=19.973..31.019 rows=28672.00 loops=1)
                 Buffers: shared hit=46274
                 ->  Nested Loop  (cost=4.68..402.51 rows=100 width=16) (actual time=19.972..27.126 rows=14889.00 loops=1)
                       Buffers: shared hit=44735
                       ->  CTE Scan on e1  (cost=0.00..15.21 rows=3 width=16) (actual time=19.940..20.043 rows=271.00 loops=1)
                             Filter: (k = 'c'::text)
                             Rows Removed by Filter: 35
                             Storage: Memory  Maximum Storage: 31kB
                             Buffers: shared hit=40560
                       ->  Bitmap Heap Scan on artwork_constituent ac_3  (cost=4.68..128.77 rows=33 width=32) (actual time=0.005..0.023 rows=54.94 loops=271)
                             Recheck Cond: (constituent_id = e1.id)
                             Heap Blocks: exact=3360
                             Buffers: shared hit=4175
                             ->  Bitmap Index Scan on artwork_constituent_constituent_id_idx  (cost=0.00..4.67 rows=33 width=0) (actual time=0.004..0.004 rows=54.94 loops=271)
                                   Index Cond: (constituent_id = e1.id)
                                   Index Searches: 271
                                   Buffers: shared hit=815
                 ->  Nested Loop  (cost=5.58..1570.34 rows=447 width=16) (actual time=0.012..2.863 rows=13783.00 loops=1)
                       Buffers: shared hit=1539
                       ->  CTE Scan on e1 e1_1  (cost=0.00..15.21 rows=3 width=16) (actual time=0.001..0.017 rows=35.00 loops=1)
                             Filter: (k = 'p'::text)
                             Rows Removed by Filter: 271
                             Storage: Memory  Maximum Storage: 31kB
                       ->  Bitmap Heap Scan on artwork_acquisition aq_3  (cost=5.58..516.89 rows=149 width=32) (actual time=0.010..0.063 rows=393.80 loops=35)
                             Recheck Cond: (party_id = e1_1.id)
                             Heap Blocks: exact=1430
                             Buffers: shared hit=1539
                             ->  Bitmap Index Scan on artwork_acquisition_party_id_idx  (cost=0.00..5.54 rows=149 width=0) (actual time=0.007..0.007 rows=394.14 loops=35)
                                   Index Cond: (party_id = e1_1.id)
                                   Index Searches: 35
                                   Buffers: shared hit=109
   CTE e2
     ->  HashAggregate  (cost=7614.68..7634.99 rows=2031 width=48) (actual time=142.905..143.637 rows=5477.00 loops=1)
           Group Key: ('c'::text), ac_4.constituent_id
           Batches: 1  Memory Usage: 409kB
           Buffers: shared hit=355117
           ->  Append  (cost=0.84..7604.52 rows=2031 width=48) (actual time=0.028..135.063 rows=53758.00 loops=1)
                 Buffers: shared hit=355117
                 ->  Nested Loop  (cost=0.84..2970.72 rows=1311 width=48) (actual time=0.027..71.082 rows=33171.00 loops=1)
                       Buffers: shared hit=195000
                       ->  Nested Loop  (cost=0.42..2384.13 rows=1316 width=16) (actual time=0.015..37.827 rows=33497.00 loops=1)
                             Buffers: shared hit=64298
                             ->  CTE Scan on hop2 h_2  (cost=0.00..10.94 rows=547 width=16) (actual time=0.000..1.089 rows=21429.00 loops=1)
                                   Storage: Memory  Maximum Storage: 1094kB
                             ->  Index Only Scan using artwork_constituent_pkey on artwork_constituent ac_4  (cost=0.42..4.32 rows=2 width=32) (actual time=0.001..0.002 rows=1.56 loops=21429)
                                   Index Cond: (artwork_id = h_2.artwork_id)
                                   Heap Fetches: 0
                                   Index Searches: 21429
                                   Buffers: shared hit=64298
                       ->  Index Scan using constituent_pkey on constituent c_2  (cost=0.41..0.45 rows=1 width=16) (actual time=0.001..0.001 rows=0.99 loops=33497)
                             Index Cond: (constituent_id = ac_4.constituent_id)
                             Filter: (NOT is_anonymous)
                             Rows Removed by Filter: 0
                             Index Searches: 33497
                             Buffers: shared hit=130702
                 ->  Nested Loop  (cost=0.71..4623.65 rows=720 width=48) (actual time=0.019..61.126 rows=20587.00 loops=1)
                       Buffers: shared hit=160117
                       ->  Nested Loop  (cost=0.42..4390.46 rows=754 width=16) (actual time=0.011..42.809 rows=26460.00 loops=1)
                             Buffers: shared hit=84593
                             ->  CTE Scan on hop2 h_3  (cost=0.00..10.94 rows=547 width=16) (actual time=0.000..0.963 rows=21429.00 loops=1)
                                   Storage: Memory  Maximum Storage: 1094kB
                             ->  Index Scan using artwork_acquisition_pkey on artwork_acquisition aq_4  (cost=0.42..8.00 rows=1 width=32) (actual time=0.002..0.002 rows=1.23 loops=21429)
                                   Index Cond: (artwork_id = h_3.artwork_id)
                                   Index Searches: 21429
                                   Buffers: shared hit=84593
                       ->  Index Scan using party_pkey on party p_2  (cost=0.29..0.31 rows=1 width=16) (actual time=0.001..0.001 rows=0.78 loops=26460)
                             Index Cond: (party_id = aq_4.party_id)
                             Filter: (party_kind = ANY ('{person,collection}'::text[]))
                             Rows Removed by Filter: 0
                             Index Searches: 26460
                             Buffers: shared hit=75524
   InitPlan expr_3
     ->  Aggregate  (cost=4.57..4.58 rows=1 width=8) (actual time=4.026..4.027 rows=1.00 loops=1)
           Buffers: shared hit=553
           InitPlan expr_4
             ->  CTE Scan on anchor anchor_2  (cost=0.00..0.02 rows=1 width=16) (actual time=0.001..0.001 rows=1.00 loops=1)
                   Storage: Memory  Maximum Storage: 17kB
           ->  CTE Scan on hop1  (cost=0.00..4.09 rows=181 width=0) (actual time=3.355..3.956 rows=2689.00 loops=1)
                 Filter: (artwork_id <> (InitPlan expr_4).col1)
                 Rows Removed by Filter: 1
                 Storage: Memory  Maximum Storage: 138kB
                 Buffers: shared hit=553
   InitPlan expr_5
     ->  Aggregate  (cost=17.09..17.10 rows=1 width=8) (actual time=40.047..40.048 rows=1.00 loops=1)
           Buffers: shared hit=46274
           ->  CTE Scan on hop2  (cost=4.09..16.40 rows=274 width=0) (actual time=35.031..39.590 rows=18739.00 loops=1)
                 Filter: (NOT (ANY (artwork_id = (hashed SubPlan any_1).col1)))
                 Rows Removed by Filter: 2690
                 Storage: Memory  Maximum Storage: 1094kB
                 Buffers: shared hit=46274
                 SubPlan any_1
                   ->  CTE Scan on hop1 hop1_1  (cost=0.00..3.64 rows=182 width=16) (actual time=0.000..0.082 rows=2690.00 loops=1)
                         Storage: Memory  Maximum Storage: 138kB
   InitPlan expr_6
     ->  Aggregate  (cost=6234.05..6234.06 rows=1 width=8) (actual time=313.581..313.584 rows=1.00 loops=1)
           Buffers: shared hit=428640, temp read=247 written=597
           ->  Subquery Scan on hop3  (cost=6190.71..6231.77 rows=912 width=0) (actual time=278.057..309.936 rows=154197.00 loops=1)
                 Filter: (NOT (ANY (hop3.artwork_id = (hashed SubPlan any_2).col1)))
                 Rows Removed by Filter: 21429
                 Buffers: shared hit=428640, temp read=247 written=597
                 ->  HashAggregate  (cost=6178.40..6196.65 rows=1825 width=16) (actual time=275.631..293.170 rows=175626.00 loops=1)
                       Group Key: ac_5.artwork_id
                       Batches: 5  Memory Usage: 8249kB  Disk Usage: 3376kB
                       Buffers: shared hit=428640, temp read=247 written=597
                       ->  Append  (cost=4.68..6173.84 rows=1825 width=16) (actual time=142.932..235.694 rows=275160.00 loops=1)
                             Buffers: shared hit=428640
                             ->  Nested Loop  (cost=4.68..1300.45 rows=334 width=16) (actual time=142.931..196.147 rows=131412.00 loops=1)
                                   Buffers: shared hit=409286
                                   ->  CTE Scan on e2  (cost=0.00..45.70 rows=10 width=16) (actual time=142.908..144.538 rows=4789.00 loops=1)
                                         Filter: (k = 'c'::text)
                                         Rows Removed by Filter: 688
                                         Storage: Memory  Maximum Storage: 321kB
                                         Buffers: shared hit=355117
                                   ->  Bitmap Heap Scan on artwork_constituent ac_5  (cost=4.68..125.15 rows=33 width=32) (actual time=0.003..0.009 rows=27.44 loops=4789)
                                         Recheck Cond: (constituent_id = e2.id)
                                         Heap Blocks: exact=39792
                                         Buffers: shared hit=54169
                                         ->  Bitmap Index Scan on artwork_constituent_constituent_id_idx  (cost=0.00..4.67 rows=33 width=0) (actual time=0.002..0.002 rows=27.44 loops=4789)
                                               Index Cond: (constituent_id = e2.id)
                                               Index Searches: 4789
                                               Buffers: shared hit=14377
                             ->  Nested Loop  (cost=5.58..4864.26 rows=1491 width=16) (actual time=0.012..29.889 rows=143748.00 loops=1)
                                   Buffers: shared hit=19354
                                   ->  CTE Scan on e2 e2_1  (cost=0.00..45.70 rows=10 width=16) (actual time=0.001..0.235 rows=688.00 loops=1)
                                         Filter: (k = 'p'::text)
                                         Rows Removed by Filter: 4789
                                         Storage: Memory  Maximum Storage: 321kB
                                   ->  Bitmap Heap Scan on artwork_acquisition aq_5  (cost=5.58..480.37 rows=149 width=32) (actual time=0.006..0.033 rows=208.94 loops=688)
                                         Recheck Cond: (party_id = e2_1.id)
                                         Heap Blocks: exact=17207
                                         Buffers: shared hit=19354
                                         ->  Bitmap Index Scan on artwork_acquisition_party_id_idx  (cost=0.00..5.54 rows=149 width=0) (actual time=0.004..0.004 rows=247.52 loops=688)
                                               Index Cond: (party_id = e2_1.id)
                                               Index Searches: 688
                                               Buffers: shared hit=2147
                 SubPlan any_2
                   ->  CTE Scan on hop2 hop2_1  (cost=0.00..10.94 rows=547 width=16) (actual time=0.001..0.629 rows=21429.00 loops=1)
                         Storage: Memory  Maximum Storage: 1094kB
 Settings: search_path = 'core, raw, public'
 Planning:
   Buffers: shared hit=467
 Planning Time: 1.429 ms
 Execution Time: 358.383 ms
(272 rows)
```

## Follow-up: the same sweep with `work_mem` 64 MB

**The question:** does the spill explain the growth from two hops to three? This is a fairness check, since 4 MB is Postgres's default while Neo4j has a 1 GB heap.

**How it was run:** `work_mem = 64MB` at session level only, set with `PGOPTIONS="-c work_mem=64MB"` on the harness's connections. Neither the server config nor the query file was changed; `pg_settings` still reports 4096 kB, source `default`, afterwards. Each run follows the uniform protocol (`tools/lab/protocol.py`: restart, 1 cold run, 10 warm runs). Against the same session, a control at the default 4 MB ran back to back, and two hops (`q3_two_hops_local.sql`) ran at both settings. Every run returned the same counts: 2,689 / 18,739 / 154,197.

**EXPLAIN (ANALYZE, BUFFERS):** at 64 MB no temp blocks are written. The HashAggregate runs in 1 batch with 12,313 kB of memory, and the plan is otherwise identical node for node. Two hops write no temp blocks at either setting.

| Run, same session | `work_mem` | Two hops, median / p95 (ms) | Three-hop sweep, median / p95 (ms) | Growth, two → three (medians) |
|---|---|---|---|---|
| Control | 4 MB | 24.9 / 37.2 | 268.0 / 545.5 | 10.8× |
| No spill, run 1 | 64 MB | 22.3 / 30.6 | 202.7 / 323.2 | 9.1× |
| No spill, run 2 | 64 MB | (as run 1) | 262.9 / 421.2 | 11.8× |
| *For reference:* P4 | 4 MB | 22.8 / 28.1 | 250.2 / 364.3 | 11.0× |
| *For reference:* clean-volume verification (commit ba4290a) | 4 MB | | 205.7 / 243.9 | |

**What it shows:**
- **The spill is not where the growth comes from.** With the spill removed, two to three hops still grows 9.1–11.8 times, against 10.8 times in the control and 11.0 in P4.
- **Its effect on time is below this machine's noise.** The two 64 MB runs differ from each other by 60 ms at the median, more than either differs from the control. Medians at 4 MB range over 205.7–268.0 ms across runs.
- **The likelier cost is the per-entity index probes.** The third hop is 5,477 probes and 428,640 buffer hits. That stays a hypothesis: no run isolates it.
- **The p95 is the unstable number.** It ranges 243.9–545.5 ms at the default setting across the runs above, and the warm runs show isolated outliers (652 ms in the control).

**Status:** resolved for the question asked. The spill explains none of the measurable growth.

## References

- PostgreSQL 19 documentation, "Using EXPLAIN". <https://www.postgresql.org/docs/19/using-explain.html>
- PostgreSQL 19 documentation, "Resource Consumption", `work_mem` and `hash_mem_multiplier`. <https://www.postgresql.org/docs/19/runtime-config-resource.html>

## Changelog

- **2026-12-25**: Follow-up appended: the sweep at `work_mem` 64 MB (no spill, growth unchanged).
- **2026-12-25**: Created for ADR-001's precision pass.
