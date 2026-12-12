.PHONY: install test demo report

install:
	python -m pip install -e ".[dev]"

test:
	python -m pytest tests -v

demo:
	python examples/sorting_contest.py

report: demo
