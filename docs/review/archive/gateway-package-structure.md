# Gateway package structure

Keep operator commands, URLs, session isolation and stored data compatible while reorganizing Python imports.

- Separate HTTP handlers for inference, operators and recipients. Verify gateway, session and one-time collection contracts.
- Share grant checks, usage and identity outside HTTP handlers. Enforce import boundaries in the test suite.
- Update launcher, CLI and container entry points. Check the installed command and application factory.
- Refresh the repository map. Confirmed the ownership table in the [development handbook](../../handbook/development/repository-structure.md#repository-structure).

## Verification

Accepted on 2026-12-13. The [repository map](../../handbook/development/repository-structure.md#repository-structure) lists the new package owners. The [package guides](../../../src/inference_gateway/README.md) trace example requests and link to their implementation. The [architecture tests](../../../tests/test_architecture.py) check direct imports. Existing operator commands, HTTP paths, ports and database formats remain unchanged. Custom Python import paths and direct Uvicorn invocations must use the new module names.

- The [how-to guides](../../how-to/README.md) need no edits. They use the same CLI commands and HTTP endpoints throughout the package move.
- The backend suite covers inference, operator guards, collection and launcher revision changes. The wheel exposed the CLI, Docker inference factory, console and collection application.
- All ten browser tests passed. A separate HTTPS handover used disposable state and the real console listener.
- The Apple M4 rehearsal used vLLM Metal 0.34.0 and `mlx-community/Qwen3-0.6B-4bit` at `73e3e38d981303bc594367cd910ea6eb48349da8`. Three sequential text streams capped at 16 tokens exercised collection, rotation and cold recovery.
- The [README](../../../README.md) screenshots used disposable account data. The Chat example streamed a palindrome function with a 256-token ceiling. The SDK example streamed a batching explanation with a 128-token ceiling. Both used the same Apple M4, Metal runtime and saved checkpoint revision as the rehearsal. The timing badges show one request and carry no performance guarantee.
- NVIDIA and customer-site checks remain in [hardware acceptance](../../todos/hardware-acceptance.md) and [customer deployment](../../todos/customer-deployment.md).
