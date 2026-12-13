##@ Console
.PHONY: console-build console-dev
console-build: ## Install frontend dependencies and build the console
	@npm --prefix ui ci
	@npm --prefix ui run build

console-dev: ## Start the frontend development server
	@npm --prefix ui run dev

# Local development uses a private, self-signed pair. Managed hosts supply their own.
CONSOLE_PORT ?= 8443
export CONSOLE_PORT CONSOLE_CERT CONSOLE_PRIVATE_KEY

.PHONY: console-cert console-trust console-untrust console-local console

console-cert: ## Prepare the private development certificate
	@$(UV) python scripts/console_cert.py

console-trust: ## Trust the local certificate on macOS
	@$(UV) python scripts/console_cert.py trust

console-untrust: ## Remove local certificate trust on macOS
	@$(UV) python scripts/console_cert.py untrust

console-local: console-cert ui/dist/index.html ## Run the local HTTPS console
	@$(GATEWAY) console --cert .gateway/console-tls/console.crt \
		--key .gateway/console-tls/console.key --port "$$CONSOLE_PORT"

console: ui/dist/index.html ## Run HTTPS with CONSOLE_CERT and CONSOLE_PRIVATE_KEY
	@$(GATEWAY) console \
		--cert "$${CONSOLE_CERT:?Set CONSOLE_CERT or use make console-local}" \
		--key "$${CONSOLE_PRIVATE_KEY:?Set CONSOLE_PRIVATE_KEY}" --port "$$CONSOLE_PORT"

# A staged release has the compiled UI only.
ifneq ($(wildcard ui/package.json),)
ui/dist/index.html: ui/index.html ui/package.json ui/package-lock.json ui/tsconfig.json ui/vite.config.ts $(wildcard ui/src/* ui/src/api/*)
	@$(MAKE) console-build
else
ui/dist/index.html:
	@echo "Missing prebuilt console. Restore the release or build from a checkout." >&2
	@exit 1
endif
