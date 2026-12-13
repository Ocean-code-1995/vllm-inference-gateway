##@ Release
export RELEASE_DIR RELEASE_VERSION RELEASE_PROFILE

.PHONY: release-stage release-offline release-verify
release-stage: ui/dist/index.html ## Stage a customer release (RELEASE_DIR, RELEASE_VERSION)
	@python3 scripts/release.py stage "$${RELEASE_DIR:?Set RELEASE_DIR}" --version "$${RELEASE_VERSION:?Set RELEASE_VERSION}"

release-offline: ui/dist/index.html ## Stage an offline release with RELEASE_PROFILE
	@$(UV) python scripts/release.py stage "$${RELEASE_DIR:?Set RELEASE_DIR}" --version "$${RELEASE_VERSION:?Set RELEASE_VERSION}" --offline-profile "$${RELEASE_PROFILE:?Set RELEASE_PROFILE}"

release-verify: ## Verify the release manifest in RELEASE_DIR
	@python3 scripts/release.py verify "$${RELEASE_DIR:?Set RELEASE_DIR}"
