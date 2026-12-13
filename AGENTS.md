# Inference Gateway repository instructions

## Project

Inference Gateway serves local models through an OpenAI-compatible chat API on a single host. Read the [project overview](README.md) for current capabilities and the [roadmap](docs/roadmap.md) for intent. Check code, configuration and target-specific evidence before describing a capability as verified.

## Python function contracts

Apply these conventions to Python scripts, runtime modules, tests, and skill utilities, including private and nested helpers. Annotate each caller-supplied parameter and the return type. Omit annotations for the implicit `self` and `cls` receivers. Prefer concrete types or type variables that preserve relationships between inputs and outputs. Use `Any` only at genuinely dynamic boundaries.

Give each function a docstring with a short behavioral summary, a Google-style `Args:` section naming each explicit parameter (including variadic arguments), and a `Returns:` section describing the result. Omit `Args:` when there are no explicit parameters. For side-effect-only functions, use `-> None` and describe what has happened on successful return. For generators, use `Yields:` for yielded values. Explain units, fallback behavior, and meaningful failures where relevant. Update the signature and docstring together when behavior changes.

## Skills

Read the skill that applies to the work. Maintain shared skills in `.agents/skills/`.

- [TypeScript](.agents/skills/typescript/SKILL.md) for console request types and streaming transport.
- [React UI](.agents/skills/react-ui/SKILL.md) for chat state, rendering and browser verification.
- [Feature planning](.agents/skills/feature-planning/SKILL.md) for substantial changes, verification, and plan closeout after acceptance.
- [Repository architecture](.agents/skills/repo-architecture/SKILL.md) for ownership across the API, runtime, deployment, and benchmarks.
- [Repository automation](.agents/skills/repository-automation/SKILL.md) for scripts, hooks, and developer commands.
- [Documentation writing](.agents/skills/documentation-writing/SKILL.md) for explanations, configuration references, and operator guides.
- [Excalidraw diagrams](.agents/skills/excalidraw-diagram/SKILL.md) for editable diagrams and rendered previews.
- [Commit messages](.agents/skills/commit-messages/SKILL.md) for commit subjects and pull request titles.
- [Branch governance](.agents/skills/branch-governance/SKILL.md) for working branches, pull requests, and CI policy.

## Documentation

Follow the [documentation lifecycle](docs/index.md). On acceptance of a reviewed plan, apply the feature-planning and documentation-writing skills to update the handbook and link the resulting section before archiving the plan. When paths change, run `make docs-structure` and include the updated [repository map](docs/handbook/development/repository-structure.md). Update its ownership notes when component responsibilities change.

## Validation

Run `python3 tests/test_skill_alignment.py` after changing the skill inventory or root instruction files. GitHub Actions runs the same check on pull requests targeting `main` and pushes to `main`.

Run focused checks for the changed behavior. For serving and benchmark results, identify the hardware, model revision, runtime version, and workload used. Distinguish checks run locally from verification that still requires a GPU.
