# Repository structure

Follow a request through the [Python package guides](../../../src/inference_gateway/README.md). The [HTTP overview](../../../src/inference_gateway/api/README.md) maps each audience to its application entry point.

| Location | Why it lives here |
| --- | --- |
| `deploy/` and `scripts/release.py` | Customer service and proxy templates plus release staging and checksum verification. |
| `src/inference_gateway/api/inference/` | The inference listener parses bearer headers, applies admission limits and forwards approved requests to the engine. Its routes own discovery, token counting, streaming and cancellation. |
| `src/inference_gateway/api/management/` | The HTTPS console mounts the operator API at `/manage`. A shared guard protects session, credential, deployment and monitoring routes. The chat relay forwards only supported inference requests. |
| `src/inference_gateway/api/collection/` | The recipient application serves the standalone handover page, identity callback, preview and claim under `/collect`. It can use a separate hostname on the same HTTPS listener. |
| `src/inference_gateway/access/` | Shared policy checks, account and credential operations, invitations, audit storage and token accounting are independent of HTTP. |
| `src/inference_gateway/identity/` | Site identity provider settings, claim validation, local operator identity and session records. Each HTTP interface owns its cookies and callbacks. |
| `src/inference_gateway/cli/` | The [operator CLI](../../../src/inference_gateway/cli/README.md) registers serving, credentials and administration commands. |
| `src/inference_gateway/operations/` | Model startup, readiness, smoke checks, approved profile launches and offline backup and recovery. |
| `config/gateway.yaml` and `.env.example` | Shared gateway policy and optional machine-specific overrides. |
| `src/inference_gateway/config/` | The launcher resolves flags, environment, local files and YAML before model lookup. Both runtimes publish the validated policy in the gateway snapshot. |
| `src/inference_gateway/observability/` | The gateway writes structured records through `events.py`. The launcher uses `terminal.py` to display those records with optional color. |
| `src/inference_gateway/profiles/` | Models own validation. The loader selects operator YAML so an unconfigured profile can still enter first-use setup. |
| `model-profiles/{apple,nvidia}/` | Operator-editable defaults belong outside the installed Python package. |
| `src/inference_gateway/runtime/` | One lifecycle contract lets the launcher start either a launchd service or an NVIDIA Compose deployment. |
| `src/inference_gateway/runtime/checkpoints.py` and `persistence.py` | Both runtimes share checkpoint preparation and atomic file writes. |
| `ui/` | The React console owns Chat, navigation and browser tests. `CredentialEditor.tsx` contains the account and key forms. Its TypeScript client calls the public gateway over HTTP. |
| `scripts/` | Legacy launch, key and smoke scripts forward to the installed CLI. The Apple rehearsal exercises recovery against a running Metal engine with disposable stores. |
| `Makefile` and [make/](../../../make/README.md) | Generated help, compatibility shortcuts, developer workflows and release targets. |
| `compose.yaml`, `pyproject.toml`, `uv.lock` | Root entry points define operator commands, the NVIDIA deployment and reproducible launcher dependencies. |
| `tests/` | Startup, deployment compatibility and repository conventions can be checked without a live model. |
| `.agents/skills/`, `.claude/skills/`, `AGENTS.md`, `CLAUDE.md` | Codex and Claude share one set of instructions and skills through imports and links. |
| `.github/workflows/` | CI checks repository conventions on changes targeting main. |
| `docs/how-to/` | Short operator workflows and their [task index](../../how-to/README.md). The handbook owns detailed references. |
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
  assets/
    README/
      architecture.excalidraw
      architecture.png
  compose.yaml
  config/
    gateway.yaml
  deploy/
    console.service
    inference.service
    ingress.conf
  docs/
    assets/
      screenshots/
        access-management.png
        chat.png
        credential-collection.png
    handbook/
      development/
        repository-structure.md
        vllm-concepts.md
      operations/
        access.md
        customer-workflow.md
        gateway-api.md
        security-layers.md
        startup.md
    how-to/
      README.md
      configure-a-model.md
      connect-a-client.md
      create-an-api-key.md
      customer-installation.md
      getting-started.md
      manage-api-keys.md
      monitor-usage.md
      onboard-a-consumer.md
      start-the-console.md
      start-the-gateway.md
      stop-the-gateway.md
      troubleshoot-startup.md
      use-the-cli.md
    index.md
    research/
      benchmark_dependencies.md
    review/
      archive/
        assets/
          inference-access/
            access.excalidraw
            access.png
            budget.excalidraw
            budget.png
        authenticated-gateway.md
        gateway-and-console.md
        gateway-package-structure.md
        inference-access.md
        operator-cli.md
        runtime-lifecycle.md
        secure-api-key-handover.md
        structured-logging.md
        test-console.md
        typed-configuration.md
        typed-launch-profiles.md
    roadmap.md
    todos/
      customer-deployment.md
      hardware-acceptance.md
      model-management-console.md
  make/
    README.md
    console.mk
    development.mk
    gateway.mk
    release.mk
  model-profiles/
    apple/
      default.yaml
    nvidia/
      default.yaml
  pyproject.toml
  scripts/
    console_cert.py
    gateway_keys.py
    release.py
    repository_structure.py
    smoke_stream.py
    start.py
    verify_apple.py
  src/
    inference_gateway/
      README.md
      __init__.py
      access/
        README.md
        __init__.py
        credentials.py
        grants.py
        invitations.py
        policy.py
        store.py
        usage.py
      api/
        README.md
        __init__.py
        collection/
          README.md
          __init__.py
          app.py
          routes.py
        inference/
          README.md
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
        management/
          README.md
          __init__.py
          app.py
          auth.py
          operator.py
          relay.py
          routes/
            README.md
            __init__.py
            credentials.py
            deployments.py
            monitoring.py
            sessions.py
      cli/
        README.md
        __init__.py
        administration.py
        credentials.py
        main.py
        serving.py
      config/
        README.md
        __init__.py
        gateway.py
        launcher.py
        loader.py
        yaml_loader.py
      identity/
        README.md
        __init__.py
        provider.py
        sessions.py
      observability/
        README.md
        __init__.py
        events.py
        terminal.py
      operations/
        README.md
        __init__.py
        deployments.py
        recovery.py
        serving.py
        smoke.py
        startup.py
      persistence.py
      profiles/
        README.md
        __init__.py
        editor.py
        loader.py
        models.py
      runtime/
        README.md
        __init__.py
        apple.py
        checkpoints.py
        contract.py
        engine_guard.py
        gateway.py
        nvidia.py
  tests/
    fixtures/
      profile-compatibility.json
    test_access.py
    test_architecture.py
    test_configuration.py
    test_console_cert.py
    test_customer.py
    test_gateway.py
    test_operator_cli.py
    test_skill_alignment.py
    test_startup.py
  ui/
    index.html
    package-lock.json
    package.json
    playwright.config.ts
    src/
      App.tsx
      Console.tsx
      CredentialEditor.tsx
      Handover.tsx
      Markdown.tsx
      Operations.tsx
      api/
        gatewayClient.ts
        managementClient.ts
      console.css
      handover.css
      main.tsx
      style.css
    tests/
      access.spec.ts
      chat.spec.ts
      handover.spec.ts
      server.mjs
    tsconfig.json
    vite.config.ts
  uv.lock
```
