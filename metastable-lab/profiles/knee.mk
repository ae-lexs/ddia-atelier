# knee (Session 2): capacity inside k6's reach. A small pool, a slow
# database and a bounded cache with a steady miss ratio near 20%.
DB_POOL_SIZE ?= 5
BASE_DB_LATENCY_MS ?= 40
# Calibrated in Session 2 (scripts/calibrate-cache.sh, WARM_RATE=300) so the
# warmed-up hit ratio settles at 0.80 ± 0.02 with ZIPF_S 1.1, 100k keys,
# allkeys-lru: 2.5 MB → 0.743; 3.5 MB → 0.802 and 0.795 (two runs); 4.5 MB → 0.826.
# ≈ 6,300 keys fit; Valkey's empty used_memory is ≈ 1.34 MB of it.
CACHE_MAXMEMORY ?= 3500000
# Below the knee, so warm-up never builds a backlog.
WARM_RATE ?= 300
SWEEP_RATES ?= 100,200,300,400,450,500,550,600,650,700,800
# Stop after the first step whose goodput < STOP_BELOW × offered, plus one step.
STOP_BELOW ?= 0.80
# Phase script (Session 3): A baseline, B vulnerable, C trigger (cache flush
# at its start), D cut, E deep cut. Rates in req/s, durations in seconds.
PHASE_RATES ?= 280,400,400,280,150
PHASE_SECONDS ?= 120,180,300,180,180
