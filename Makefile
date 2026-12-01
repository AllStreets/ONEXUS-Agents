# Baseline build and test harness for the Python pipeline.
# Requires Python >= 3.12 on PATH (override with `make PYTHON=python3.13 ...`).

PYTHON ?= python3
VENV   ?= .venv
VPY    := $(VENV)/bin/python

.PHONY: build test clean-build

# Build from a clean checkout: create a venv, install the package with dev
# extras, build the wheel into dist/, and validate the whole catalog.
build: $(VENV)/.installed
	$(VPY) -m pip wheel --no-deps --wheel-dir dist .
	$(VENV)/bin/onexus-agents-validate

$(VENV)/.installed: pyproject.toml
	$(PYTHON) -c 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else "Python >= 3.12 required")'
	test -x $(VPY) || $(PYTHON) -m venv $(VENV)
	$(VPY) -m pip install --upgrade pip
	$(VPY) -m pip install -e ".[dev]"
	touch $@

# Run the test suite; pytest exits non-zero on any failure.
test: $(VENV)/.installed
	$(VPY) -m pytest -q tests

clean-build:
	rm -rf dist build $(VENV)/.installed
