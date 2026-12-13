##@ Gateway
export TARGET PROFILE NON_INTERACTIVE KEY_ID

.PHONY: start smoke-stream verify-apple key-issue key-revoke
start: ## Configure or start a model (TARGET, PROFILE, NON_INTERACTIVE)
	@$(GATEWAY) start

smoke-stream: ## Check streaming with GATEWAY_API_KEY
	@$(GATEWAY) smoke

verify-apple: ## Rehearse access and recovery with a running Metal engine
	@$(UV) python scripts/verify_apple.py

key-issue: ## Issue a scoped key interactively
	@$(GATEWAY) keys issue

key-revoke: ## Revoke the key identified by KEY_ID
	@$(GATEWAY) keys revoke "$${KEY_ID:?Set KEY_ID}"
