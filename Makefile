# Repo-wide targets. Each lab has its own Makefile. Everything runs in Docker.

PYTHON_IMAGE := python:3.15.3-slim-trixie

.DEFAULT_GOAL := help
.PHONY: help check-labs

help: ## List the available commands
	@grep -E '^[a-z0-9_-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "} {printf "  make %-12s %s\n", $$1, $$2}'

check-labs: ## Check that every lab follows docs/lab-template.md: sections, Start here, walkthrough, make targets, links
	@docker run --rm --network none -v "$(CURDIR):/w:ro" -w /w $(PYTHON_IMAGE) python -I scripts/check_labs.py
