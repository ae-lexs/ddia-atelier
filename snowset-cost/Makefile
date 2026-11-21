# Everything runs in Docker. Nothing is installed on the host.

UV_IMAGE := ghcr.io/astral-sh/uv:0.9.5-python3.12-bookworm-slim
# One-off uv container for editing pyproject.toml / uv.lock (no venv needed for that).
UV := docker run --rm -v $(CURDIR):/work -w /work -e UV_PROJECT_ENVIRONMENT=/tmp/venv $(UV_IMAGE) uv

ARCHIVE := data/snowset-main.parquet.tar.gz
ARCHIVE_URL := https://www.cs.cornell.edu/~midhul/snowset/snowset-main.parquet.tar.gz

.DEFAULT_GOAL := help
.PHONY: help build up down restart logs shell sql python run download extract add remove lock clean

help: ## List the available commands
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "} {printf "  make %-10s %s\n", $$1, $$2}'

build: ## Build the image from pyproject.toml + uv.lock
	docker compose build

up: ## Start JupyterLab at http://127.0.0.1:8888/lab
	docker compose up -d --build
	@echo "JupyterLab: http://127.0.0.1:8888/lab"

down: ## Stop JupyterLab
	docker compose down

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

download: ## Download the Snowset Parquet archive (8.2 GB, resumable)
	mkdir -p data
	curl -fL -C - --retry 5 --retry-delay 5 -o $(ARCHIVE) $(ARCHIVE_URL)

extract: ## Unpack the archive into data/ (run once after download)
	docker compose run --rm lab tar -xzf $(ARCHIVE) -C data

add: ## Add a dependency: make add PKG=name==version
	$(UV) add --no-sync "$(PKG)"
	docker compose build

remove: ## Remove a dependency: make remove PKG=name
	$(UV) remove --no-sync "$(PKG)"
	docker compose build

lock: ## Regenerate uv.lock from pyproject.toml
	$(UV) lock

clean: ## Stop everything and delete the image (keeps data/)
	docker compose down --rmi local
