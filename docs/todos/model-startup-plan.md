# Plan for guided and unattended vLLM startup

An operator should be able to run `make start`, review the local hardware target, model and download status, and decide whether to start inference. A deployment job should reach the same serving state without a terminal. The first production milestone is single-node NVIDIA serving. Apple Silicon is a subsequent local development target. Both are proposed capabilities under the [project roadmap](../../README.md).

## One startup path

| Entry point | Proposed behavior |
| --- | --- |
| `make start` | Call the Python launcher to detect a usable local target and display it. Canceling exits before starting inference. |
| `make start TARGET=nvidia` | Verify NVIDIA GPU access through Docker. Launch a pinned vLLM image with Compose, a read-only profile directory, and a persistent model cache. Container restarts reuse the selected configuration unattended. |
| `make start TARGET=apple` | Verify Apple Silicon, supported macOS, and a compatible native vLLM Metal installation. Start the server on the Mac through the Metal plugin with its MLX backend. See [vLLM Metal](https://docs.vllm.ai/projects/vllm-metal/en/latest/) and its [supported models](https://docs.vllm.ai/projects/vllm-metal/en/latest/supported_models/). |
| `python3 scripts/start.py --target nvidia --profile production --non-interactive` | Use the same validation, cache preview, deployment, and readiness checks without prompting. An interactive launch requires a terminal. |

Select the target before resolving profiles. Check the operating system and usable accelerator because both DGX Spark and Apple Silicon can report ARM64. If the explicit target is unavailable, explain which prerequisite failed before any weight download. Target selection applies to the host running the launcher. Deploying from a Mac to a remote Spark is a separate capability.

## Profile selection and first launch

1. Within `profiles/<target>/`, resolve an explicitly requested profile first, then a saved `local.yaml`, then a bundled `default.yaml` if available. A missing explicitly requested file or malformed profile is an error. Name the file and explain how to fix it. Each target pins its own compatible checkpoint and revision and can expose the same client-facing model name.
2. **Handle first use with no configured model.** If there is no saved profile and the target default is absent or has an empty model ID, display **“No model is configured for this target yet.”** In a terminal, offer **Configure a model** or **Cancel**. Ask for the Hugging Face repository ID, resolve and display a pinned revision, then let the operator review target-specific settings. If resolution fails, explain the failure and allow correction or cancellation. In unattended mode, exit nonzero before download or service startup and print the target-specific setup command, such as `make start TARGET=apple`, plus the option to provide a complete named profile.
3. For a valid profile, show the target, profile source, model ID, revision, context limit, relevant memory settings, and cache status together. Offer **Start**, **Edit and save**, or **Cancel**. Distinguish bundled defaults from saved settings. When editing, validate a candidate in memory against the selected runtime, including a positive context limit and, on NVIDIA, a GPU memory fraction greater than zero and at most one. Recheck cache status if the model or revision changes.
4. Save confirmed first-use settings and edits to the target's local profile by atomic replacement. Keep bundled defaults intact and exclude machine-local settings from version control. Canceling preserves the profile and running service. Unattended mode reads the selected profile without editing it. Supply gated-model credentials through the runtime environment or a secret mount.

## Text and image inputs

Show **Text only** or **Text and images** in the profile preview on first use and subsequent starts. Record the intended inputs as launcher metadata and pass only supported serving arguments to vLLM. Check vision support for the exact checkpoint, format, and pinned runtime on the selected target before downloading weights. For custom models, use checkpoint metadata as a hint and label unverified combinations explicitly. If a target is known to support only text for the selected checkpoint, explain that limitation before offering another profile. See [vLLM multimodal inputs](https://docs.vllm.ai/en/stable/features/multimodal_inputs/) and the [Metal model support matrix](https://docs.vllm.ai/projects/vllm-metal/en/latest/supported_models/).

For a vision-language profile, include the required image processor and vision weights in the cache check and expose the supported image limit per request. A text-only deployment should return a clear client error for an image request.

## Cache, deployment, and recovery

Inspect the same persistent cache the selected runtime will use (the mounted cache on NVIDIA or the native cache on macOS). Match the exact revision and required artifacts, including tokenizer files and weight shards. A snapshot directory alone is insufficient evidence of a complete download. Show cached, missing or partial, or unknown. Estimate remaining bytes only when the required file set is known. A metadata lookup may contact the Hub before confirmation. Weight downloads begin after Start. See the [Hugging Face dry-run interface](https://huggingface.co/docs/huggingface_hub/guides/download#dry-run-mode).

Keep model settings in the YAML. On NVIDIA, pass its path to Compose and apply changed settings even when only the contents of a mounted file changed. An unchanged, healthy deployment should stay running. Persist the selected profile for service restarts and configure the service to recover when Docker restarts. See [vLLM configuration files](https://docs.vllm.ai/en/stable/configuration/serve_args/#configuration-file) and [Compose startup behavior](https://docs.docker.com/reference/cli/docker/compose/up/).

On Apple, apply the selected profile when launching the native process. Track its status and report its logs on failure. Both targets should expose the same OpenAI-compatible streaming endpoint.

While vLLM loads, report starting and treat a refused connection or unsuccessful readiness probe as unavailable. Report ready only after the configured probe succeeds. On process exit or a configurable deadline, return a failure with the affected model, recent sanitized diagnostics, and a command to inspect service logs. Preserve the cache for retry. Retain the last successfully deployed profile so the operator can restore it and relaunch after a failed configuration change.

## Implementation and verification order

| Deliverable | Acceptance evidence |
| --- | --- |
| Target detection and first-use setup | Simulate ARM64 Linux with NVIDIA, Apple Silicon macOS, and an unavailable explicit target. For each target without a default model, verify the first-use notice, cancellation without writes or downloads, confirmed profile creation, reuse on second start, and a nonzero unattended failure with setup instructions. |
| Profile selection and interactive editor | Use temporary profile directories to exercise first launch, saved settings, explicit selection, malformed YAML, cancel after editing, and interrupted writes. Verify cancel preserves files and never invokes service startup. |
| Cache preview and unattended launch | Use fixtures for empty, partial, complete, and unverifiable caches. Verify changing only serving limits retains the cache identity. Run the unattended entry point with stdin closed and verify the exact profile passed to the selected runtime. |
| Compose integration and recovery | Validate the rendered Compose configuration. Exercise delayed readiness, timeout, and process exit with a disposable service. Verify a changed profile is applied, a failed deployment returns nonzero, and the previous configuration can be restored. |
| Input capability acceptance | On each target advertised for vision, send a text question and an inline image with a known answer through the public chat endpoint. Change the image while keeping the question fixed and verify that the answer changes appropriately. For a text-only profile, verify a text completion succeeds and an image request returns a clear client error. |
| NVIDIA production acceptance | On a supported GPU, start with an empty disposable cache, confirm the download, wait for readiness, and send a streaming completion. Edit a serving limit and relaunch with the same revision. Verify the new setting and reuse of the weights. Restart Docker and repeat the request without a terminal. |
| Apple development acceptance | On a supported Mac, record chip, unified memory, macOS, plugin version, and model revision. Verify cold and cached starts, readiness, and a streaming completion using the same client request as NVIDIA. |

Before shipping the NVIDIA default, select and record a tested image digest, model revision, GPU and driver, and the context and memory settings used. Measure cold and cached startup on that host to choose a readiness deadline. Hardware acceptance on both targets remains pending.
