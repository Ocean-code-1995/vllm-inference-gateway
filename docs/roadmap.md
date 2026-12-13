# Single-node inference roadmap

The goal is for an operator to install the gateway on a clean customer host, authorize an application, observe real traffic, recover from failure and hand the service to another team. The [project overview](../README.md) lists current features. This page describes the work and evidence still needed.

## 1. Verify deployment and handover

Apple Metal text inference and recovery have [local evidence](todos/customer-deployment.md#apple-site-01-observations-2026-12-13). Use the [hardware checklist](todos/hardware-acceptance.md) to record results separately for each platform.

- Compare cold and cached starts on Apple Silicon and NVIDIA. Check model discovery, readiness, incremental streaming, cancellation, vision with a compatible checkpoint and policy changes across restarts.
- Validate a Linux NVIDIA deployment with Docker Compose and NVIDIA Container Toolkit. Record a DGX Spark reference configuration only after testing on that hardware.
- Rehearse installation from a verified release on a clean host, including an offline run where required. Verify allowed and denied ingress, private engine access, operator identity and recipient sign-in.
- Have a second operator restore a backup, confirm old keys and invitations fail, grant fresh access and complete an authenticated request.

**Evidence** — A completed [site acceptance record](todos/customer-deployment.md) covering installation, operation, recovery and handover. Use the [operator CLI](how-to/use-the-cli.md) for startup and verification. Track additional console controls in the [model management plan](todos/model-management-console.md).

## 2. Locate latency and capacity limits

Today the gateway emits [structured request events](../src/inference_gateway/observability/README.md) and persists [usage accounting](handbook/operations/access.md). Extend those observations with engine and GPU measurements.

| Measurement point | Planned observations |
| --- | --- |
| Client and gateway | Time to first visible text, end-to-end latency, stream gaps, disconnects, denials and errors |
| Engine | Queue time, waiting and running requests, prefill and decode throughput, inter-token latency and preemptions |
| Hardware | GPU memory use, KV-cache occupancy, utilization and out-of-memory events |

Plan Prometheus collection and Grafana dashboards with bounded labels. Keep prompts, credentials and individual request IDs out of metric labels. Distinguish client-visible text chunks from engine tokens when interpreting stream gaps.

**Evidence** — Correlate a slow request with queueing, prefill, decoding, transport buffering or hardware pressure. Report p50, p95 and p99 with sample counts and a measurement window.

## 3. Build reproducible workload benchmarks

Drive the public API so the results include authentication, prompt counting, admission and streaming. Measure the engine separately to explain differences. Use synthetic or approved sanitized fixtures.

| Workload | Vary | Question |
| --- | --- | --- |
| Interactive chat | Short and long prompts, short answers and sustained generation | How quickly does the first text arrive and how smoothly does it continue? |
| Agent conversations | Repeated system and tool prefixes, short tool exchanges, growing history and context compression | How much work repeats between turns? |
| Mixed traffic | Request size, concurrency, arrival rate and bursts | When does queueing begin and how does overload affect other clients? |
| Long context | Prompt length near the context limit, output ceiling and simultaneous sessions | How much memory headroom remains under load? |

Record the chip or GPU, memory, OS, driver, runtime versions, image digest, model revision, precision, context limit, gateway policy and engine settings. Preserve workload distributions, seeds, warm-up, cache state, run duration and repetitions with each report.

**Evidence** — Another operator can reproduce the baseline and compare throughput, latency percentiles, rejection rates, failures and preemptions under equivalent conditions.

## 4. Tune against a measured baseline

Choose service targets with the customer before comparing configurations. An illustrative experiment might aim for p95 time to first token below 1.5 seconds and p95 inter-token latency below 60 ms at 12 concurrent requests, with no out-of-memory failures. These figures are hypothetical. Define how to count rejected requests and set a preemption threshold before testing.

- Compare `max_num_batched_tokens` and `max_num_seqs` with short interactive requests mixed into long prefills.
- Sweep `max_model_len`, `gpu_memory_utilization`, KV-cache settings and quantization while checking memory headroom and output quality.
- Compare prefix caching on repeated and unique prefixes. Evaluate chunked prefill under mixed traffic.
- Evaluate speculative decoding and tensor parallelism only where the model, runtime and hardware support them.

Change one variable at a time, repeat the baseline and publish trade-offs. Some experiments require additional runtime configuration support.

**Evidence** — A versioned profile and benchmark report with workload assumptions, known limits and rollback settings.

## 5. Recommend profiles for verified hardware

Use measured results to evaluate GPU detection, model compatibility checks and configuration recommendations. Show which hardware, revision and workload support each recommendation. Require an operator to review the selected profile before deployment.

Additional runtime backends and distributed serving remain longer-term possibilities. Single-node reliability and reproducible measurements come first.

[Documentation index](index.md) · [Hardware acceptance](todos/hardware-acceptance.md) · [Customer installation](how-to/customer-installation.md)
