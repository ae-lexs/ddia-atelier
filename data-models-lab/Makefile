# Everything runs in Docker. Nothing is installed on the host.

SHELL := /bin/bash
COMPOSE := docker compose
TOOLS := $(COMPOSE) run --rm -T -e FORCE=$(FORCE) tools
# Credentials for the shells come from .env, read inside each container.
DB_EXEC := $(COMPOSE) exec
# Headless Chromium for the lecture PDFs: the figures are drawn by JavaScript.
# The image ships the browsers, not the Python package: lecture-pdf adds playwright at the same version.
PLAYWRIGHT_IMAGE := mcr.microsoft.com/playwright/python:v1.66.1-noble

.DEFAULT_GOAL := help
.PHONY: help up down reset ps logs psql mongosh cypher-shell query fetch-data profile profile-aic migrate ingest ingest-met-raw ingest-aic-raw ingest-aic reparse-credit ingest-met spike-met project project-mongo project-neo4j project-artwork_doc check-artwork_doc-vs-mongo results-all ledger-event lecture-pdf lock

help: ## List the available commands
	@grep -E '^[a-z0-9_-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "} {printf "  make %-20s %s\n", $$1, $$2}'

.env:
	cp .env.example .env

up: .env ## Start Postgres, MongoDB and Neo4j, wait until healthy (Neo4j browser http://127.0.0.1:7474); output also in logs/up-<UTC time>.log
	@set -o pipefail; mkdir -p logs; log=logs/up-$$(date -u +%Y%m%dT%H%M%SZ).log; echo "logging to $$log"; \
	{ $(COMPOSE) up -d --wait postgres mongo neo4j && $(COMPOSE) build tools; } 2>&1 | tee "$$log"; \
	status=$$?; echo "exit $$status" >> "$$log"; exit $$status

down: ## Stop the databases, keep their volumes
	$(COMPOSE) down

reset: ## Stop the databases and delete their volumes
	$(COMPOSE) down -v

ps: ## Show the services and their health
	$(COMPOSE) ps

logs: ## Follow the logs of the three databases
	$(COMPOSE) logs -f

psql: ## Open psql in the Postgres container
	$(DB_EXEC) postgres sh -c 'psql -U "$$POSTGRES_USER" -d "$$POSTGRES_DB"'

query: ## Run one query file in its store, chosen by extension (.sql psql, .js mongosh, .cypher cypher-shell): make query FILE=queries/postgres/q1_one_artwork.sql
	@if [ -z "$(FILE)" ]; then echo "make query: FILE is not set. Usage: make query FILE=queries/<store>/<name>.<sql|js|cypher>" >&2; exit 2; fi
	@if [ ! -f "$(FILE)" ]; then echo "make query: $(FILE) does not exist (paths are relative to data-models-lab/)" >&2; exit 2; fi
	@case "$(FILE)" in \
	  *.sql)    $(DB_EXEC) -T postgres sh -c 'psql -X -v ON_ERROR_STOP=1 -U "$$POSTGRES_USER" -d "$$POSTGRES_DB"' < "$(FILE)" ;; \
	  *.js)     $(COMPOSE) cp "$(FILE)" mongo:/tmp/query.js && \
	            $(DB_EXEC) -T mongo sh -c 'mongosh --quiet -u "$$MONGO_INITDB_ROOT_USERNAME" -p "$$MONGO_INITDB_ROOT_PASSWORD" --authenticationDatabase admin museum --file /tmp/query.js' ;; \
	  *.cypher) $(COMPOSE) cp "$(FILE)" neo4j:/tmp/query.cypher >/dev/null && \
	            $(DB_EXEC) -T neo4j sh -c 'cypher-shell -u neo4j -p "$${NEO4J_AUTH#neo4j/}" --format verbose --fail-fast -f /tmp/query.cypher' ;; \
	  *)        echo "make query: $(FILE) is not .sql, .js or .cypher" >&2; exit 2 ;; \
	esac

project: project-mongo project-neo4j project-artwork_doc ## Rebuild every projection of core.*: MongoDB, Neo4j, core.artwork_doc

project-artwork_doc: .env ## Rebuild core.artwork_doc (migration 005) shadow-then-swap (ADR-002): build artwork_doc_new beside it, check it against core.*, rename it into place; output in logs/project-artwork_doc.log
	@set -o pipefail; mkdir -p logs; $(DB_EXEC) -T postgres sh -c 'psql -X -v ON_ERROR_STOP=1 -U "$$POSTGRES_USER" -d "$$POSTGRES_DB"' < projection/core_to_artwork_doc.sql | tee logs/project-artwork_doc.log
	$(TOOLS) python -I projection/check_artwork_doc.py artwork_doc_new
	@set -o pipefail; mkdir -p logs; $(DB_EXEC) -T postgres sh -c 'psql -X -v ON_ERROR_STOP=1 -U "$$POSTGRES_USER" -d "$$POSTGRES_DB"' < projection/artwork_doc_swap.sql | tee -a logs/project-artwork_doc.log

