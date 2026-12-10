export TARGET PROFILE NON_INTERACTIVE

.PHONY: start test
start:
	@uv run --locked python scripts/start.py

test:
	@uv run --locked python -m unittest discover -s tests -v
