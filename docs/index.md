# Gateway documentation

| Question | Where to look |
| --- | --- |
| How do I start a model or recover a deployment? | [Startup guide](handbook/operations/startup.md) |
| How do I configure the gateway? | [Launcher settings](handbook/operations/startup.md#configure-the-gateway) and [gateway policy](handbook/operations/gateway-api.md#gateway-policy) |
| How do I call the gateway or interpret a streamed response? | [Gateway API](handbook/operations/gateway-api.md#public-api-contract) |
| How do I test a model in the browser and read its metrics? | [Model Test Chat](handbook/operations/gateway-api.md#test-a-model-in-the-browser) |
| Where does a change belong? | [Repository structure](handbook/development/repository-structure.md) |
| What vLLM concepts should I learn? | [Concepts video](handbook/development/vllm-concepts.md) |
| What are we planning or still verifying? | [To-dos](todos/) |
| Which implementations are under review? | [Review records](review/) |
| What informed our benchmark plans? | [Research](research/) |

Start plans in `docs/todos/`. Move an implemented plan to `docs/review/` while it awaits acceptance. Document accepted behavior in the handbook by reader task and keep historical plans in `docs/review/archive/`. Record outstanding hardware checks explicitly.