check-artwork_doc-vs-mongo: .env ## Optional: compare core.artwork_doc with Mongo's artworks (needs make project-mongo)
	$(TOOLS) python -I projection/check_artwork_doc_vs_mongo.py

project-mongo: .env ## Rebuild the MongoDB collections (artworks, constituents, parties) from core.* and index them
	$(TOOLS) python -I projection/core_to_mongo.py

project-neo4j: .env ## Rebuild the Neo4j database from core.* (CSV export, neo4j-admin import, constraints, indexes, count check)
	@set -o pipefail; projection/core_to_neo4j.sh

results-all: .env ## The one protocol: every query file in all three stores, 1 cold + 10 warm runs (logs/protocol/), then reports/RESULTS-all.md
	scripts/run-protocol.sh
	$(TOOLS) python -I tools/lab/results_all.py

ledger-event: .env ## One measured schema change: readers run Q1 every 100 ms while CMD runs (logs/ledger/): make ledger-event EVENT=d5-postgres READERS=pg_doc,pg_core CMD="make migrate"
	@test -n "$(EVENT)" -a -n "$(READERS)" -a -n "$(CMD)" || { echo "EVENT, READERS and CMD are required" >&2; exit 2; }
	scripts/ledger-event.sh $(EVENT) $(READERS) $(CMD)

lecture-pdf: ## Print every page in docs/lectures/ to docs/pdf/<name>.pdf (headless Chromium, A4, light theme, backgrounds on)
	docker run --rm --init --ipc=host -v "$(CURDIR):/w" -w /w $(PLAYWRIGHT_IMAGE) sh -c \
	  'pip -q install --break-system-packages --root-user-action=ignore uv==0.14.0 && \
	   uv run -q --no-project --with playwright==1.66.1 python -I scripts/lecture_pdf.py'

mongosh: ## Open mongosh in the MongoDB container
	$(DB_EXEC) mongo sh -c 'mongosh -u "$$MONGO_INITDB_ROOT_USERNAME" -p "$$MONGO_INITDB_ROOT_PASSWORD"'

cypher-shell: ## Open cypher-shell in the Neo4j container
	$(DB_EXEC) neo4j sh -c 'cypher-shell -u neo4j -p "$${NEO4J_AUTH#neo4j/}"'

fetch-data: .env ## Download MetObjects.csv and the Chicago dump into data/raw/ (FORCE=1 to download again)
	$(TOOLS) python -I ingest/fetch.py

profile: .env ## Profile the raw files and write reports/PROFILE.md
	$(TOOLS) python -I ingest/profile.py

profile-aic: .env ## Profile raw.aic_* against core.* and write reports/PROFILE-aic.md (needs make ingest-aic-raw and make ingest-met)
	$(TOOLS) python -I ingest/aic_profile.py

migrate: .env ## Apply postgres/migrations/*.sql in order, each once (recorded in public.schema_migrations)
	$(TOOLS) python -I tools/lab/migrate.py

ingest: ingest-met ingest-aic ## Load every source into core.*: the Met, then Chicago

ingest-met-raw: .env ## Land MetObjects.csv in raw.met_objects (all text) and check the row count
	$(TOOLS) python -I ingest/met_to_raw.py

ingest-aic-raw: .env ## Land the Chicago dump in raw.aic_* (one jsonb per record, no description, no places); record counts in data/raw/MANIFEST.json
	$(TOOLS) python -I ingest/aic_to_raw.py

ingest-aic: .env ## Replace Chicago's rows in core.* from raw.aic_* (brief 05b, D1-D7); write reports/INGEST-aic.md (lands the raw tables first if any is missing)
	$(TOOLS) python -I ingest/aic_to_core.py

reparse-credit: .env ## Reparse stored credit lines with the current parser (brief 05b, D3); write reports/REPARSE-credit.md
	$(TOOLS) python -I ingest/reparse_credit.py met aic

ingest-met: .env ## Replace the Met's rows in core.* from raw.met_objects (other sources untouched); write reports/INGEST-met.md (lands the raw table first if it is missing)
	$(TOOLS) python -I ingest/met_to_core.py

spike-met: .env ## Re-run the Met constituent ID spike (cached API answers; fetches only failed ones)
	$(TOOLS) python -I tools/lab/met_constituent_id_spike.py

lock: ## Re-resolve tools/uv.lock after editing tools/pyproject.toml
	docker run --rm -v "$(CURDIR)/tools:/w" -w /w python:3.15.3-slim-trixie \
	  sh -c 'pip -q install --root-user-action=ignore uv==0.14.0 && uv lock'
