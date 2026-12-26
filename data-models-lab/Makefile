# Everything runs in Docker. Nothing is installed on the host.

SHELL := /bin/bash
COMPOSE := docker compose
TOOLS := $(COMPOSE) run --rm -T -e FORCE=$(FORCE) tools
# Credentials for the shells come from .env, read inside each container.
DB_EXEC := $(COMPOSE) exec

.DEFAULT_GOAL := help
.PHONY: help up down reset psql mongosh cypher-shell fetch-data load-raw profile migrate ingest spike lock ps query results-postgres mongo-load mongo-query results-mongo neo4j-load cypher-query results-all

help: ## List the available commands
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "} {printf "  make %-13s %s\n", $$1, $$2}'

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

psql: ## Open psql in the Postgres container
	$(DB_EXEC) postgres sh -c 'psql -U "$$POSTGRES_USER" -d "$$POSTGRES_DB"'

query: ## Run a SQL file as-is with psql in the Postgres container, stopping at the first error: make query FILE=queries/q1.sql
	@if [ -z "$(FILE)" ]; then echo "make query: FILE is not set. Usage: make query FILE=queries/<name>.sql" >&2; exit 2; fi
	@if [ ! -f "$(FILE)" ]; then echo "make query: $(FILE) does not exist (paths are relative to data-models-lab/)" >&2; exit 2; fi
	$(DB_EXEC) -T postgres sh -c 'psql -X -v ON_ERROR_STOP=1 -U "$$POSTGRES_USER" -d "$$POSTGRES_DB"' < "$(FILE)"

results-postgres: ## Run every queries/q*.sql cold and warm (logs/queries/postgres/) and write queries/RESULTS-postgres.md
	scripts/run-queries.sh postgres
	$(TOOLS) python -I tools/lab/results_postgres.py

mongo-load: .env ## Rebuild the MongoDB collections (artworks, constituents, parties) from core.* and index them
	$(TOOLS) python -I ingest/core_to_mongo.py

mongo-query: ## Run a mongosh script with --file in the MongoDB container: make mongo-query FILE=queries/mongo/m1_one_artwork.js
	@if [ -z "$(FILE)" ]; then echo "make mongo-query: FILE is not set. Usage: make mongo-query FILE=queries/mongo/<name>.js" >&2; exit 2; fi
	@if [ ! -f "$(FILE)" ]; then echo "make mongo-query: $(FILE) does not exist (paths are relative to data-models-lab/)" >&2; exit 2; fi
	@$(COMPOSE) cp "$(FILE)" mongo:/tmp/query.js
	$(DB_EXEC) -T mongo sh -c 'mongosh --quiet -u "$$MONGO_INITDB_ROOT_USERNAME" -p "$$MONGO_INITDB_ROOT_PASSWORD" --authenticationDatabase admin museum --file /tmp/query.js'

results-mongo: .env ## Run every queries/mongo file cold and warm (logs/queries/mongo/) and write queries/RESULTS-mongo.md
	scripts/run-queries.sh mongo
	$(TOOLS) python -I tools/lab/results_mongo.py

neo4j-load: .env ## Rebuild the Neo4j database from core.* (CSV export, neo4j-admin import, constraints, indexes, count check)
	@set -o pipefail; scripts/neo4j-load.sh

cypher-query: ## Run a Cypher file with cypher-shell in the Neo4j container: make cypher-query FILE=queries/cypher/c1_one_artwork.cypher
	@if [ -z "$(FILE)" ]; then echo "make cypher-query: FILE is not set. Usage: make cypher-query FILE=queries/cypher/<name>.cypher" >&2; exit 2; fi
	@if [ ! -f "$(FILE)" ]; then echo "make cypher-query: $(FILE) does not exist (paths are relative to data-models-lab/)" >&2; exit 2; fi
	@$(COMPOSE) cp "$(FILE)" neo4j:/tmp/query.cypher >/dev/null
	$(DB_EXEC) -T neo4j sh -c 'cypher-shell -u neo4j -p "$${NEO4J_AUTH#neo4j/}" --format verbose --fail-fast -f /tmp/query.cypher'

results-all: .env ## The one protocol: every query file in all three stores, 1 cold + 10 warm runs (logs/protocol/), then queries/RESULTS-all.md
	scripts/run-protocol.sh
	$(TOOLS) python -I tools/lab/results_all.py

mongosh: ## Open mongosh in the MongoDB container
	$(DB_EXEC) mongo sh -c 'mongosh -u "$$MONGO_INITDB_ROOT_USERNAME" -p "$$MONGO_INITDB_ROOT_PASSWORD"'

cypher-shell: ## Open cypher-shell in the Neo4j container
	$(DB_EXEC) neo4j sh -c 'cypher-shell -u neo4j -p "$${NEO4J_AUTH#neo4j/}"'

fetch-data: .env ## Download MetObjects.csv and the Chicago dump into data/raw/ (FORCE=1 to download again)
	$(TOOLS) python -I tools/lab/fetch.py

load-raw: .env ## Load MetObjects.csv into raw.met_objects (all text) and check the row count
	$(TOOLS) python -I tools/lab/load_raw.py

profile: .env ## Profile the raw files and write PROFILE.md
	$(TOOLS) python -I tools/lab/profile.py

migrate: .env ## Apply postgres/migrations/*.sql in order, each once (recorded in public.schema_migrations)
	$(TOOLS) python -I tools/lab/migrate.py

ingest: .env ## Load raw.met_objects into core.* and write INGEST.md (loads the raw table first if it is missing)
	$(TOOLS) python -I ingest/met_to_core.py

spike: .env ## Re-run the constituent ID spike (cached API answers; fetches only failed ones)
	$(TOOLS) python -I tools/lab/spike_constituents.py

lock: ## Re-resolve tools/uv.lock after editing tools/pyproject.toml
	docker run --rm -v "$(CURDIR)/tools:/w" -w /w python:3.15.3-slim-trixie \
	  sh -c 'pip -q install --root-user-action=ignore uv==0.14.0 && uv lock'
