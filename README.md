# ***Inference Gateway***
---
---

A production-oriented platform for deploying open-source language models behind a secure, observable, and OpenAI-compatible API.

The system is designed to run on NVIDIA DGX Spark as well as other CUDA-capable GPU environments using Docker and vLLM.

## Local startup

Issue a client key with `make key-issue`, then run `make start` for guided model selection on a supported host. See the [startup guide](docs/handbook/operations/startup.md) for runtime prerequisites, unattended deployment, and recovery.

## Goal

The goal is to provide more than a thin wrapper around `vllm serve`.

Inference Gateway should make self-hosted LLMs easier to deploy, operate, benchmark, and tune for real production workloads.

It will cover the full inference path:

```text
Client
→ API Gateway
→ Authentication and Validation
→ Request Scheduling
→ vLLM
→ GPU
→ Streaming Response
→ Metrics and Audit Logs
```

## Core Capabilities

### Model Serving

* OpenAI-compatible inference API
* Streaming chat completions
* Configurable models and context limits
* Quantized model support
* Model warm-up and readiness checks
* Graceful startup and shutdown

### Deployment

* Docker-based deployment
* NVIDIA Container Toolkit support
* DGX Spark and generic NVIDIA GPU compatibility
* Environment-based configuration
* Persistent model cache
* Reproducible local and on-premises setup

### Production API Layer

* API-key authentication
* Request validation
* Rate limiting and token limits
* Timeouts and request cancellation
* Structured error responses
* Health, readiness, and model-information endpoints

### Observability

The platform will measure the complete request lifecycle rather than only model throughput.

Key metrics include:

* Queue time
* Time to first token
* Inter-token latency
* End-to-end latency
* Prompt and generation throughput
* Input and output token counts
* Concurrent and waiting requests
* KV-cache utilization
* GPU memory utilization
* Request failures and preemptions
* P50, P95, and P99 latency

### Workload-Based Benchmarking

The benchmark suite will use realistic workload profiles instead of isolated tokens-per-second tests.

It will cover:

* Short and long prompts
* Short tool calls and long generations
* Repeated system and tool prefixes
* Agent conversations
* Context compression boundaries
* Mixed request sizes
* Different concurrency levels
* Burst traffic
* Prefix caching
* Chunked prefill
* Quantization
* Scheduler configuration

The objective is to identify whether latency comes from queueing, prefill, decode, API buffering, or insufficient GPU capacity.

### Performance Tuning

The platform will expose and evaluate relevant vLLM settings, including:

* `max_num_batched_tokens`
* `max_num_seqs`
* `max_model_len`
* `gpu_memory_utilization`
* Prefix caching
* Chunked prefill
* KV-cache configuration
* Quantization
* Speculative decoding
* Tensor parallelism

Configurations will be evaluated against explicit service targets such as:

```text
P95 time to first token below 1.5 seconds
P95 inter-token latency below 60 milliseconds
Support at least 12 concurrent requests
No out-of-memory failures
Minimal request preemption
```

Browse the [documentation index](docs/index.md) and [current repository structure](docs/handbook/development/repository-structure.md) for the implemented layout.

## Planned Architecture

```text
inference-gateway/
├── api/             # OpenAI-compatible endpoints and streaming
├── auth/            # API keys, quotas, and access policies
├── runtime/         # vLLM process and model lifecycle management
├── config/          # Model, hardware, and workload configuration
├── observability/   # Metrics, tracing, logging, and dashboards
├── benchmarks/      # Load tests and workload simulations
├── deployments/     # Docker and infrastructure configuration
├── tests/           # Unit, integration, and load tests
└── docs/            # Architecture and operational documentation
```

## Project Phases

### Phase 1 — Reliable Model Serving

* Dockerized vLLM deployment
* OpenAI-compatible API
* Streaming responses
* Health and readiness checks
* Configurable model loading

### Phase 2 — Production Controls

* Authentication
* Rate limiting
* Request validation
* Timeouts and cancellation
* Audit logging
* Structured error handling

### Phase 3 — Observability

* Request-level latency metrics
* vLLM and GPU metrics
* Prometheus integration
* Grafana dashboards
* P50, P95, and P99 reporting

### Phase 4 — Benchmarking and Tuning

* Realistic workload generator
* Concurrency and burst testing
* Prefix-cache experiments
* Prefill and decode analysis
* Quantization comparisons
* Reproducible benchmark reports

### Phase 5 — Hardware-Aware Optimization

* GPU and memory detection
* Model compatibility checks
* Automatic configuration recommendations
* Workload-driven tuning suggestions
* DGX Spark reference configuration

## Design Principles

* **Measure before optimizing**
* **Optimize for real workloads, not synthetic peak throughput**
* **Keep the deployment reproducible**
* **Preserve streaming across the complete request path**
* **Separate API concerns from inference-engine concerns**
* **Fail safely under overload**
* **Expose configuration decisions clearly**
* **Remain portable across supported NVIDIA GPU environments**

## Success Criteria

The project is successful when a team can:

1. Deploy a supported model using Docker.
2. Access it through a secure OpenAI-compatible API.
3. Stream responses without intermediate buffering.
4. Observe where latency occurs.
5. Benchmark the system using realistic traffic.
6. Tune the deployment against defined latency and concurrency targets.
7. Reproduce the same deployment on DGX Spark or another supported NVIDIA GPU.
8. Operate the service reliably without requiring detailed knowledge of vLLM internals.

## Status

This project is under active development.

The initial focus is reliable single-node inference with vLLM. Additional runtime backends, distributed deployment, and automated tuning may be added after the core serving and benchmarking foundations are stable.

