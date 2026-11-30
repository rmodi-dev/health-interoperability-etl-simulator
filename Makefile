# =============================================================================
# Project entrypoints. Run on the VM (Linux). Secrets are generated locally.
# NOTE: recipe lines MUST start with a TAB (enforced by .editorconfig).
# =============================================================================
.DEFAULT_GOAL := help
SHELL := /bin/bash

# ---------------------------------------------------------------------------
.PHONY: help bootstrap env test test-unit test-integration lint format check db-up db-down db-logs db-shell db-clean db-migrate db-migrate-check db-history

help: ## Show available targets
	@awk 'BEGIN {FS = ":.*?## "} /^[a-zA-Z_-]+:.*?## / {printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)

bootstrap: env ## Create .venv from the lock (idempotent)
	@uv sync

env: ## Generate .env from template with real random secrets (once)
	@if [ ! -f .env ]; then \
	  cp .env.example .env && chmod 600 .env; \
	  sed -i "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$$(openssl rand -hex 16)|" .env; \
	  sed -i "s|^API_KEY=.*|API_KEY=$$(openssl rand -hex 32)|" .env; \
	  echo "Created .env (mode 600) with generated secrets."; \
	else \
	  echo ".env already exists - leaving it untouched."; \
	fi

test: ## Run the test suite
	@uv run pytest -q

test-unit: ## Run only unit tests (no database required)
	@uv run pytest -q -m "not integration"

test-integration: ## Run only integration tests (requires make db-up)
	@uv run pytest -q -m integration

lint: ## Lint only (no autofix)
	@uv run ruff check .

format: ## Auto-format
	@uv run ruff format .

check: lint test ## Lint + test

db-up: ## Start Postgres (detached) and wait for healthy
	@docker compose up -d postgres
	@echo "Waiting for healthcheck..."; \
	 for i in $$(seq 1 30); do \
	   st=$$(docker inspect --format '{{.State.Health.Status}}' interop-postgres 2>/dev/null || echo starting); \
	   [ "$$st" = "healthy" ] && { echo "postgres healthy"; exit 0; }; \
	   sleep 2; \
	 done; \
	 echo "postgres NOT healthy after 60s" >&2; exit 1

db-down: ## Stop services (keep data volume)
	@docker compose down

db-logs: ## Tail Postgres logs
	@docker compose logs -f postgres

db-shell: ## Open psql inside the container
	@docker compose exec -T postgres sh -c 'psql -U "$$POSTGRES_USER" -d "$$POSTGRES_DB"'

db-clean: ## Stop and DELETE the data volume (destructive)
	@docker compose down -v

db-migrate: ## Apply Alembic migrations to the real interop database
	@uv run alembic upgrade head

db-migrate-check: ## Fail if models and the migrated database disagree
	@uv run alembic check

db-history: ## Show migration history
	@uv run alembic history --verbose

feed: ## Run the synthetic HL7 simulator (requires make db-up + listener)
	@uv run python -m health_interop.simulator.hl7_feed --host 127.0.0.1 --port 2575 --count 10 --seed 42

run-pipeline: ## Run the ETL pipeline on pending staged results
	@uv run python -m health_interop.cli

up: ## Start the full stack (postgres + MLLP listener + API)
	@docker compose up -d

down: ## Stop the full stack (keep data volume)
	@docker compose down

logs: ## Tail stack logs
	@docker compose logs -f

ps: ## Show stack status
	@docker compose ps

funnel-up: ## Expose API publicly via Tailscale Funnel (persistent --bg)
	@echo "Checking Tailscale login..."
	@tailscale status >/dev/null 2>&1 || (echo "ERROR: not logged in. Run 'sudo tailscale login'." && exit 1)
	@echo "Checking API is reachable on 127.0.0.1:8000..."
	@curl -s http://127.0.0.1:8000/health >/dev/null 2>&1 || (echo "ERROR: API not up. Run 'make up' first." && exit 1)
	@echo "Enabling persistent Funnel on port 8000..."
	@tailscale funnel --bg 8000
	@echo "Public URL:"
	@tailscale serve status | grep -oE 'https://[a-zA-Z0-9.-]+\.ts\.net' | head -1 || echo "URL not found; run 'tailscale serve status' manually."

funnel-down: ## Stop Tailscale Funnel on port 8000
	@tailscale funnel 8000 off
	@echo "Funnel on port 8000 stopped."

funnel-reset: ## Clear ALL Tailscale funnel configuration
	@tailscale funnel reset
	@echo "All funnel configuration cleared."

# --- Backup & Restore ---
BACKUP_DIR := ./backups

db-backup: ## Backup Postgres to ./backups (timestamped)
	@mkdir -p $(BACKUP_DIR)
	@echo "Dumping database..."
	@docker exec interop-postgres pg_dump -U interop -d interop > $(BACKUP_DIR)/backup-$(shell date +%Y%m%d-%H%M%S).sql
	@echo "Backup complete. Files in $(BACKUP_DIR):"
	@ls -lh $(BACKUP_DIR)

db-restore: ## Restore Postgres from a backup (Usage: make db-restore FILE=./backups/backup-xxx.sql)
	@if [ -z "$(FILE)" ]; then echo "ERROR: Usage: make db-restore FILE=./backups/backup-xxx.sql"; exit 1; fi
	@if [ ! -f "$(FILE)" ]; then echo "ERROR: File $(FILE) not found"; exit 1; fi
	@echo "Restoring from $(FILE)..."
	@cat $(FILE) | docker exec -i interop-postgres psql -U interop -d interop
	@echo "Restore complete."
