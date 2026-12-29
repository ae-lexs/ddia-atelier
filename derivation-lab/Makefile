# Everything runs in Docker. Nothing is installed on the host.

SHELL := /bin/bash
COMPOSE := docker compose
TOOLS := $(COMPOSE) run --rm -T -e FORCE=$(FORCE) tools
FILLFACTOR ?= 100
PLAYWRIGHT_IMAGE := mcr.microsoft.com/playwright/python:v1.66.1-noble
MINUTES ?= 10
# Replay connections: part of the system being measured, the same for every window.
export WORKERS ?= 4
NAME ?= replay-r$(RATE)
# ADR-001's design, as replay.py options.
DESIGN ?= --dispatcher-index --pickup-index --view --keep-every 120

.DEFAULT_GOAL := help
.PHONY: help up down reset ps logs psql lock fetch-data profile row-sizes load-history reset-replay replay replay-full calibrate query baseline baseline-report reader-windows flush-probe reader-report options-windows copies-windows pickup-windows options-report work-mem-windows design-windows design-report lecture-pdf

help: ## List the available commands
	@grep -E '^[a-z0-9_-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "} {printf "  make %-18s %s\n", $$1, $$2}'

.env:
	cp .env.example .env

up: .env ## Start Postgres, wait until healthy, and build the tools image
	$(COMPOSE) up -d --wait postgres
	$(COMPOSE) build tools

down: ## Stop Postgres, keep its volume
	$(COMPOSE) down

reset: ## Stop Postgres and delete its volume (data/ is kept)
	$(COMPOSE) down -v

ps: ## Show the services and their health
	$(COMPOSE) ps

logs: ## Follow the Postgres log
	$(COMPOSE) logs -f postgres

psql: ## Open psql in the Postgres container
	$(COMPOSE) exec postgres sh -c 'psql -U "$$POSTGRES_USER" -d "$$POSTGRES_DB"'

lock: ## Re-resolve tools/uv.lock after editing tools/pyproject.toml
	docker run --rm -v "$(CURDIR)/tools:/w" -w /w python:3.15.3-slim-trixie \
	  sh -c 'pip -q install --root-user-action=ignore uv==0.14.0 && uv lock'

fetch-data: .env ## Download six months of yellow taxi trips and the zone lookup into data/raw/ (about 400 MB), checked against ingest/sources.json (FORCE=1 downloads again)
	$(TOOLS) python -I ingest/fetch.py

profile: .env ## Profile the raw files and write reports/PROFILE.md
	$(TOOLS) python -I ingest/profile.py

row-sizes: .env ## Measure an in-progress and a finished row on the page, and the fillfactor they imply (needs load-history)
	$(TOOLS) python -I measure/row_sizes.py

load-history: .env ## Create core.trips and bulk-load May to September: FILLFACTOR=100; MONTHS=n loads only the last n (tests)
	$(TOOLS) python -I ingest/load_history.py $(FILLFACTOR) $(MONTHS)

reset-replay: .env ## Return core.trips to its state after load-history
	$(TOOLS) python -I replay/reset.py

replay: .env ## One measured window from 2026-10-01 18:00: RATE=1000 [MINUTES=10] [READS=1] [LIVE_FILLFACTOR=47] [WATCH=1] [NAME=...] (READS=all: until the window ends); writes results/<NAME>/
	@test -n "$(RATE)" || { echo "RATE is required, e.g. make replay RATE=1000" >&2; exit 2; }
	scripts/window.sh $(NAME) $(RATE) $(MINUTES) $(if $(READS),--read) $(if $(filter all,$(READS)),--read-all) $(if $(WATCH),--watch) $(if $(LIVE_FILLFACTOR),--live-fillfactor $(LIVE_FILLFACTOR))

replay-full: .env ## Replay the whole of October at RATE and check row count and total fare against the source
	@test -n "$(RATE)" || { echo "RATE is required" >&2; exit 2; }
	scripts/window.sh full-r$(RATE) $(RATE) $(MINUTES) --full

calibrate: .env ## Unpaced events for one minute, to choose the baseline's rates; not a result
	$(TOOLS) python -I replay/reset.py
	$(TOOLS) python -I replay/replay.py --name calibrate --rate 0 --minutes 1 --workers $(WORKERS)

query: .env ## Run one query file in psql: make query FILE=queries/q1_in_progress.sql [NOW='2026-10-01 18:00']
	@test -f "$(FILE)" || { echo "FILE must name a file in queries/" >&2; exit 2; }
	$(COMPOSE) exec -T postgres sh -c 'psql -X -v ON_ERROR_STOP=1 -v now="$(or $(NOW),2026-10-01 18:00)" -U "$$POSTGRES_USER" -d "$$POSTGRES_DB"' < "$(FILE)"

baseline: .env ## One baseline session, about 65 min on a quiet machine: RUN=baseline-YYYYMMDD SESSION=1 RATES="a b c" MIDDLE=b LOWER=47
	@test -n "$(RUN)" -a -n "$(SESSION)" -a -n "$(RATES)" -a -n "$(MIDDLE)" -a -n "$(LOWER)" || { echo "RUN, SESSION, RATES, MIDDLE and LOWER are required" >&2; exit 2; }
	scripts/baseline.sh $(RUN) $(SESSION) "$(RATES)" $(MIDDLE) $(LOWER) $(MINUTES)

