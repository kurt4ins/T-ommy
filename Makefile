.DEFAULT_GOAL := help
COMPOSE_DEV := docker compose -f compose.yml -f compose.dev.yml

.PHONY: help up local local-down dev down logs infra migrate seed demo demo-remove migration test lint format typecheck check schema-docs openapi eval analytics-demo frontend-install frontend-dev frontend-check frontend-mock

help: ## Show this help
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  %-18s %s\n", $$1, $$2}'

up: ## Start production services (external PostgreSQL and proxy_net)
	docker compose up --build -d --wait

local: ## Start everything locally, as before (site on http://localhost:5173, API on http://localhost:8000)
	docker compose -f compose.local.yml up --build -d --wait

local-down: ## Stop the local start (data is kept)
	docker compose -f compose.local.yml down

dev: ## Start everything with code reload
	$(COMPOSE_DEV) up --build

down: ## Stop everything (data is kept)
	docker compose down

logs: ## Follow the logs
	docker compose logs -f

infra: ## Start only PostgreSQL and Redis (for running the backend and tests from the host)
	$(COMPOSE_DEV) up -d --wait postgres redis

migrate: ## Apply migrations to the local database
	cd backend && uv run alembic upgrade head

seed: ## Fill the catalog with the sources list and the hand-verified data set (safe to repeat)
	cd backend && uv run python -m tnavigator.modules.catalog.infrastructure.seed_cli

demo: ## Add the SYNTHETIC demo set to the catalog: invented records for showing the product (safe to repeat)
	cd backend && uv run python -m tnavigator.modules.catalog.infrastructure.demo_cli

demo-remove: ## Archive every record of the synthetic demo set; verified records stay
	cd backend && uv run python -m tnavigator.modules.catalog.infrastructure.demo_cli --remove

migration: ## Create a migration from model changes: make migration m="add something"
	cd backend && uv run alembic revision --autogenerate -m "$(m)"

test: ## Run backend tests (needs PostgreSQL: make infra)
	cd backend && uv run pytest

lint: ## Lint and check formatting and module boundaries
	cd backend && uv run ruff check . && uv run ruff format --check . && uv run lint-imports

format: ## Format and autofix
	cd backend && uv run ruff format . && uv run ruff check --fix .

typecheck: ## Type-check the backend
	cd backend && uv run mypy

check: lint typecheck test ## Everything CI runs for the backend

schema-docs: ## Refresh docs/database.md from the models
	cd backend && uv run python scripts/export_schema_docs.py

openapi: ## Refresh docs/api/openapi.json and the frontend API types
	cd backend && uv run python scripts/export_openapi.py
	cd frontend && npm run gen:api

eval: ## Measure quality on the synthetic data set and write docs/evaluation/report.md (needs PostgreSQL)
	cd backend && uv run python -m evaluation

analytics-demo: ## Send demo events (is_demo=true) to PostHog by playing the synthetic set (needs PostgreSQL and TNAV_POSTHOG_API_KEY)
	cd backend && uv run python -m evaluation.analytics_demo

frontend-install: ## Install frontend dependencies
	cd frontend && npm ci

frontend-dev: ## Start the frontend on http://localhost:5173
	cd frontend && npm run dev

frontend-check: ## Lint, test, type-check and build the frontend
	cd frontend && npm run lint && npm test && npm run build

frontend-mock: ## Start the frontend on sample data, without the backend
	cd frontend && npm run dev:mock
