# Make targets

Run `make` or `make help` at the repository root to list commands. The default prints help without launching a model. Use the [operator CLI](../docs/how-to/use-the-cli.md) to start the gateway, verify a stream or manage credentials.

## Responsibilities

Make handles contributor workflows, local certificate setup and release packaging. Named gateway shortcuts remain available to existing scripts. Put argument validation and business logic in the installed Python package.

## Architecture

The [root Makefile](../Makefile) defines the locked uv runner and includes the modules below. Add a `##@ Group` heading and a trailing `## Description` on each public target. Help reads these comments in include order. Keep internal file targets undocumented in the listing.

## File structure

| Module | Examples |
| --- | --- |
| [gateway.mk](gateway.mk) | `make start TARGET=apple`, `make smoke-stream`, `make verify-apple`, credential shortcuts |
| [console.mk](console.mk) | `make console-local`, explicit certificate trust, managed TLS, frontend build and development |
| [development.mk](development.mk) | `make test`, `make lint`, `make docs-structure` |
| [release.mk](release.mk) | `make release-stage`, `make release-offline`, `make release-verify` |

## Example flow

1. `make start TARGET=apple` exports the requested target and invokes `uv run --locked gateway start`.
2. The [serving commands](../src/inference_gateway/cli/serving.py) resolve settings through the same loader as a direct CLI launch.
3. The [startup operation](../src/inference_gateway/operations/startup.py) prepares the model and waits for readiness. Failure propagates to Make.

Keep recipes compatible with GNU Make on macOS and Linux. [Release staging](../scripts/release.py) copies the root file, all `.mk` includes and the built UI. Release hosts can use the existing bundle without frontend source files. Run developer builds, tests and packaging from a checkout.

## Related documentation

[CLI package](../src/inference_gateway/cli/README.md) · [Console setup](../docs/how-to/start-the-console.md) · [Command tests](../tests/test_operator_cli.py)
