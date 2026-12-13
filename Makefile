.DEFAULT_GOAL := help

UV := uv run --locked
GATEWAY := $(UV) gateway

include make/gateway.mk
include make/console.mk
include make/development.mk
include make/release.mk

.PHONY: help
help:
	@printf 'Inference Gateway\n\n  make help           List available targets\n'
	@awk '/^##@ / { print "\n" substr($$0, 5) } \
	      /^[a-z][a-z-]*:.*## / { name = $$1; sub(/:$$/, "", name); sub(/^.*## /, ""); printf "  %-19s %s\n", name, $$0 }' $(MAKEFILE_LIST)
