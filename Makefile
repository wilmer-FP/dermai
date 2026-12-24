# DermAI tasks for Linux and macOS. On Windows, use the PowerShell scripts in scripts/.
# Run `make help` for the list of targets.

VENV ?= backend/.venv
PY := $(VENV)/bin/python
TORCH_INDEX ?= https://download.pytorch.org/whl/cpu

.DEFAULT_GOAL := help
.PHONY: help install install-ml fetch-model db-up db-down migrate api worker web lint typecheck test test-frontend check

help: ## List the available targets
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-14s %s\n", $$1, $$2}'

$(PY):
	python3 -m venv $(VENV)

install: $(PY) ## Install the backend, ai module and frontend (editable, with dev tools)
	$(PY) -m pip install -e ".[dev]"
	npm ci --prefix frontend

install-ml: $(PY) ## Install PyTorch (CPU by default; set TORCH_INDEX for CUDA)
	$(PY) -m pip install --index-url $(TORCH_INDEX) -r ai/requirements.txt

fetch-model: ## Download and verify the browser ONNX model
	npm run fetch-model --prefix frontend

db-up: $(PY) ## Create .env if needed and start PostgreSQL 16 in Docker
	$(PY) scripts/init_env.py
	docker compose up -d --wait

db-down: ## Stop the PostgreSQL container (data is kept)
	docker compose stop

migrate: ## Apply the database migrations
	cd backend && $(abspath $(PY)) -m alembic upgrade head

api: ## Run the API at http://127.0.0.1:8000 (docs at /docs)
	$(PY) -m uvicorn app.main:app --app-dir backend --reload

worker: ## Run the worker that processes the analyses
	cd backend && $(abspath $(PY)) -m app.worker

web: ## Run the frontend at http://127.0.0.1:5173
	npm run dev --prefix frontend

lint: ## Lint the Python code and check migrations for blocking locks
	$(PY) -m ruff check .
	$(VENV)/bin/lockcheck backend/alembic/versions

typecheck: ## Type-check Python (mypy) and TypeScript (tsc)
	$(PY) -m mypy
	npm run typecheck --prefix frontend

test: ## Run the Python tests with coverage (PostgreSQL tests run when DATABASE_URL points to it)
	$(PY) -m pytest -rs --cov=backend/app --cov=ai --cov-report=term:skip-covered

test-frontend: ## Run the frontend tests with coverage
	npm run coverage --prefix frontend

check: lint typecheck test test-frontend ## Everything CI runs, plus the production build
	npm run build --prefix frontend
