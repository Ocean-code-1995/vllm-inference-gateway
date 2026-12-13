# Manage a single model deployment from the console

The [operator console](../../src/inference_gateway/api/management/app.py) already runs independently of the model and supports launching [host-approved profiles](../../src/inference_gateway/operations/deployments.py) through **Deployments**. The remaining goal is interactive model management.

After host setup, an operator should be able to open **Models** with an empty cache, download a pinned Hugging Face revision, configure it, deploy it and stream a reply in **Chat**. Models stays available during startup, shutdown and failed replacements. Support one host and one active deployment across Apple Metal and NVIDIA Docker.

## 1. Keep Models available independently

Preserve the independent management service, loopback binding, operator authentication and origin checks. Keep inference credentials scoped to inference. Verify that stopping Apple launchd or NVIDIA Compose leaves management and the existing Chat URL accessible during restarts.

- Show the active target, model ID, pinned revision, public name, context window and readiness. List cached revisions and free space on the configured cache volume. Distinguish an empty deployment from a failed probe.
- Treat an unreachable gateway or a 503 from `/readyz` as unavailable for Chat. Require 200 with the expected public name and a matching deployment record before enabling **Open in Chat**. A replacement may reuse the same public name.

**Verify** with browser tests for empty, loading, ready, stopped and failed states. Check that unauthenticated requests and inference keys cannot read operator data or invoke management actions. Stop the serving processes and reload Models.

## 2. Download and configure

Share [checkpoint handling](../../src/inference_gateway/runtime/checkpoints.py) and [profile validation](../../src/inference_gateway/profiles/models.py) with the CLI. Keep terminal prompts in the CLI and runtime credentials on the host.

- Resolve a model ID and optional revision to a commit. Preview missing bytes when known, check free disk space and download while the current model keeps serving. Show progress, safe errors and retry. Mark a revision usable only after snapshot verification.
- Edit supported settings for the selected target, including public name, input capabilities and context window. Show saved and running values separately. Validate on the server before saving and explain which changes require redeployment.
- Give long operations persistent IDs and observable stages. Reconcile interrupted work after service restarts. Make retries safe and coordinate conflicting CLI and UI operations through shared locks.

**Verify** cache hits, partial transfers, gated access, low disk space, duplicate submissions and browser refresh. Submit the same invalid profile through both entry points. Confirm edits and downloads leave an existing chat stream running.

## 3. Deploy, recover and test

Use the [runtime lifecycle](../../src/inference_gateway/runtime/contract.py) for deploy, replace and stop. Validate the candidate before interrupting service. Preview the change, warn about active requests and require confirmation for replacement or stop. Reject a stale confirmation if the running deployment changed.

Show startup stages and a recovery action on failure. Preserve the [last working profile](../handbook/operations/startup.md) and its weights. Offer **Restore** and probe it again. On a first launch failure, return to editable settings. Once ready, open a fresh Chat with the verified public name, refreshed capabilities and context limit. Use the existing inference authentication flow.

**Verify** a cold Qwen download through the first streamed reply on Apple, then stop and restart from cache. Force a failed replacement, restore the previous model and stream again. Race CLI and UI deployments and confirm only one proceeds. Repeat on [NVIDIA](hardware-acceptance.md#nvidia-console) and track [vision verification](hardware-acceptance.md#vision) separately. Record hardware, driver where applicable, runtime, revision, settings and workload for each run.

### Startup failure diagnostics

The [launcher](../../src/inference_gateway/operations/serving.py) reports a failed process or readiness timeout with a log inspection command. Add the affected model name and a short sanitized diagnostic excerpt. Test unattended startup with both failures and missing logs. Preserve the recovery profile and keep credentials and prompt contents out of the excerpt.

## 4. Remove revisions and observe memory

- Preview reclaimable disk bytes accounting for shared files. Confirm the exact revision and recheck under lock before deletion. Protect active, downloading and recovery revisions. Limit deletion to managed snapshots. Refresh inventory and free space after success or partial failure.
- Show a short, bounded history during inference. Label each sample with time, units and scope. Show system RAM and discrete GPU memory where available. On Apple show unified memory pressure or availability and label any runtime allocations separately. Avoid adding overlapping measurements. Mark stale or unsupported readings explicitly. Treat apparent headroom as an estimate.

**Verify** with temporary caches containing shared files and protected revisions, including a deployment change after preview. Compare idle and streaming readings with host tools on each target. Simulate missing telemetry and verify Chat remains usable.

## Review and closeout

Keep host installation, emergency CLI recovery, remote administration, multi-model scheduling and Grafana outside this delivery. Restrict new write operations to authorized operators.

Move the plan to review with test evidence and links to outstanding hardware checks. After acceptance, document setup, deployment, cleanup and recovery in the [startup guide](../handbook/operations/startup.md) and the Models-to-Chat workflow in the [console guide](../handbook/operations/gateway-api.md#test-a-model-in-the-browser). Link the accepted sections before archiving.
