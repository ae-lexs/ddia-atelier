# Everything runs in Docker. Nothing is installed on the host.

SHELL := /bin/bash
COMPOSE := docker compose --profile tools
TOOLS := $(COMPOSE) run --rm -T -e FORCE=$(FORCE) tools

.DEFAULT_GOAL := help
.PHONY: help up down reset ps logs lock fetch-data profile

help: ## List the available commands
	@grep -E '^[a-z0-9_-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "} {printf "  make %-12s %s\n", $$1, $$2}'

.env:
	cp .env.example .env

up: .env ## Build the tools image; there is no service to start yet
	$(COMPOSE) build tools

down: ## Stop the lab's containers, keep any volume
	$(COMPOSE) down

reset: ## Stop the lab's containers and delete any volume (data/ is kept)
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
