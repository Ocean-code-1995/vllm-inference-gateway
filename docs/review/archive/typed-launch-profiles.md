# Plan for typed launch profiles

Accepted by the repository owner on 2026-12-10. The operator reference is [Serving profile settings](../../handbook/operations/startup.md#serving-profile-settings).

Compatibility fixtures reproduced the prior Apple and NVIDIA deployment identities. On an M4 MacBook Air, offline startup reused the healthy process and deployment for `mlx-community/Qwen3-0.6B-4bit` at revision `73e3e38d981303bc594367cd910ea6eb48349da8` with vLLM Metal 0.34.0. The smoke request returned three content chunks and the final `[DONE]` event. Live CUDA and image-inference acceptance remain in the [startup plan](../../todos/model-startup-plan.md).

Implementation branch — `refactor/typed-launch-profiles`, after the [runtime lifecycle refactor](runtime-lifecycle.md) and before the [authenticated gateway](../../todos/authenticated-gateway.md).

An operator should be able to run the same startup command against an existing profile and reuse the same healthy model process. The proposed change replaces the manually validated YAML dictionary with a Pydantic v2 `ModelServingProfile` inside Python. Existing profile files and cached checkpoints require no conversion.

## Ownership and validation boundary

Keep validators on the [profile models](../../../src/inference_gateway/profiles/models.py) and file selection in the [profile loader](../../../src/inference_gateway/profiles/loader.py). File selection, YAML parsing, prompts and Hub revision lookups remain ordinary functions. The [launcher](../../../scripts/start.py) should construct the model once a candidate is complete. Both interactive edits and unattended launches use the same validation path. Only successfully validated profiles reach cache preparation and runtime startup.

First use is a separate state. A missing implicit default or a bundled default with `model: null` should still offer configuration in a terminal and give actionable setup instructions in unattended mode. A missing explicitly named profile or malformed YAML should identify the file. Preserve the current precedence of explicit, local and default profiles, and the ability to cancel edits without writing.

## Implementation sequence

1. Capture compatibility fixtures before changing validation. Cover Apple text and image profiles, NVIDIA profiles, unconfigured defaults, and recovery files. Record each launchable fixture’s current engine configuration and deployment digest with fixed model paths.
2. Add Pydantic v2 as a direct launcher dependency and update the uv lockfile. Map Python attribute names to existing YAML aliases such as `max-model-len`, `images-per-request`, and `gpu-memory-utilization`. Reject unknown keys. Preserve the current Hub repository-ID check and requirement for a 40-character lowercase commit SHA. The editor can still resolve a tag before constructing the model.
3. Preserve the current value rules. Context length is a positive integer. Image profiles require a positive integer image limit. NVIDIA requires a numeric GPU memory fraction in (0, 1], and Apple rejects that field. Reject quoted numerics and booleans where the existing validator rejects them. Check the existing text-profile behavior for a supplied image limit before tightening it. Use the already-selected target as validation context so operators need no new YAML field.
4. Update the launcher, cache helpers and both runtime adapters to consume typed attributes. Keep the existing lifecycle protocol and engine configuration format. Translate validation failures into messages naming the source file and field. Reuse the atomic YAML writer for confirmed edits and successful recovery snapshots. Serialize using the existing aliases and preserve absent optional keys. Loading a profile alone must never rewrite it.
5. Compare the generated engine settings and digest to the fixtures. The [deployment directory](../../../src/inference_gateway/runtime/contract.py) depends on the sorted JSON representation of those settings. In particular, NVIDIA currently accepts both integer `1` and float `1.0` for GPU memory. They compare equal in Python but serialize differently. Test both representations before choosing coercion or serialization rules.

## Acceptance and recovery

| Scenario | Evidence |
| --- | --- |
| First use and invalid input | Interactive setup and cancellation work with the empty default. Unattended invalid input exits before download or service launch and identifies the relevant field. |
| YAML compatibility | Named, local, last-good and previous profiles round-trip with the expected keys and values. Existing files are still readable by the pre-migration launcher. |
| Runtime compatibility | For each fixture, compare exact engine JSON and digest against the recorded baseline. Verify image limits and target-specific settings alongside the model alias. Run the existing startup tests and static type checks. |
| Live Apple reuse | Record the healthy Qwen process ID and active deployment directory on the M4. Run `make start` with the same profile, confirm both are unchanged, then run `make smoke-stream`. Record runtime and model revisions. |
| NVIDIA evidence | Check generated configuration and identity using fixtures. Report live CUDA verification separately when hardware is available. |

If validation or serialization changes deployment identity, correct the model or serializer before rollout. Reverting the migration commit should let the previous launcher reuse the same YAML, recovery records and checkpoint cache.
