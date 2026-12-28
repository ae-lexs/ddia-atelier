# Everything runs in Docker. Nothing is installed on the host.

SHELL := /bin/bash
COMPOSE := docker compose
TOOLS := $(COMPOSE) run --rm -T -e FORCE=$(FORCE) tools

.DEFAULT_GOAL := help
.PHONY: help up down reset ps logs psql lock fetch-data profile

help: ## List the available commands
	@grep -E '^[a-z0-9_-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "} {printf "  make %-16s %s\n", $$1, $$2}'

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
