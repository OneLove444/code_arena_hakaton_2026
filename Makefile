.PHONY: install test demo report

install:
	python -m pip install -e ".[dev]"

test:
	python -m pytest tests -v

demo:
	python examples/sorting_contest.py

report: demo

.PHONY: web lint format

web:
	python -m codearena.reporting

analytics = codearena/reporting codearena/dashboard.py codearena/ranking.py codearena/storage.py tests/test_analytics.py

lint:
	python -m ruff check $(analytics)
	python -m ruff format --check $(analytics)

format:
	python -m ruff check --fix $(analytics)
	python -m ruff format $(analytics)
