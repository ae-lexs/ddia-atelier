# Everything runs in Docker. Nothing is installed on the host.

GRAFANA_API := http://grafana:3000/api/annotations
LATENCY_MS ?= 100
JITTER_MS ?= 0
WARM ?= 1

# Configuration profile: profiles/<name>.mk sets the system's shape. Any value
# can still be overridden from the shell, e.g. DB_POOL_SIZE=8 make up.
LAB_PROFILE ?= knee
include profiles/$(LAB_PROFILE).mk
export LAB_PROFILE DB_POOL_SIZE BASE_DB_LATENCY_MS CACHE_MAXMEMORY WARM_RATE SWEEP_RATES STOP_BELOW PHASE_RATES PHASE_SECONDS
RUN_ID ?= sweep-$(shell date -u +%Y%m%dT%H%M%SZ)
# Freeze it: ?= alone would re-run date on every reference.
RUN_ID := $(RUN_ID)
# Tag lists live in variables: a comma inside $(call ...) would split the argument.
TAGS_SWEEP := ["phase","sweep"]

COMPOSE := docker compose
# Headless Chromium for the lecture PDFs: the figures are drawn by JavaScript.
# The image ships the browsers, not the Python package: lecture-pdf adds playwright at the same version.
PLAYWRIGHT_IMAGE := mcr.microsoft.com/playwright/python:v1.66.1-noble
# macOS idle sleep freezes the Docker VM mid-run (it happened in Session 3):
# long runs hold a no-sleep assertion with the built-in caffeinate, if present.
KEEPAWAKE := $(shell command -v caffeinate >/dev/null 2>&1 && echo caffeinate -is)
CURL := $(COMPOSE) run --rm -T curl -fsS
TOXI := $(COMPOSE) exec -T toxiproxy /toxiproxy-cli

# annotate TEXT, TAGS(json array): a Grafana annotation, shown on every panel.
define annotate
	@$(CURL) -X POST $(GRAFANA_API) -H 'Content-Type: application/json' \
	  -d '{"time":'$$(date +%s000)',"text":"$(1)","tags":$(2)}' >/dev/null && echo "annotation: $(1)"
endef

.DEFAULT_GOAL := help
.PHONY: help up down reset calibrate-cache lecture-pdf lock base-latency seed warm service drain sweep sweep-report phases phases-report compare inject-latency clear-faults flush-cache annotate logs config ps

help: ## List the available commands
	@grep -h -E '^[a-z0-9_-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "} {printf "  make %-15s %s\n", $$1, $$2}'

up: ## Start the stack (Grafana http://127.0.0.1:3000, Prometheus :9090, service :8080)
	$(COMPOSE) up -d --build --wait
	@$(MAKE) --no-print-directory base-latency
	@echo "Grafana:    http://127.0.0.1:3000"
	@echo "Prometheus: http://127.0.0.1:9090"

base-latency: ## (Re)apply the profile's base DB latency: a toxic named base_latency, downstream only
	@$(TOXI) toxic remove -n base_latency postgres >/dev/null 2>&1 || true
	@if [ "$(BASE_DB_LATENCY_MS)" -gt 0 ]; then \
	  $(TOXI) toxic add -d -n base_latency -t latency -a latency=$(BASE_DB_LATENCY_MS) postgres; \
	else echo "no base DB latency (BASE_DB_LATENCY_MS=0)"; fi

down: ## Stop the stack; keeps its volumes (data, metrics)
	$(COMPOSE) --profile tools down

reset: ## Stop the stack and delete its volumes (data, metrics)
	$(COMPOSE) --profile tools down -v

calibrate-cache: ## For each maxmemory in BYTES: set it live, flush, warm, print the settled hit ratio: make calibrate-cache BYTES="2500000 3500000"
	@test -n "$(BYTES)" || { echo "BYTES is required, e.g. BYTES=\"2500000 3500000\"" >&2; exit 2; }
	@./scripts/calibrate-cache.sh $(BYTES)

lecture-pdf: ## Print every page in docs/lectures/ to docs/pdf/<name>.pdf (headless Chromium, A4, light theme, backgrounds on)
	docker run --rm --init --ipc=host -v "$(CURDIR):/w" -w /w $(PLAYWRIGHT_IMAGE) sh -c \
	  'pip -q install --break-system-packages --root-user-action=ignore uv==0.14.0 && \
	   uv run -q --no-project --with playwright==1.66.1 python -I scripts/lecture_pdf.py'

lock: ## Tidy the service's go.mod and go.sum, in a pinned Go container
	docker run --rm -v "$(CURDIR)/service:/src" -w /src golang:1.26-alpine go mod tidy

