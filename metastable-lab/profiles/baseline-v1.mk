# baseline-v1 (Session 1b): "too fast to fail". Pool of 10, no base DB
# latency, unbounded cache. Reproduces the system behind results-archive/baseline-v1
# (that run used the older warm-up rule: two rounds within 0.005).
DB_POOL_SIZE ?= 10
BASE_DB_LATENCY_MS ?= 0
CACHE_MAXMEMORY ?= 0
WARM_RATE ?= 2000
SWEEP_RATES ?= 50,100,200,300,400,500,600,800,1000,1250,1500,1750,2000
STOP_BELOW ?= 0
