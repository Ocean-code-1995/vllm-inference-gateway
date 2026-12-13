# Getting started

Go from a fresh checkout to your first streamed answer on Apple Silicon. You can start with **no model downloaded, no service account and no API key**. Open two terminals in the repository root and one browser tab.

| Where | What you do |
| --- | --- |
| Terminal 1 | On a private Mac, run `make console-trust` once per certificate, then `make console-local`. |
| Terminal 2 | Run `gateway start --target apple` to download and deploy the model. |
| Browser | Sign in, create a service account and copy its API key. |
| Same browser tab | Open **Chat**, connect with the API key and send a message. |

**You can skip `make console-build`.** It only builds the React files. The first command builds them automatically when needed. Use Terminal 2 for the initial deployment. The console can also launch preapproved profiles when explicitly enabled.

## Before you start

- Use a logged-in Apple Silicon Mac with macOS 15 or later. Have Make, uv, Python 3.10+, Node.js 24, npm and OpenSSL available. Allow network access for the first dependency and model downloads.
- Inference needs a separate [vLLM Metal 0.34.0 environment](https://github.com/vllm-project/vllm-metal/blob/v0.34.0/docs/installation.md). The launcher checks `VLLM_METAL_PYTHON`, then the Python beside `vllm` on your PATH, then `~/.venv-vllm-metal/bin/python`. None of these commands installs Metal. You can complete steps 1 and 3 without it by entering the planned public name manually.
- For a small text example, this guide uses [Qwen/Qwen3-0.6B](https://huggingface.co/Qwen/Qwen3-0.6B/tree/main). Allow space for the weights and runtime. You can substitute another compatible checkpoint. Use **`local-chat`** as its public name throughout.
- On Linux with NVIDIA, use a supported driver, NVIDIA Container Toolkit, Docker and Compose with GPU access. Replace the Apple command in step 2 with `gateway start --target nvidia`.

## 1. Start the console

On a private Mac, run this once in **Terminal 1** from the repository root.

```sh
make console-trust
```

Check the certificate path and fingerprint. If prompted, type `y` and approve the macOS prompt to trust this certificate for SSL in your login keychain. Skip this step on Linux. On managed hosts, follow the [site certificate instructions](start-the-console.md#managed-host).

Start the console in the same terminal. This is the only command you need on subsequent launches while the certificate is valid.

```sh
make console-local
```

Leave this terminal open. It prints a certificate fingerprint, the console URL and a temporary **operator credential**. Both commands reuse the same 30-day development certificate.

Open [https://127.0.0.1:8443/console/](https://127.0.0.1:8443/console/). If the browser does not trust the self-signed certificate, compare its SHA-256 fingerprint with Terminal 1 and follow your machine's approved local trust process. See [certificate renewal](start-the-console.md#prepare-only-the-certificate) when it expires.

Select **Operator sign-in** or open **Create or manage API keys** in a new tab. Enter the operator credential from Terminal 1. **API Keys** should appear beside **Chat**. An offline model is expected at this point.

## 2. Launch the model

In **Terminal 2**, from the same checkout, install the locked environment once and activate the [operator CLI](use-the-cli.md).

```sh
uv sync --locked
source .venv/bin/activate
gateway start --target apple
```

On an empty deployment, answer the prompts as follows.

| Prompt | First-run answer |
| --- | --- |
| Configure a model? | `y` |
| Hugging Face model ID | `Qwen/Qwen3-0.6B` or your chosen checkpoint |
| Model revision | Press Enter for `main`. The launcher resolves a pinned commit. |
| Inputs | `text` |
| Context limit in tokens | Press Enter to accept the suggested value. |
| GPU memory fraction, NVIDIA only | Review the suggested value for your device. |
| Public model name | Use `local-chat` for this example. |

Review the checkpoint, name and download estimate. Press **Enter** for **Save and start**. If the wrong name appears, press **e** to edit it first. Wait until Terminal 2 prints **Ready**. The first launch may take time while weights download and load.

Leave the logs running, or press Ctrl-C **after readiness** to exit the log viewer while inference continues. The gateway listens on `http://127.0.0.1:8000` by default. Keep using the operator console on **8443** in your browser.

The gateway can be ready without a key. At this point it denies inference until you grant access. Open **Overview** to check the model name and generation access.

## 3. Create the account and API key

Choose the model under **Add a deployed model** in the account form. Select the same model marked **Ready** on the key. If you already have a different deployment, substitute its public name throughout.

In **API Keys**, expand **Service accounts** and select **Create service account**.

| Field | Enter or select |
| --- | --- |
| Account ID | `documents` |
| Owner | Your name or team |
| Allowed models | `local-chat` |
| Permissions | `models:read`, `inference:generate` and `inference:tokenize` |
| Optional account limits | Leave blank for this first local test. |

Select **Create service account** to save. The allowed name reserves no GPU memory and downloads nothing. It tells the gateway which public model this account may use.

For this first chat, keep **Reveal immediately** selected. To test the handover in a private window instead, follow [Onboard a consumer](onboard-a-consumer.md) and return here with the collected Playground key.

1. Choose **Create API key**. Enter `playground` as the name and select `documents`.
2. Choose a lifetime, for example 90 days. Select **Playground**, check all three permissions and select **local-chat**.
3. Choose **Create secret key**. Copy the full `gw_…` secret into your approved secret manager before choosing **Done**. You cannot reveal it again.

Keep this tab open. The **operator credential** signs you into management. The **API key** connects Chat to the model. You do not need to export a shell variable for this browser workflow.

## 4. Send your first message

1. Return to the same [operator console](https://127.0.0.1:8443/console/) and select **Chat**.
2. Paste the API key from step 3 into **API key** and choose **Connect**.
3. Confirm that the model is **local-chat**. Send “Count from one to five in words.”

You’re connected when the reply streams into Chat and finishes. Open **API Keys** and expand `playground` to check the latest generation. If you have been signed out, use **Operator sign-in** again.

## Verify access and recovery on Apple Metal

For a manual access test, use a dedicated test key in Chat. Check **Usage** for the request, revoke just that key in **API Keys**, then reconnect with the same secret. Expect access to be denied. Check **Audit log** for the change. Create a replacement if you want to keep chatting.

For an optional recovery check, leave the console and Apple deployment running. In a third terminal at the repository root, run

```sh
make verify-apple
```

The check requires IPv4 loopback listeners for the console, gateway and Metal engine. It checks the live gateway for readiness and rejection of anonymous model discovery. If you changed the ports, use the same `CONSOLE_PORT` and `GATEWAY_PORT` settings.

A temporary gateway then uses your running engine for three short generations. It checks model permissions, token counting, rotation and revocation. It stops before backing up its own data, restores into a fresh directory, compares usage and audit history, rejects all old keys and generates with a new one. The final pass message confirms fresh inference after restore. The test removes its temporary files and leaves your accounts and keys alone.

This checks local bindings and gateway data recovery. For a customer host, also verify access from allowed and denied networks and rehearse rebuilding the host using the [installation guide](customer-installation.md).

## If you get stuck

[Check gateway health, model readiness, generation access and the client separately](troubleshoot-startup.md#identify-the-first-failing-check).

| Symptom | Check |
| --- | --- |
| Console reports `address already in use` | [Reuse the running console or choose another port](start-the-console.md#port-already-in-use). The failed launch’s credential cannot sign you in. |
| Chat opens but there is no operator sign-in | Open the HTTPS console on port 8443. Port 8000 serves Chat alone. |
| Startup cannot find Metal | Set `VLLM_METAL_PYTHON` to the Python executable in the environment containing vLLM Metal 0.34.0. Retry step 2. |
| The gateway is ready but Chat finds no model | In **API Keys → Service accounts → Edit**, choose the running model under **Add a deployed model** and save. Expand the key, choose **Edit permissions**, select the same name and save. Retry **Connect** with the existing key. |
| Chat rejects the credential | Use the full API key, including `gw_`. If you lost it, issue a replacement and revoke the old key. |
| Chat cannot reach the gateway | Start the gateway in Terminal 2. If you customized the gateway port, use the same `GATEWAY_PORT` in both terminals. |

## Next time

The account, key verifier, saved profile and cached weights persist. If the services are stopped, repeat `make console-local` and, in a second activated terminal, `gateway start --target apple` and accept **Start with saved settings**. Use the new operator credential printed at each console launch and reuse your saved API key until it expires or is revoked.

Ctrl-C in Terminal 1 stops management. To release the GPU, [stop the gateway and engine](stop-the-gateway.md). To use your model outside the browser, [connect a client](connect-a-client.md).
