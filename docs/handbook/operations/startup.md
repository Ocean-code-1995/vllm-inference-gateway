# Start a local model

[First launch](../../how-to/getting-started.md) · [Configure a model](../../how-to/configure-a-model.md) · [Start](../../how-to/start-the-gateway.md) · [Troubleshoot](../../how-to/troubleshoot-startup.md) · [Stop](../../how-to/stop-the-gateway.md)

Install Make, uv, and Python 3.10 or later. Run the launcher on the machine that owns the GPU.

| Target | Runtime prerequisites |
| --- | --- |
| NVIDIA | Linux, a supported NVIDIA GPU and driver, NVIDIA Container Toolkit, Docker, and Docker Compose with GPU support. The Compose file pins the multi-architecture vLLM 0.34.0 image by digest. |
| Apple | Apple Silicon, macOS 15 or later, a logged-in GUI session for launchd, and a native vllm-metal 0.34.0 environment. The launcher checks `VLLM_METAL_PYTHON`, then the interpreter beside `vllm` on PATH, then `~/.venv-vllm-metal/bin/python`. See the [release installation guide](https://github.com/vllm-project/vllm-metal/blob/v0.34.0/docs/installation.md). |

[Create a service account and issue a key](access.md#first-key) for the public model name before the first inference request. Startup initializes an empty access store if needed. Probes can succeed while all inference requests are denied. Export the one-time secret as `GATEWAY_API_KEY` for the streaming smoke client. Existing installations must [migrate file verifiers](access.md#upgrade-from-file-verifiers) before startup.

## Operator commands

[Activate the CLI](../../how-to/use-the-cli.md) and run `gateway start` to detect the local target. Use `gateway start --target nvidia` or `gateway start --target apple` to select it explicitly. The corresponding `make start TARGET=apple` shortcut calls the same launcher. Running `make` alone prints help.

Use `gateway --root PATH COMMAND` from outside the installation. Relative file arguments resolve under that root. For scripts in a checkout, `uv run --locked gateway COMMAND` works without activating the environment. The installed command exits with 0 on success, 2 for invalid arguments and 1 for a failed startup or smoke check. Interrupting startup exits with 130. After readiness, Ctrl-C detaches from interactive logs and keeps the model running.

On first use, the bundled profile has no model selected. Choose **Configure a model**, enter its Hugging Face ID and revision, and choose text or text-and-image inputs. A branch or tag is resolved to a commit before confirmation. The launcher supports flat safetensors repositories with standard tokenizer and processor assets. For gated checkpoints, authenticate with Hugging Face or supply `HF_TOKEN` to the launcher. Keep secrets out of YAML.

Review the profile, context limit, image limit when applicable, and weight download estimate. **Save and start** persists your choices in `model-profiles/<target>/local.yaml` after runtime preflight. Cancel leaves the running deployment and saved profile alone. The hardware-specific context and memory values are starting points. Measure them on your hardware before adopting them for production.

The launcher fetches the selected snapshot into the Hugging Face Hub cache and starts inference from the local files. Configure `HF_HUB_CACHE` to choose another persistent cache location. Metadata lookup can contact the Hub before confirmation. Image profiles check model metadata and send a small inline image through the running endpoint before reporting ready. Video and audio inputs have a zero per-request limit.

## Serving profile settings

The launcher reads `model-profiles/<target>/<name>.yaml` when you set `PROFILE=<name>`. With no name, it prefers `local.yaml` and falls back to `default.yaml`. When upgrading, move saved profiles from `profiles/<target>/` into `model-profiles/<target>/`. The launcher checks the old directory if the same filename is missing from the new one. An old local profile still takes precedence over a bundled default. New saves use the new directory. Both the editor and unattended startup reject duplicate YAML keys before preparing the checkpoint.

| YAML key | Accepted value |
| --- | --- |
| `model` | Hugging Face repository ID. The bundled `null` value triggers first-use setup. |
| `public-model-name` | Optional client-facing name such as `chat-model`. Omit it to serve the checkpoint repository ID. |
| `revision` | Pinned commit SHA of 40 lowercase hexadecimal characters. The interactive editor can resolve a branch or tag for you. |
| `inputs` | `text` or `text-image`. |
| `max-model-len` | Positive integer context limit in tokens. |
| `images-per-request` | Positive integer required for `text-image`. Text profiles ignore this limit. |
| `gpu-memory-utilization` | Required on NVIDIA. Use a numeric fraction greater than zero and at most one. Omit this key on Apple. |

Use YAML numbers for numeric settings. Quoted numbers, booleans in active numeric fields, and unknown keys cause validation errors. In unattended mode the launcher reports the profile path and invalid field before downloading weights. Existing profiles and recovery files work directly. To reuse an existing NVIDIA deployment, preserve the numeric spelling of the GPU fraction when it is a whole number (`1` or `1.0`), since its serialized type contributes to deployment identity.

To keep client requests the same across Apple and NVIDIA, set `public-model-name: chat-model` in both profiles. Keep each target’s own Hugging Face ID in `model` and its pinned commit in `revision`. After startup, send `"model": "chat-model"` to either gateway. Changing the public name reconfigures serving and reuses the same cached weights.

## Unattended operation

Copy a working local profile to `model-profiles/<target>/production.yaml` and review it before committing. Then run:

```sh
gateway start --target nvidia --profile production --non-interactive
```

For a longer model-loading deadline, use the same launcher directly:

```sh
gateway start --target nvidia --profile production --non-interactive --timeout 1200
```

The service binds to loopback on port 8000 by default. Send `Authorization: Bearer <key>` to `/v1/models` for the served name and to `/v1/chat/completions` for generation. Use `/gateway/v1/models/<full-model-id>/capabilities` to check image input support. Limit probe routes `/healthz` and `/readyz` to infrastructure. For remote clients, terminate TLS at a reverse proxy in front of the loopback listener and forward only the authenticated routes. The start command prints the runtime log command. NVIDIA restarts use the selected configuration through Docker's restart policy. The Apple service runs in the current user's launchd session.

Run `gateway smoke` against the running server to discover its first advertised model and send a streamed chat request. The check prints the response and passes when it receives multiple content chunks and the final `[DONE]` event.

See the [gateway API reference](gateway-api.md#public-api-contract) for request examples, limits and error handling.

## Recover or stop

The last profile that passed readiness is stored in `.gateway/<target>/last-good.yaml`. After a failed rollout, copy that file to `model-profiles/<target>/recovery.yaml` and start with `PROFILE=recovery`. After a successful profile change, the prior successful profile is available in `previous.yaml` in the same state directory. Keep the model cache between runs.

To stop NVIDIA serving, identify this project’s gateway and inference containers with `docker ps` and stop both with `docker stop`. On Apple, use `launchctl list` to find the repository’s two labels. Run `launchctl bootout "gui/$(id -u)/<label>"` first for the label ending in `.api`, then for its matching engine label. Starting again uses the selected profile and cached weights.

Run `make test` for launcher and repository tests. Hardware acceptance still requires cold and cached starts and a streamed completion on each supported machine. For vision profiles, send the same question with two different known images and check the answers. See the [hardware checklist](../../todos/hardware-acceptance.md).

## Follow live logs

Interactive `gateway start` follows the last ten log lines and new output as the service becomes ready and while you use the console. On Apple, `[model]` marks native Metal output and `[gateway]` marks gateway output. On NVIDIA it follows the gateway and inference containers’ Docker logs. After readiness, press Ctrl-C to leave the log view and keep serving. Use `NON_INTERACTIVE=1` for a start that returns at readiness.

Match `chat_started` and `chat_finished` by request ID. The final outcome distinguishes a completed stream, a client disconnect and an upstream interruption even after HTTP 200. When available, the final record includes gateway time to first text and the engine’s output token count. Run `NO_COLOR=1 make start` for plain terminal output. Gateway events are stored as JSON without color codes.

## Configure the gateway

Use [gateway.yaml](../../../config/gateway.yaml) for shared [timeouts and admission limits](gateway-api.md#gateway-policy). Keep model IDs, revisions and context windows in [serving profiles](#serving-profile-settings). For machine-specific settings, copy [.env.example](../../../.env.example) to `.env` in the repository root and uncomment the fields you need. The file is optional and ignored by Git.

For each setting, an explicit launcher flag takes priority over an exported variable, followed by the local `.env` value and then the shared YAML or launcher default. Relative paths in `.env` start at the repository root. Supply `HF_TOKEN` and `GATEWAY_API_KEY` through the process environment or their respective credential tools. The launcher reads only supported settings from `.env`.

| Variable | Accepted values and default |
| --- | --- |
| `TARGET` | `apple` or `nvidia`. Omit to detect the host. |
| `PROFILE` | Profile filename without `.yaml`. Omit to prefer local over default. |
| `NON_INTERACTIVE` | `true` or `1` skips prompts. Defaults to `false`. |
| `STARTUP_TIMEOUT` | Positive integer seconds for readiness, default 600. Override with `--timeout`. |
| `VLLM_METAL_PYTHON` | Apple interpreter path. Omit for automatic discovery. |
| `HF_HUB_CACHE` | Model cache directory. Omit for the Hugging Face Hub default. |
| `GATEWAY_PORT` | Loopback port from 1 to 65535, default 8000. Apple reserves 8001 for its engine. |

For example, put these lines in `.env` to change the listener and two policy fields on this host.

```dotenv
GATEWAY_PORT=8111
GATEWAY_TIMEOUTS__READ=120
GATEWAY_ADMISSION__CONCURRENT_CHATS=4
```

Run `gateway start` again to apply changes. The launcher validates configuration before model lookup. Both runtimes receive an immutable snapshot of the effective policy. Editing files leaves the running gateway on its previous settings until relaunch. To recover, restore the previous policy and overrides and repeat startup.

Use the same port for `gateway smoke` and `make console-dev`. The smoke client reads the port independently, so it can still test the running service while you correct a deployment draft. If the draft changes the port, specify the active one explicitly with `make smoke-stream GATEWAY_PORT=8000`.
