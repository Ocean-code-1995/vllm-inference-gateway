export TARGET PROFILE NON_INTERACTIVE

.PHONY: start test smoke-stream
start:
	@uv run --locked python scripts/start.py

test:
	@uv run --locked python -m unittest discover -s tests -v

smoke-stream:
	@python3 scripts/smoke_stream.py

.PHONY: docs-structure
docs-structure:
	@python3 scripts/repository_structure.py
