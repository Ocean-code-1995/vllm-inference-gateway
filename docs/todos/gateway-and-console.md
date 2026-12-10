# Design plan for an authenticated gateway and test console

An operator should be able to start a model on either supported runtime and test it through the same authenticated HTTP interface used by applications. Today the launcher starts vLLM directly on loopback port 8000. Apple text inference, streaming, and cached restart have been exercised on an M4. NVIDIA and image inference still need target-hardware acceptance. See the [startup guide](../handbook/operations/startup.md) and [project roadmap](../../README.md).

## Delivery sequence

| Branch | Reviewable outcome |
| --- | --- |
| [Runtime lifecycle](../review/archive/runtime-lifecycle.md) · `refactor/runtime-lifecycle` | Preserve current serving behavior while giving the launcher a typed interface to its two runtimes. |
| [Authenticated gateway](authenticated-gateway.md) · `feat/authenticated-gateway` | Move the client endpoint behind bearer authentication and exercise it with the existing smoke test. |
| [Test console](test-console.md) · `feat/test-console` | Exercise the same public routes from a browser using a small TypeScript client module. |

Base each branch on the accepted preceding work. Before freezing the HTTP contract, inspect the donor UI's transport and skills using the review in the console plan. The donor repository path is still needed. Runtime refactoring can be evaluated independently.

## Two paths through the system

At startup, the Python launcher selects a runtime, resolves the checkpoint, starts the service and waits for readiness. At request time, an application or the UI sends an authenticated chat request to the gateway. The gateway validates input and capacity and forwards to the already-running model. GPU selection, process management and model downloads stay out of request handling.

The Python runtime protocol is internal. HTTP is the interface shared by the backend, browser client and external SDKs. Keep the public address stable across targets. Publish the behavior of standard inference routes and document gateway-specific capability fields separately. The [gateway plan](authenticated-gateway.md) owns the endpoint contract.

## End-to-end acceptance

Use the same model alias in discovery, capability lookup and chat. An unauthorized caller cannot consume inference. A client with a valid key can see incremental text and stop generation. A text-only deployment rejects images and the UI disables its image picker. Advertise verified image serving after an actual image request succeeds on the target. Record simulated results separately from hardware observations.
