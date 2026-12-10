# Cross-platform Makefile: recipes only call `uv` and `docker compose`, so they run
# the same from cmd.exe, PowerShell (GNU make for Windows) or bash.
# Usage: make <target> [ARGS="..."]

ARGS ?=
COMPOSE = docker compose
PY = uv run python

.PHONY: help install env up down reset wait psql ref seed seed-files profile vault er er-eval graph viz pipeline check-data app test test-unit lint fmt

help:
	@echo Targets:
	@echo   install   - uv sync + pre-commit hooks
	@echo   up        - start PostgreSQL+AGE and wait until ready
	@echo   down      - stop containers, keep data
	@echo   reset     - stop containers AND delete the data volume (re-runs sql/init)
	@echo   psql      - psql shell as admin
	@echo   ref       - download the Belgian postcode reference (once)
	@echo   seed      - generate synthetic data and load stg/ext/truth  [ARGS="--profile full --seed 7"]
	@echo   seed-files- generate files only, no database
	@echo   profile   - volumes, fraud mix, distributions, observed noise of the last run
	@echo   vault     - load stg/ext into the raw + business vault       [ARGS=--rebuild]
	@echo   er        - entity resolution (persons, addresses, vehicles...)
	@echo   er-eval   - ER back-test against the ground truth -> reports/er_eval.md
	@echo   graph     - rebuild the AGE fraud graph from er + vault
	@echo   viz       - HTML view of the neighbourhood of one node, in reports/viz  [ARGS="--claim CL-2023-000012 --hops 2 --open"]
	@echo   pipeline  - run all batch jobs (vault + er + graph)          [ARGS=--rebuild]
	@echo   check-data- every injected pattern and legit trap is in the graph, by its ids  [ARGS="--scenario SC03 --verbose"]
	@echo   app       - start the Streamlit app                          [phase 7]
	@echo   test      - all tests (needs make up)
	@echo   test-unit - tests that do not need the database
	@echo   lint      - ruff check + format check

install:
	uv sync
	uv run pre-commit install
	$(PY) data_gen/reference/fetch_localities.py

env:
	@$(PY) -m core.devtools ensure-env

up: env
	$(COMPOSE) up -d
	$(PY) -m core.devtools wait-db

down:
	$(COMPOSE) down

reset:
	$(COMPOSE) down -v

wait:
	$(PY) -m core.devtools wait-db

psql:
	$(COMPOSE) exec postgres sh -c "psql -U $$POSTGRES_USER -d $$POSTGRES_DB"

ref:
	$(PY) data_gen/reference/fetch_localities.py

seed: ref
	$(PY) -m data_gen $(ARGS)

seed-files: ref
	$(PY) -m data_gen --no-load $(ARGS)

profile:
	$(PY) -m data_gen.profile

vault:
	$(PY) -m core.devtools job vault $(ARGS)

er:
	$(PY) -m core.devtools job er $(ARGS)

er-eval:
	$(PY) -m er.evaluate

check-data:
	$(PY) -m scripts.check_generated_data $(ARGS)

graph:
	$(PY) -m core.devtools job graph $(ARGS)

viz:
	$(PY) -m graph.viz $(ARGS)

# grows phase by phase (scenarios, scoring next); phase 6 hands it to a scheduler
pipeline: vault er graph

app:
	@echo app: available in phase 7

test:
	uv run pytest $(ARGS)

test-unit:
	uv run pytest -m "not db" $(ARGS)

lint:
	uv run ruff check .
	uv run ruff format --check .

fmt:
	uv run ruff check --fix .
	uv run ruff format .
