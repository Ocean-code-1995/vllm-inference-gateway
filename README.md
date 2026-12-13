# vLLM Inference Gateway

[![Gateway tests](https://github.com/Ocean-code-1995/vllm-inference-gateway/actions/workflows/gateway-tests.yml/badge.svg?branch=main)](https://github.com/Ocean-code-1995/vllm-inference-gateway/actions/workflows/gateway-tests.yml)
[![Console tests](https://github.com/Ocean-code-1995/vllm-inference-gateway/actions/workflows/console-tests.yml/badge.svg?branch=main)](https://github.com/Ocean-code-1995/vllm-inference-gateway/actions/workflows/console-tests.yml)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB)](pyproject.toml)

**Serve a local language model to applications through an OpenAI-compatible chat API.** Deploy on a single host, grant each application access to the model and set limits on how much it can use.

[Getting started](docs/how-to/getting-started.md) · [API reference](docs/handbook/operations/gateway-api.md) · [Architecture](src/inference_gateway/README.md) · [Documentation](docs/index.md) · [Roadmap](docs/roadmap.md)

An internal assistant and a document processor can share one GPU while using separate service accounts, API keys and daily token budgets. Each application manages its own end users. Operators can rotate one application's key or revoke its access without restarting the model.

## Table of contents

- [What the gateway does](#what-the-gateway-does)
- [Run your first model](#run-your-first-model)
- [Connect an application](#connect-an-application)
- [Operator console and key handover](#operator-console-and-key-handover)
- [Architecture](#architecture)
- [Verification and deployment status](#verification-and-deployment-status)
- [Documentation](#documentation)
- [Engineering principles and roadmap](#engineering-principles-and-roadmap)

![Model Test Chat showing a Python response from Qwen3 with time to first text and output token count](docs/assets/screenshots/chat.png)

## What the gateway does

| Capability | Available today |
| --- | --- |
| Model serving | Stream chat completions, discover the public model name, inspect capabilities and count prompt tokens. |
| Deployment | Pin checkpoint revisions, reuse cached weights and configure context limits through [model profiles](src/inference_gateway/profiles/README.md). |
| Access | Restrict keys by model and operation, set expiration dates, rotate or revoke credentials and deliver them through single-use links. |
| Resource limits | Enforce request rates, concurrency, output ceilings and daily account budgets shared across keys. |
| Administration | Use the HTTPS console or local CLI. Configure OpenID Connect for named operators and role-based access. |
| Operations | Check readiness, inspect structured request events, review usage and audit history, and back up or restore gateway state. |

## Run your first model

Start with the [prerequisites and first-run guide](docs/how-to/getting-started.md#before-you-start). The launcher requires a separate vLLM Metal environment on Apple Silicon or a GPU-enabled Docker Compose installation on Linux.

**Terminal 1 · Start the operator console**

```sh
make console-trust  # Private Mac only, once per development certificate
make console-local
```

Open [the local console](https://127.0.0.1:8443/console/) and sign in with the temporary operator credential printed in this terminal. The console can start before a model is available. For managed installations, follow the [site certificate instructions](docs/how-to/start-the-console.md#managed-host).

**Terminal 2 · Choose one deployment target**

From the checkout, install the locked environment once and activate it in Terminal 2.

```sh
uv sync --locked
source .venv/bin/activate
gateway --help
```

| Host | Command |
| --- | --- |
| Apple Silicon, macOS 15+ | `gateway start --target apple` |
| Linux with NVIDIA GPU | `gateway start --target nvidia` |

Follow the prompts, choose a public model name such as `local-chat` and wait for **Ready**. In **API Keys**, [create a service account and key](docs/how-to/create-an-api-key.md) for that exact name. For the built-in Chat, select **Playground** permissions. Connect in **Chat** with the API key. The operator credential is only for administration.

With a key exported as `GATEWAY_API_KEY`, run `gateway smoke` to check streaming. See the [operator CLI guide](docs/how-to/use-the-cli.md) for running commands without activation. Existing `make start TARGET=apple` and `make smoke-stream` shortcuts still work. Plain `make` now lists [available targets](make/README.md).

## Connect an application

[Hand over a key](docs/how-to/onboard-a-consumer.md) with `inference:generate` for the chosen model. Add `models:read` if the client needs discovery. The [client guide](docs/how-to/connect-a-client.md) shows how to set `GATEWAY_API_KEY`, `MODEL` and `GATEWAY_URL`.

With the OpenAI Python SDK installed, use the gateway origin (`http://127.0.0.1:8000` locally or the site's HTTPS origin) as `GATEWAY_URL`. The example appends `/v1` once.

```python
import os
from openai import OpenAI

client = OpenAI(
    base_url=os.environ["GATEWAY_URL"].rstrip("/") + "/v1",
    api_key=os.environ["GATEWAY_API_KEY"],
)
stream = client.chat.completions.create(
    model=os.environ["MODEL"],
    messages=[{"role": "user", "content": "Explain batching in one sentence."}],
    max_tokens=128,
    stream=True,
)
for chunk in stream:
    if chunk.choices:
        print(chunk.choices[0].delta.content or "", end="", flush=True)
```

## Operator console and key handover

| Administrator | Recipient |
| --- | --- |
| [![API Keys with service accounts, a pending collection and key permissions](docs/assets/screenshots/access-management.png)](docs/assets/screenshots/access-management.png) | [![Recipient preview with the approved model, permissions and account limits](docs/assets/screenshots/credential-collection.png)](docs/assets/screenshots/credential-collection.png) |
| Approve a grant, track a pending link or rotate a key. | Review the grant and collect the secret once. |

Opening the link previews the grant. A successful claim creates the credential and consumes the invitation in one transaction. The recipient stores the secret in the application's secret manager. The screenshots use disposable accounts.

## Architecture

<p align="center">
  <img src="assets/README/architecture.png" width="720" alt="The inference API streams responses from the private engine. Management, collection and inference share access policy and SQLite storage.">
</p>

[Editable Excalidraw source](assets/README/architecture.excalidraw) · [Full-size diagram](assets/README/architecture.png)

The [inference listener](src/inference_gateway/api/inference/README.md) serves applications. The HTTPS server hosts [management](src/inference_gateway/api/management/README.md) and [collection](src/inference_gateway/api/collection/README.md) with separate authentication flows. A dedicated recipient hostname can expose just the collection page and its endpoints.

The gateway enforces application permissions and usage limits. The deployment team controls TLS, ingress, firewall rules and network isolation. See [security responsibilities](docs/handbook/operations/security-layers.md).

## Verification and deployment status

| Target | Evidence and remaining checks |
| --- | --- |
| Apple Silicon · vLLM Metal | Text streaming, key handover, rotation, revocation and cold recovery [verified locally on Apple M4](docs/todos/customer-deployment.md#apple-site-01-observations-2026-12-13). |
| Linux · NVIDIA Docker Compose | Adapter and deployment configuration implemented. [Live GPU acceptance](docs/todos/hardware-acceptance.md) remains open, including a DGX Spark reference deployment. |
| Customer installation | [Installation and recovery procedures](docs/how-to/customer-installation.md) are available. Verify a clean install, network boundaries, identity integration and independent handover at the target site. |

| Check | How to run |
| --- | --- |
| API contracts, access lifecycle, startup and package boundaries | `make test` |
| Browser workflows with test fixtures | `make console-build`, then `cd ui && npx playwright install chromium && npm test` in a separate terminal |
| [Apple recovery rehearsal](docs/how-to/getting-started.md#verify-access-and-recovery-on-apple-metal) | `make verify-apple` with the console, gateway and Metal engine running. Uses disposable stores. |

## Documentation

| I want to… | Start here |
| --- | --- |
| Launch or troubleshoot a model | [Configure a model](docs/how-to/configure-a-model.md) · [Startup handbook](docs/handbook/operations/startup.md) · [Troubleshooting](docs/how-to/troubleshoot-startup.md) |
| Operate application access | [Manage keys](docs/how-to/manage-api-keys.md) · [Monitor usage](docs/how-to/monitor-usage.md) · [Access policies](docs/handbook/operations/access.md) |
| Plan an on-premises deployment | [Customer workflow](docs/handbook/operations/customer-workflow.md) · [Site checklist](docs/todos/customer-deployment.md) |
| Work on the code | [Package guides](src/inference_gateway/README.md) · [Repository map](docs/handbook/development/repository-structure.md) |

Browse all [how-to guides](docs/how-to/README.md) and the [documentation index](docs/index.md).

## Engineering principles and roadmap

Keep model launches reproducible, separate HTTP handling from engine lifecycle, preserve streaming through the gateway and bound work before it reaches the GPU. Measure representative workloads before changing engine settings.

The [roadmap](docs/roadmap.md) covers hardware acceptance, Prometheus and Grafana, workload benchmarks and hardware-specific tuning. The goal is for another team to install, operate, recover and upgrade a single-node deployment independently.
