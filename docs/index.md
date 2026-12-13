# Gateway documentation

[Getting started](how-to/getting-started.md) walks through a first deployment. Browse the [how-to guides](how-to/README.md) for short tasks, including [creating a key](how-to/create-an-api-key.md), [starting the console](how-to/start-the-console.md) and [connecting a client](how-to/connect-a-client.md).

## Handbook and project records

| Question | Where to look |
| --- | --- |
| Which security controls belong to the gateway and which belong to the customer? | [Security layers and responsibilities](handbook/operations/security-layers.md) |
| How do employees, applications and operators share one deployment? | [Customer workflow and diagrams](handbook/operations/customer-workflow.md) |
| How do I deliver a key to another operator or team? | [One-time handover](how-to/onboard-a-consumer.md) and [managed configuration](handbook/operations/access.md#managed-collection) |
| How do I issue, migrate or revoke credentials? | [Inference access](handbook/operations/access.md) |
| How do I start a model or recover a deployment? | [Startup guide](handbook/operations/startup.md) |
| How do I configure the gateway? | [Launcher settings](handbook/operations/startup.md#configure-the-gateway) and [gateway policy](handbook/operations/gateway-api.md#gateway-policy) |
| How do I call the gateway or interpret a streamed response? | [Gateway API](handbook/operations/gateway-api.md#public-api-contract) |
| How do I test a model in the browser and read its metrics? | [Model Test Chat](handbook/operations/gateway-api.md#test-a-model-in-the-browser) |
| How do the Python packages work together? | [Gateway package guides](../src/inference_gateway/README.md) |
| Where does a change belong? | [Repository structure](handbook/development/repository-structure.md) |
| What vLLM concepts should I learn? | [Concepts video](handbook/development/vllm-concepts.md) |
| How do we deliver and hand over a customer deployment? | [Delivery checklist](todos/customer-deployment.md) and [site guide](how-to/customer-installation.md) |
| What comes next for hardware validation, metrics and benchmarking? | [Single-node roadmap](roadmap.md) |
| How do I run the operator commands? | [Gateway CLI](how-to/use-the-cli.md) and [Make targets](../make/README.md) |
| Which operator features are planned? | [Model management](todos/model-management-console.md) |
| What needs live hardware verification? | [Hardware acceptance](todos/hardware-acceptance.md) |
| Which implementations are under review? | [Review records](review/) |
| What informed our benchmark plans? | [Research](research/) |

Start plans in `docs/todos/`. Move an implemented plan to `docs/review/` while it awaits acceptance. Document accepted behavior in the handbook by reader task and keep historical plans in `docs/review/archive/`. Record outstanding hardware checks explicitly.

## Maintain the guides

During feature review, check whether an operator or API consumer needs different instructions. Update the existing guide or add a guide for a distinct new task under `docs/how-to/`. Keep the [task index](how-to/README.md) current. In the review record, link the affected guide or briefly explain why the instructions still apply. Keep configuration details and rationale in the handbook and link the two directions. Verify commands, expected outcomes and links during feature review. Record any hardware-dependent checks still open.
