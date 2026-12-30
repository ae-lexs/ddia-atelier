# Everything runs in Docker. Nothing is installed on the host.

SHELL := /bin/bash
COMPOSE := docker compose --profile tools
# Which version of the code a writer or a reader runs, and which stored version it reads.
export SCHEMA ?= v1
export STORED ?= 1
# The folder in runs/ that the grid writes and its report reads.
RUN ?= direct-change-20261229
# The same for the change in steps, and how many warm runs each timing has.
STEPS_RUN ?= change-in-steps-20261230
WARM ?= 10
# What check-schema checks: steps, or a, b, c, wrong-unit-new, wrong-unit-old.
CANDIDATE ?= steps
TOOLS := $(COMPOSE) run --rm -T -e FORCE=$(FORCE) tools

.DEFAULT_GOAL := help
.PHONY: help up down reset ps logs lock fetch-data profile estimate write read golden check-golden check-v1 direct-change direct-change-report check-schema check-schema-proof steps costs steps-report

help: ## List the available commands
	@grep -E '^[a-z0-9_-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "} {printf "  make %-20s %s\n", $$1, $$2}'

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

check-schema: .env ## Check a schema change before it ships: buf, golden records both ways, both forms agree. CANDIDATE=steps, or a, b, c, wrong-unit-new, wrong-unit-old
	$(TOOLS) python -m service.check_schema $(CANDIDATE)

check-schema-proof: .env ## Run check-schema on every candidate: the steps must pass and the rest must fail
	$(COMPOSE) run --rm -T -e RUN=$(STEPS_RUN) tools python -m service.check_schema prove

steps: .env ## Change C in steps, twice, over every record: each step, half-moved state and rollback, into runs/<STEPS_RUN>/
	$(COMPOSE) run --rm -T -e RUN=$(STEPS_RUN) tools python -m measure.steps

# Session 2 runs the cells in reverse, so that no form always goes first. Each cell starts with a restarted Postgres.
COST := $(COMPOSE) run --rm -T -e RUN=$(STEPS_RUN) -e WARM=$(WARM) tools python -m measure.costs
costs: .env ## Time and disk for each form, one month, two sessions of 1 cold and WARM=10 warm runs, into runs/<STEPS_RUN>/costs/
	set -eo pipefail; cells=("write v1" "write both" "write new" "read v1 v1" "read v1 both" "read both both" "read new both"); \
	for s in 1 2; do for i in 0 1 2 3 4 5 6; do \
	  c=$${cells[$$((s == 1 ? i : 6 - i))]}; \
	  $(COMPOSE) restart postgres >/dev/null 2>&1; $(COMPOSE) up -d --wait postgres >/dev/null 2>&1; \
	  $(COST) $$c $$s 2>&1 | grep -v ' Container '; \
	done; done

steps-report: .env ## Write reports/STEPS.md from the committed runs/<STEPS_RUN>/
	$(COMPOSE) run --rm -T -e RUN=$(STEPS_RUN) tools python -m measure.steps_report
