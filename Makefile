export TARGET PROFILE NON_INTERACTIVE KEY_ID

.PHONY: start test smoke-stream
start:
	@uv run --locked python scripts/start.py

test:
	@uv run --locked python -m unittest discover -s tests -v

smoke-stream:
	@uv run --locked python scripts/smoke_stream.py

.PHONY: docs-structure
docs-structure:
	@python3 scripts/repository_structure.py

.PHONY: key-issue key-revoke
key-issue:
	@uv run --locked python scripts/gateway_keys.py issue

key-revoke:
	@uv run --locked python scripts/gateway_keys.py revoke "$$KEY_ID"

.PHONY: console-build console-dev
console-build:
	@npm --prefix ui ci
	@npm --prefix ui run build

console-dev:
	@npm --prefix ui run dev
