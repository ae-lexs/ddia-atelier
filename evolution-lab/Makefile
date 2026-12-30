# Everything runs in Docker. Nothing is installed on the host.

SHELL := /bin/bash
COMPOSE := docker compose --profile tools
# Which version of the code a writer or a reader runs, and which stored version it reads.
export SCHEMA ?= v1
export STORED ?= 1
# The folder in runs/ that the grid writes and its report reads.
RUN ?= direct-change-20261229
TOOLS := $(COMPOSE) run --rm -T -e FORCE=$(FORCE) tools

.DEFAULT_GOAL := help
.PHONY: help up down reset ps logs lock fetch-data profile estimate write read golden check-golden check-v1 direct-change direct-change-report

help: ## List the available commands
	@grep -E '^[a-z0-9_-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "} {printf "  make %-12s %s\n", $$1, $$2}'

.env:
	cp .env.example .env

up: .env ## Start Postgres, wait until healthy, and build the tools image
	$(COMPOSE) up -d --wait postgres
	$(COMPOSE) build tools

down: ## Stop Postgres, keep its volume
	$(COMPOSE) down

reset: ## Stop Postgres and delete its volume (data/ is kept)
	$(COMPOSE) down -v

ps: ## Show the lab's containers
	$(COMPOSE) ps

logs: ## Follow the containers' logs
	$(COMPOSE) logs -f

lock: ## Re-resolve tools/uv.lock after editing tools/pyproject.toml
	docker run --rm -v "$(CURDIR)/tools:/w" -w /w python:3.15.3-slim-trixie \
	  sh -c 'pip -q install --root-user-action=ignore uv==0.14.0 && uv lock'

fetch-data: .env ## Download May, June and July 2026 into data/raw/ (about 200 MB), checked against ingest/sources.json (FORCE=1 downloads again)
	$(TOOLS) python -I ingest/fetch.py

profile: .env ## Profile the raw files and write reports/PROFILE.md
	$(TOOLS) python -I ingest/profile.py

estimate: .env ## Time and disk for version 1 and three variants, from a 600,000-row sample; writes results/estimate.json
	$(TOOLS) python -m measure.estimate

write: .env ## Run the writer over every source row: SCHEMA=v1, or a, b, c for the variants
	$(TOOLS) python -m service.writer

read: .env ## Run the reader's report: SCHEMA=v1 is the reader's version, STORED=1 or 2 the stored version; writes results/
	$(TOOLS) python -m service.reader

golden: .env ## Pick the golden records from the source and write golden/v1.json (already committed)
	$(TOOLS) python -m service.golden make

check-golden: .env ## Read the golden records with SCHEMA=v1 and compare with the expected values
	$(TOOLS) python -m service.golden

check-v1: .env ## Compare version 1's report with the source, per day and to the cent; writes reports/VERSION-1.md
	$(TOOLS) python -m service.check_version_1

direct-change: .env ## The grid, twice, over every record, into runs/<RUN>/, then reports/DIRECT-CHANGE.md
	$(COMPOSE) run --rm -T -e RUN=$(RUN) tools python -m measure.grid
	$(MAKE) direct-change-report

direct-change-report: .env ## Only the report, from the committed runs/<RUN>/
	$(COMPOSE) run --rm -T -e RUN=$(RUN) tools python -m measure.direct_change_report
