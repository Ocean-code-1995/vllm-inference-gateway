# Inference Gateway repository instructions

## Project

Inference Gateway aims to serve open-source models through an OpenAI-compatible API using Docker and vLLM. The first milestone is reliable single-node serving. Consult the [roadmap](README.md) for intent and check current code and configuration before describing a capability as implemented.

## Skills

Read the skill that applies to the work. Maintain shared skills in `.agents/skills/`.

- [Feature planning](.agents/skills/feature-planning/SKILL.md) for substantial changes and observable acceptance criteria.
- [Repository architecture](.agents/skills/repo-architecture/SKILL.md) for ownership across the API, runtime, deployment, and benchmarks.
- [Repository automation](.agents/skills/repository-automation/SKILL.md) for scripts, hooks, and developer commands.
- [Documentation writing](.agents/skills/documentation-writing/SKILL.md) for explanations, configuration references, and operator guides.
- [Excalidraw diagrams](.agents/skills/excalidraw-diagram/SKILL.md) for editable diagrams and rendered previews.
- [Commit messages](.agents/skills/commit-messages/SKILL.md) for commit subjects and pull request titles.
- [Branch governance](.agents/skills/branch-governance/SKILL.md) for working branches, pull requests, and CI policy.

## Validation

Run `python3 tests/test_skill_alignment.py` after changing the skill inventory or root instruction files. GitHub Actions runs the same check on pull requests targeting `main` and pushes to `main`.

Run focused checks for the changed behavior. For serving and benchmark results, identify the hardware, model revision, runtime version, and workload used. Distinguish checks run locally from verification that still requires a GPU.
