# Repository structure

| Location | Why it lives here |
| --- | --- |
| `src/inference_gateway/api/` | The HTTP boundary owns authentication, discovery and streaming. `errors.py` owns error responses and request IDs, `schemas/chat.py` validates messages, and `stream_stats.py` observes SSE outcomes and usage. Middleware and routes share one typed `RequestDiagnostics` per request. |
| `config/gateway.yaml` and `.env.example` | Shared gateway policy and optional machine-specific overrides. |
| `src/inference_gateway/config/` | The launcher resolves flags, environment, local files and YAML before model lookup. Both runtimes publish the validated policy in the gateway snapshot. |
| `src/inference_gateway/observability/` | The gateway writes structured records through `events.py`. The launcher uses `terminal.py` to display those records with optional color. |
| `src/inference_gateway/profiles/` | Models own validation. The loader selects operator YAML so an unconfigured profile can still enter first-use setup. |
| `model-profiles/{apple,nvidia}/` | Operator-editable defaults belong outside the installed Python package. |
| `src/inference_gateway/runtime/` | One lifecycle contract lets the launcher start either a launchd service or an NVIDIA Compose deployment. |
| `src/inference_gateway/checkpoints.py` and `persistence.py` | Both runtimes share checkpoint preparation and atomic file writes. |
| `ui/` | The React test console owns the transcript, Markdown rendering and browser tests. Its TypeScript client calls the public gateway over HTTP. |
| `scripts/` | The launcher coordinates profile editing, model preparation and readiness. The smoke client exercises the running HTTP endpoint. |
| `Makefile`, `compose.yaml`, `pyproject.toml`, `uv.lock` | Root entry points define operator commands, the NVIDIA deployment and reproducible launcher dependencies. |
| `tests/` | Startup, deployment compatibility and repository conventions can be checked without a live model. |
| `.agents/skills/`, `.claude/skills/`, `AGENTS.md`, `CLAUDE.md` | Codex and Claude share one set of instructions and skills through imports and links. |
| `.github/workflows/` | CI checks repository conventions on changes targeting main. |
| `docs/` | The [documentation index](../../index.md) separates operating guidance, planned work, review records and research. |

## File tree

Run `make docs-structure` after adding, moving or deleting files. The tree includes tracked files and new files visible to Git. Local caches and other ignored build artifacts stay out. Update the table when ownership changes.

<!-- generated tree -->
```text
.
  .agents/
    skills/
      branch-governance/
        SKILL.md
      commit-messages/
        SKILL.md
      documentation-writing/
        SKILL.md
      excalidraw-diagram/
        .gitignore
        SKILL.md
        references/
          color-palette.md
          element-templates.md
          json-schema.md
          pyproject.toml
          render_excalidraw.py
          render_template.html
      feature-planning/
        SKILL.md
      react-ui/
        SKILL.md
      repo-architecture/
        SKILL.md
      repository-automation/
        SKILL.md
      typescript/
        SKILL.md
  .claude/
    skills/
      branch-governance
      commit-messages
      documentation-writing
      excalidraw-diagram
      feature-planning
      react-ui
      repo-architecture
      repository-automation
      typescript
  .dockerignore
  .env.example
  .github/
    workflows/
      console-tests.yml
      gateway-tests.yml
      skill-alignment.yml
  .gitignore
  AGENTS.md
  CLAUDE.md
  Dockerfile.gateway
  Makefile
  README.md
  compose.yaml
  config/
    gateway.yaml
  docs/
    handbook/
      development/
        repository-structure.md
        vllm-concepts.md
      operations/
        gateway-api.md
        startup.md
    index.md
    research/
      benchmark_dependencies.md
    review/
      archive/
        authenticated-gateway.md
        gateway-and-console.md
        runtime-lifecycle.md
        structured-logging.md
        test-console.md
        typed-configuration.md
        typed-launch-profiles.md
    todos/
      assets/
        inference-access/
          access.excalidraw
          budget.excalidraw
      live-nvidia-console.md
      live-vision.md
      model-management-console.md
      model-startup-plan.md
      production-api-gaps.md
      typed-configuration.md
  model-profiles/
    apple/
      default.yaml
    nvidia/
      default.yaml
  pyproject.toml
  scripts/
    gateway_keys.py
    profile_editor.py
    repository_structure.py
    serving.py
    smoke_stream.py
    start.py
  src/
    inference_gateway/
      __init__.py
      api/
        __init__.py
        admission.py
        app.py
        auth.py
        errors.py
        request_diagnostics.py
        routes/
          __init__.py
          chat.py
          health.py
          models.py
        schemas/
          __init__.py
          chat.py
        stream_stats.py
        upstream.py
      checkpoints.py
      config/
        __init__.py
        gateway.py
        launcher.py
        loader.py
        yaml_loader.py
      observability/
        __init__.py
        events.py
        terminal.py
      persistence.py
      profiles/
        __init__.py
        loader.py
        models.py
      runtime/
        __init__.py
        apple.py
        contract.py
        engine_guard.py
        gateway.py
        nvidia.py
  tests/
    fixtures/
      profile-compatibility.json
    test_configuration.py
    test_gateway.py
    test_skill_alignment.py
    test_startup.py
  ui/
    index.html
    package-lock.json
    package.json
    playwright.config.ts
    src/
      App.tsx
      Markdown.tsx
      api/
        gatewayClient.ts
      main.tsx
      style.css
    tests/
      chat.spec.ts
      server.mjs
    tsconfig.json
    vite.config.ts
  uv.lock
```