seed: ## Load ~100k items into Postgres and empty the cache (then make warm)
	$(COMPOSE) exec -T postgres psql -v ON_ERROR_STOP=1 -U lab -d lab -f /seed/seed.sql
	$(COMPOSE) exec -T valkey valkey-cli FLUSHALL

warm: ## Request keys until the cache hit ratio is stable (prints it per round)
	@RUN_ID=$(RUN_ID) ./scripts/warm.sh

service: ## Recreate only the service if its flags differ from the shell's (DEADLINE_PROPAGATION, LOAD_SHEDDING, MAX_DB_WAITERS); prints them
	@$(COMPOSE) up -d --wait --no-deps service
	@$(MAKE) --no-print-directory config

drain: ## Wait until no request is in flight
	@./scripts/drain.sh

sweep: ## Warm (skip: WARM=0), then capacity sweep over SWEEP_RATES, retries off; writes results/<run>/sweep.csv
	@mkdir -p results/$(RUN_ID)
ifneq ($(WARM),0)
	$(MAKE) --no-print-directory warm RUN_ID=$(RUN_ID)
endif
	$(call annotate,sweep start $(RUN_ID),$(TAGS_SWEEP))
	@RUN_ID=$(RUN_ID) ./scripts/sweep.sh
	$(call annotate,sweep end $(RUN_ID),$(TAGS_SWEEP))
	@sleep 5   # let the last remote-write and OTLP batches land
	$(MAKE) --no-print-directory sweep-report RUN_ID=$(RUN_ID)

sweep-report: ## Rebuild the CSV for a past run: make sweep-report RUN_ID=<run>
	@$(COMPOSE) run --rm -T report -run $(RUN_ID) > results/$(RUN_ID)/sweep.csv; rc=$$?; \
	  column -s, -t < results/$(RUN_ID)/sweep.csv; exit $$rc

phases: ## Phase script A–E: make phases RUN_ID=<run> CLIENT_RETRIES=<n> [mitigation flags]; drains, applies the server flags, warms, runs, reports
	@test -n "$(CLIENT_RETRIES)" || { echo "CLIENT_RETRIES is required (1 = no retries)" >&2; exit 2; }
	@mkdir -p results/$(RUN_ID)
	@$(KEEPAWAKE) ./scripts/drain.sh
	@$(MAKE) --no-print-directory service
	$(KEEPAWAKE) $(MAKE) --no-print-directory warm RUN_ID=$(RUN_ID)
	@RUN_ID=$(RUN_ID) CLIENT_RETRIES=$(CLIENT_RETRIES) $(KEEPAWAKE) ./scripts/phases.sh
	@sleep 5   # let the last remote-write and OTLP batches land
	$(MAKE) --no-print-directory phases-report RUN_ID=$(RUN_ID)

phases-report: ## Rebuild a phase run's CSVs and summary: make phases-report RUN_ID=<run>
	@$(COMPOSE) run --rm -T report -mode phases -run $(RUN_ID) > results/$(RUN_ID)/summary.txt; rc=$$?; \
	  cat results/$(RUN_ID)/summary.txt; exit $$rc

compare: ## One row per phase run: make compare RUNS=a,b,c [OUT=results/compare.csv]
	@$(COMPOSE) run --rm -T report -mode compare -runs $(RUNS) > $(or $(OUT),results/compare.csv)

inject-latency: ## Add latency between service and Postgres: make inject-latency LATENCY_MS=100 JITTER_MS=0
	$(TOXI) toxic add -d -n fault_latency -t latency -a latency=$(LATENCY_MS) -a jitter=$(JITTER_MS) postgres
	$(call annotate,inject-latency $(LATENCY_MS)ms jitter $(JITTER_MS)ms,["fault"])

clear-faults: ## Remove every trigger toxic; keeps base_latency, which is part of the system
	@for t in $$($(COMPOSE) exec -T toxiproxy /toxiproxy-cli inspect postgres | awk '/type=/ && $$1 != "base_latency" {print $$1}'); do \
	  $(TOXI) toxic remove -n $$t postgres; done
	$(call annotate,clear-faults,["fault"])

flush-cache: ## Empty Valkey: a deliberate trigger only, never a setup step
	$(COMPOSE) exec -T valkey valkey-cli FLUSHALL
	$(call annotate,flush-cache,["fault"])

annotate: ## Mark a phase change: make annotate TEXT="baseline start"
	$(call annotate,$(TEXT),["phase"])

config: ## Print the active configuration the service logged at startup
	@$(COMPOSE) logs service | grep 'active configuration' | tail -1

logs: ## Follow the service logs
	$(COMPOSE) logs -f service

ps: ## Show the stack's containers
	$(COMPOSE) ps
