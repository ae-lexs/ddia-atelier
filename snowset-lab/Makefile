# Everything runs in Docker. Nothing is installed on the host.

UV_IMAGE := ghcr.io/astral-sh/uv:0.9.5-python3.12-bookworm-slim
# One-off uv container for editing pyproject.toml / uv.lock (no venv needed for that).
UV := docker run --rm -v $(CURDIR):/work -w /work -e UV_PROJECT_ENVIRONMENT=/tmp/venv $(UV_IMAGE) uv

CURL_IMAGE := curlimages/curl:8.17.0
ARCHIVE := data/snowset-main.parquet.tar.gz
ARCHIVE_URL := https://www.cs.cornell.edu/~midhul/snowset/snowset-main.parquet.tar.gz

.DEFAULT_GOAL := help
.PHONY: help build up down reset restart ps logs shell sql python run fetch-data extract add remove lock

help: ## List the available commands
	@grep -E '^[a-z0-9_-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "} {printf "  make %-10s %s\n", $$1, $$2}'

build: ## Build the image from pyproject.toml + uv.lock
	docker compose build

up: ## Start JupyterLab at http://127.0.0.1:8888/lab
	docker compose up -d --build
	@echo "JupyterLab: http://127.0.0.1:8888/lab"

down: ## Stop JupyterLab; keeps data/ and the image
	docker compose down

reset: ## Stop, delete the image and DuckDB's spill folder .tmp/; keeps data/
	docker compose run --rm --no-deps lab rm -rf /work/.tmp
	docker compose down --rmi local --volumes

ps: ## Show the container
	docker compose ps

restart: down up ## Restart JupyterLab

logs: ## Follow the JupyterLab logs
	docker compose logs -f lab

shell: ## Open a bash shell in the container
	docker compose run --rm lab bash

sql: ## Open the DuckDB CLI (in-memory); or run a file: make sql FILE=sql/foo.sql
	docker compose run --rm lab duckdb $(if $(FILE),-f $(FILE))

python: ## Open a Python REPL
	docker compose run --rm lab python

run: ## Run a script: make run SCRIPT=scripts/foo.py
	docker compose run --rm lab python $(SCRIPT)

fetch-data: ## Download the Snowset Parquet archive (8.2 GB, resumable), with curl in a container
	mkdir -p data
	docker run --rm -v "$(CURDIR)/data:/data" -w /data $(CURL_IMAGE) \
	  -fL -C - --retry 5 --retry-delay 5 -o $(notdir $(ARCHIVE)) $(ARCHIVE_URL)

extract: ## Unpack the archive into data/ (run once after fetch-data)
	docker compose run --rm lab tar -xzf $(ARCHIVE) -C data

add: ## Add a dependency: make add PKG=name==version
	$(UV) add --no-sync "$(PKG)"
	docker compose build

remove: ## Remove a dependency: make remove PKG=name
	$(UV) remove --no-sync "$(PKG)"
	docker compose build

lock: ## Regenerate uv.lock from pyproject.toml
	$(UV) lock
