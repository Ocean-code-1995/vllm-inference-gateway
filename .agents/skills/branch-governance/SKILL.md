---
name: branch-governance
description: Choose a working branch, prepare a pull request, or review branch and CI policy for Inference Gateway.
---

# Branches and pull requests

Inspect the working tree, branch, upstream, and intended base before switching or publishing. Use short-lived branches based on main for independent work. Name each working branch `<type>/<short-description>`. Choose exactly one prefix from `feat/`, `fix/`, `docs/`, `test/`, `refactor/`, `ci/`, `cd/`, `infra/`, and `chore/`. Use `cd/` for continuous delivery or deployment workflows, such as `cd/promote-serving-image`. Describe the change in lowercase words separated by hyphens, as in `fix/model-readiness` or `chore/gateway-skills`. Reuse the current feature branch when continuing the same change. Preserve unrelated work when switching branches.

Target main unless the change depends on an explicitly chosen base. Review the complete branch diff and use [commit-messages](../commit-messages/SKILL.md) for the PR title. Describe the observable change, checks run, and any hardware-dependent validation still open.

Read the actual workflows and branch rules before claiming a check is required. When reviewing a merge, confirm check results apply to the current head. Distinguish inexpensive contract tests from runs that need a GPU, model downloads, or a particular driver. Report the environment used for each.