baseline-report: .env ## Copy results/<RUN>/ to runs/<RUN>/ and write reports/BASELINE.md from it
	@test -d "results/$(RUN)" || { echo "RUN must name a folder in results/" >&2; exit 2; }
	mkdir -p runs && cp -R "results/$(RUN)" runs/
	$(TOOLS) python -I measure/report.py $(RUN)

reader-windows: .env ## The reader effect, about 25 min: two watched windows at RATE=2000, without and with a reader, into results/<RUN>/
	@test -n "$(RUN)" || { echo "RUN is required, e.g. RUN=reader-YYYYMMDD" >&2; exit 2; }
	scripts/window.sh $(RUN)/no-reader 2000 10 --watch
	scripts/window.sh $(RUN)/reader 2000 10 --watch --read --read-all

flush-probe: .env ## How long a flush takes beside other loads, about 1 min: writes results/<RUN>/flush-probe.json, which reader-report reads
	@test -d "results/$(RUN)" || { echo "RUN must name a folder in results/" >&2; exit 2; }
	$(TOOLS) python -I measure/flush_probe.py results/$(RUN)/flush-probe.json

reader-report: .env ## Copy results/<RUN>/ to runs/<RUN>/ and write reports/READER.md from it
	@test -d "results/$(RUN)" || { echo "RUN must name a folder in results/" >&2; exit 2; }
	mkdir -p runs && cp -R "results/$(RUN)" runs/
	$(TOOLS) python -I measure/reader_report.py $(RUN)

options-windows: .env ## Brief 02, part A, about 50 min: paced readers alone, without parallel query, and with the dispatcher index: RUN=options-YYYYMMDD
	@test -n "$(RUN)" || { echo "RUN is required, e.g. RUN=options-YYYYMMDD" >&2; exit 2; }
	scripts/options-windows.sh $(RUN)

copies-windows: .env ## Brief 02, part B, about 30 min: the view and the Parquet copy, with the dispatcher index: RUN=copies-YYYYMMDD
	@test -n "$(RUN)" || { echo "RUN is required, e.g. RUN=copies-YYYYMMDD" >&2; exit 2; }
	scripts/copies-windows.sh $(RUN)

pickup-windows: .env ## Two indexes and no copy: RUN=pickup-YYYYMMDD WINDOW=explore MINUTES=3, or WINDOW=confirm MINUTES=10
	@test -n "$(RUN)" -a -n "$(WINDOW)" || { echo "RUN and WINDOW are required" >&2; exit 2; }
	scripts/pickup-windows.sh $(RUN) $(WINDOW) $(MINUTES)

options-report: .env ## RUN=<part A> COPIES=<part B> PICKUP=<two indexes>: copy them from results/ to runs/ and write reports/OPTIONS.md from it
	@test -d "results/$(RUN)" -a -d "results/$(COPIES)" -a -d "results/$(PICKUP)" || { echo "RUN (part A), COPIES (part B) and PICKUP (two indexes) must name folders in results/" >&2; exit 2; }
	mkdir -p runs && cp -R "results/$(RUN)" "results/$(COPIES)" "results/$(PICKUP)" runs/
	$(TOOLS) python -I measure/options_report.py $(RUN) $(COPIES) $(PICKUP)

work-mem-windows: .env ## More work_mem for the dashboard, two indexes and no view, about 15 min: RUN=workmem-YYYYMMDD
	@test -n "$(RUN)" || { echo "RUN is required, e.g. RUN=workmem-YYYYMMDD" >&2; exit 2; }
	scripts/work-mem-windows.sh $(RUN)

design-windows: .env ## Session 2 on ADR-001's design, about 45 min: restarts the containers, then no reader, paced, non-stop: RUN=session2-YYYYMMDD
	@test -n "$(RUN)" || { echo "RUN is required, e.g. RUN=session2-YYYYMMDD" >&2; exit 2; }
	scripts/design-windows.sh $(RUN) $(DESIGN)

design-report: .env ## RUN=<session 2> WORKMEM=<work_mem test>: copy both from results/ to runs/ and write reports/DESIGN.md
	@test -d "results/$(RUN)" -a -d "results/$(WORKMEM)" || { echo "RUN and WORKMEM must name folders in results/" >&2; exit 2; }
	mkdir -p runs && cp -R "results/$(RUN)" "results/$(WORKMEM)" runs/
	$(TOOLS) python -I measure/design_report.py $(RUN) $(WORKMEM)

lecture-pdf: ## Print every page in docs/lectures/ to docs/pdf/<name>.pdf (headless Chromium, A4, light theme, backgrounds on)
	docker run --rm --init --ipc=host -v "$(CURDIR):/w" -w /w $(PLAYWRIGHT_IMAGE) sh -c \
	  'pip -q install --break-system-packages --root-user-action=ignore uv==0.14.0 && \
	   uv run -q --no-project --with playwright==1.66.1 python -I scripts/lecture_pdf.py'
