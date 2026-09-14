# Top-level convenience targets. test-all covers all three Python apps.

CORE := apps/core

.PHONY: help install dev test test-all lint format typecheck check pre-commit-install clean

help:
	@echo "Targets:"
	@echo "  install            install core deps via uv"
	@echo "  dev                run jarvis-core with reload"
	@echo "  test               run pytest"
	@echo "  test-all           run core, host and TUI tests with isolated data"
	@echo "  lint               ruff check"
	@echo "  format             ruff format"
	@echo "  typecheck          mypy --strict"
	@echo "  check              lint + typecheck + test"
	@echo "  pre-commit-install install git hooks"
	@echo "  clean              remove caches and venvs"

install:
	cd $(CORE) && uv sync --extra dev

dev:
	cd $(CORE) && uv run uvicorn jarvis_core.app:app --reload --host 127.0.0.1 --port 8765

test:
	cd $(CORE) && uv run pytest

test-all:
	python3 scripts/check_apps.py

lint:
	cd $(CORE) && uv run ruff check .

format:
	cd $(CORE) && uv run ruff format .

typecheck:
	cd $(CORE) && uv run mypy

check: lint typecheck test

pre-commit-install:
	pre-commit install

clean:
	find . -type d \( -name __pycache__ -o -name .pytest_cache -o -name .mypy_cache -o -name .ruff_cache \) -exec rm -rf {} + 2>/dev/null || true
	rm -rf $(CORE)/.venv $(CORE)/dist $(CORE)/build $(CORE)/*.egg-info
