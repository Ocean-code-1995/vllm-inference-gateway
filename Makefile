export TARGET PROFILE NON_INTERACTIVE KEY_ID

.PHONY: start test smoke-stream verify-apple
start:
	@uv run --locked python scripts/start.py

test:
	@uv run --locked python -m unittest discover -s tests -v

verify-apple:
	@uv run --locked python scripts/verify_apple.py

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

# Local development uses a private, self-signed pair. Managed hosts supply their own.
CONSOLE_PORT ?= 8443
export CONSOLE_PORT CONSOLE_CERT CONSOLE_PRIVATE_KEY

.PHONY: console-cert console-trust console-untrust console-local console

console-cert:
	@uv run --locked python scripts/console_cert.py

console-trust:
	@uv run --locked python scripts/console_cert.py trust

console-untrust:
	@uv run --locked python scripts/console_cert.py untrust

console-local: console-cert ui/dist/index.html
	@uv run --locked gateway console --cert .gateway/console-tls/console.crt \
		--key .gateway/console-tls/console.key --port "$$CONSOLE_PORT"

console: ui/dist/index.html
	@uv run --locked gateway console \
		--cert "$${CONSOLE_CERT:?Set CONSOLE_CERT or use make console-local}" \
		--key "$${CONSOLE_PRIVATE_KEY:?Set CONSOLE_PRIVATE_KEY}" --port "$$CONSOLE_PORT"

ui/dist/index.html: ui/index.html ui/package.json ui/package-lock.json ui/tsconfig.json ui/vite.config.ts $(wildcard ui/src/* ui/src/api/*)
	@$(MAKE) console-build

export RELEASE_DIR RELEASE_VERSION RELEASE_PROFILE

.PHONY: release-stage release-offline release-verify
release-stage: ui/dist/index.html
	@python3 scripts/release.py stage "$${RELEASE_DIR:?Set RELEASE_DIR}" --version "$${RELEASE_VERSION:?Set RELEASE_VERSION}"

release-offline: ui/dist/index.html
	@uv run --locked python scripts/release.py stage "$${RELEASE_DIR:?Set RELEASE_DIR}" --version "$${RELEASE_VERSION:?Set RELEASE_VERSION}" --offline-profile "$${RELEASE_PROFILE:?Set RELEASE_PROFILE}"

release-verify:
	@python3 scripts/release.py verify "$${RELEASE_DIR:?Set RELEASE_DIR}"
