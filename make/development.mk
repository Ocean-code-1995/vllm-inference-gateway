##@ Development
.PHONY: test lint docs-structure
test: ## Run backend tests
	@$(UV) python -m unittest discover -s tests -v

lint: ## Check Python sources with Ruff
	@uvx ruff@0.15.11 check src scripts tests

docs-structure: ## Refresh the repository map
	@python3 scripts/repository_structure.py
