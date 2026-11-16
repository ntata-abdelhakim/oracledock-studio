# OracleDock Studio - thin convenience wrapper around the PowerShell scripts.
# Windows users should prefer the .ps1 entry points; this file exists for
# POSIX shells (WSL/Git Bash) and for IDE task runners.
#
# Every target is safe by design: none of them deletes volumes or data.

SHELL := /bin/bash
PYTHON ?= .venv/Scripts/python.exe
COMPOSE ?= docker compose

.DEFAULT_GOAL := help
.PHONY: help env config validate up down stop status logs health init test test-all backup restore clean-pyc

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-12s %s\n", $$1, $$2}'

env: ## Create .env from the template (fails if .env already exists)
	@test ! -f .env || (echo ".env already exists; refusing to overwrite" >&2; exit 1)
	@cp .env.example .env
	@echo "Created .env - replace every __CHANGE_ME_*__ placeholder before starting."

config: ## Render and validate the compose configuration
	@$(COMPOSE) --env-file .env.example config --quiet
	@echo "compose.yaml is valid"

validate: config ## Static validation that does not touch Docker state
	@$(PYTHON) -m compileall -q tests
	@echo "python syntax OK"

up: ## Start the database and wait for health (alias: scripts/start.ps1)
	@powershell -NoProfile -ExecutionPolicy Bypass -File scripts/start.ps1

stop: ## Graceful stop, keeps container and volume (alias: scripts/stop.ps1)
	@powershell -NoProfile -ExecutionPolicy Bypass -File scripts/stop.ps1

down: ## Remove the container but KEEP the named volume (alias: scripts/stop.ps1 -Remove)
	@powershell -NoProfile -ExecutionPolicy Bypass -File scripts/stop.ps1 -Remove -Force

status: ## Show container, health, port, volume and disk status
	@powershell -NoProfile -ExecutionPolicy Bypass -File scripts/status.ps1

logs: ## Follow container logs
	@powershell -NoProfile -ExecutionPolicy Bypass -File scripts/logs.ps1 -Follow

health: ## Run the container-side health probe once
	@$(COMPOSE) exec -T oracle-free bash /opt/oracle/scripts/db/healthcheck.sh

init: ## Re-apply the idempotent schema bootstrap
	@powershell -NoProfile -ExecutionPolicy Bypass -File scripts/init.ps1

test: ## Run non-destructive tests
	@powershell -NoProfile -ExecutionPolicy Bypass -File scripts/test.ps1

test-all: ## Run all tests, including persistence (recreates the container)
	@powershell -NoProfile -ExecutionPolicy Bypass -File scripts/test.ps1 -IncludePersistence

backup: ## Create a Data Pump export in backups/
	@powershell -NoProfile -ExecutionPolicy Bypass -File scripts/backup.ps1

restore: ## Restore the newest dump into a separate schema
	@powershell -NoProfile -ExecutionPolicy Bypass -File scripts/restore.ps1

clean-pyc: ## Remove local Python caches
	@find . -type d -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null || true
