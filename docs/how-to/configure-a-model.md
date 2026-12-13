# Configure a model

[Activate the operator CLI](use-the-cli.md) before running `gateway` commands.

Choose a supported checkpoint that fits your host. For a first launch, [create a key](create-an-api-key.md) for the name you intend to expose. For a replacement, review who already has access to that name before changing the checkpoint.

1. Run `gateway start`. Choose **y** at the first-use prompt or **e** at the review screen to edit saved settings.
2. Enter the Hugging Face repository ID and a revision. The editor resolves a branch or tag to a pinned commit. Use a checkpoint with flat safetensors files.
3. Choose `text` or `text-image`. Review the context limit, image count if applicable and GPU memory fraction on NVIDIA.
4. Type the exact public name granted to the key, such as `local-chat`. Check the resolved revision, download estimate and limits. Choose **q** to cancel or press Enter for **Save and start**.
5. Check the printed profile path and wait for **Ready**. Run `gateway smoke` with the matching key exported.

Edited settings go to `model-profiles/<target>/local.yaml` after preflight. For a separate named configuration, copy a validated profile to another YAML file in that directory and run `gateway start --profile example` for `example.yaml`. See [profile settings](../handbook/operations/startup.md#serving-profile-settings) and [recovery](troubleshoot-startup.md).
