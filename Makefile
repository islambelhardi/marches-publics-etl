.PHONY: setup full-load incremental dbt-run dbt-test dq-report dashboard test lint fmt clean help

help:
	@echo "Marchés Publics ETL — Make targets"
	@echo ""
	@echo "  setup         Install deps, create dirs, copy .env.example"
	@echo "  full-load     Run the full ETL load (extract -> validate -> load raw)"
	@echo "  incremental   Run only records newer than the last successful run"
	@echo "  dbt-run       Build dbt staging + mart models"
	@echo "  dbt-test      Run dbt tests"
	@echo "  dq-report     Regenerate reports/dq_report.md"
	@echo "  dashboard     Launch Streamlit dashboard on :8501"
	@echo "  test          Run pytest with coverage"
	@echo "  lint          Run ruff check"
	@echo "  fmt           Run ruff format"
	@echo "  clean         Remove cache and warehouse artifacts"

setup:
	pip install -e ".[dev]"
	@if [ ! -f .env ]; then cp .env.example .env && echo "Created .env from .env.example"; fi
	@mkdir -p data/raw data/cache data/reference

full-load:
	python -m pipeline.flows.full_load

incremental:
	python -m pipeline.flows.incremental

dbt-run:
	cd dbt && dbt run --profiles-dir .

dbt-test:
	cd dbt && dbt test --profiles-dir .

dq-report:
	python -m scripts.dq_report

dashboard:
	streamlit run dashboard/app.py

test:
	pytest

lint:
	ruff check .

fmt:
	ruff format .

clean:
	rm -rf data/cache/* data/warehouse.duckdb data/warehouse.duckdb.wal
	rm -rf .pytest_cache .ruff_cache .coverage htmlcov
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true