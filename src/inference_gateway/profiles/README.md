# Model profiles

A profile ties a checkpoint and revision to the settings used for one deployment. Start with [loader.py](loader.py) for file selection and [models.py](models.py) for validation.

## Responsibilities

The profile describes the checkpoint, supported inputs, context limit and client-facing model name. The [runtime](../runtime/README.md) prepares the checkpoint and translates validated settings into engine configuration.

## Architecture

[Host settings](../config/README.md) select a target and optional profile name. The launcher reads the target’s [operator YAML](../../../model-profiles/). The [deployment controls](../operations/deployments.py) reuse the same loader and validation for approved selections.

## File structure

| Entry point | Responsibility |
| --- | --- |
| [choose](editor.py) | Guide interactive edits and resolve pinned revisions |
| [read_profile](loader.py) | Select a file and return its path and raw mapping |
| [parse_profile](models.py) | Validate the mapping for the chosen target |
| [ModelServingProfile](models.py) | Define shared fields, public model name and YAML serialization |
| [NvidiaModelServingProfile](models.py) | Validate NVIDIA-specific settings such as GPU memory utilization |

## Example flow

1. With no explicit name, the loader looks for `local.yaml` before `default.yaml`. An absent implicit default yields empty settings for first-use setup.
2. An explicitly requested missing file raises an error, preventing a silent switch to another model.
3. The validated profile pins a revision. `served_model_name` uses `public-model-name` when supplied and otherwise returns the checkpoint repository ID.
4. Clients and permission grants use that public name. Two hardware targets can expose the same name while loading different checkpoints.

## Related documentation

[Package overview](../README.md) · [Configure a model](../../../docs/how-to/configure-a-model.md) · [Startup tests](../../../tests/test_startup.py)
