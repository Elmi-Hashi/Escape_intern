# Basic Makefile for local dev (WSL/Linux/macOS)

SHELL := /bin/bash

PYTHON_BIN := python3
VENV := .venv
PY := $(VENV)/bin/python
PIP := $(VENV)/bin/pip

.DEFAULT_GOAL := help

help:
	@echo "make venv      Create virtual environment"
	@echo "make install   Install dependencies"
	@echo "make run       Run FastAPI server"
	@echo "make clean     Remove venv + caches"
	@echo "make doctor    Show which python/pip are being used"

check-python:
	@command -v $(PYTHON_BIN) >/dev/null 2>&1 || \
	( echo "❌ python3 not found."; \
	  echo "➡ Install Python 3 first:"; \
	  echo "   Ubuntu/WSL: sudo apt install python3 python3-venv make"; \
	  echo "   macOS: brew install python"; \
	  exit 1 )

venv: check-python $(VENV)/bin/activate

$(VENV)/bin/activate:
	$(PYTHON_BIN) -m venv $(VENV)
	$(PIP) install --upgrade pip setuptools wheel

install: venv requirements.txt
	$(PIP) install -r requirements.txt

run: venv
	$(VENV)/bin/uvicorn server:app --reload --app-dir src --host 0.0.0.0 --port 8000

doctor: venv
	@echo "python: $$($(PY) -c 'import sys; print(sys.executable)')"
	@echo "pip:    $$($(PY) -m pip --version)"
	@echo "venv:   $(VENV)"

clean:
	rm -rf $(VENV)
	rm -rf __pycache__ .pytest_cache .ruff_cache
	find . -type d -name "__pycache__" -prune -exec rm -rf {} \; 2>/dev/null || true
	find . -type f -name "*.pyc" -delete 2>/dev/null || true
