# The suite is one setting: suite/ of a release, or a checkout of the public suite (make SUITE=...).
SUITE ?= $(CURDIR)/suite
# An environment with the suite's locked packages: uv sync --frozen --no-install-project --project $(SUITE)
VENV ?= $(SUITE)/.venv
PYTHON := $(VENV)/bin/python
# The robot models: python -m ternfield.fetch_assets puts them into $(SUITE)/assets_external
export TERNFIELD_ASSETS ?= $(SUITE)/assets_external
# Needs OSMesa (Debian: libosmesa6); set LD_LIBRARY_PATH if it is not in a system directory.
export MUJOCO_GL := osmesa
export PYTHONDONTWRITEBYTECODE := 1
export PYTHONPATH := $(CURDIR):$(SUITE)
# Harbor 0.30.0: uv tool install harbor==0.30.0
HARBOR ?= harbor

.PHONY: test tasks lint release
test:
	$(PYTHON) -m pytest -q -p no:cacheprovider tests

tasks:
	$(PYTHON) make_tasks.py --out tasks

lint:
	$(HARBOR) lint tasks/*

# The folder and tarball of a release; SUITE must be a git checkout of the public suite.
RELEASE_OUT ?= build/release
release:
	SUITE=$(SUITE) PYTHON=$(PYTHON) ./release.sh $(RELEASE_OUT)
