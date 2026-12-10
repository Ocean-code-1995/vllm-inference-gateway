"""Prompt for model serving settings and resolve the selected Hub revision."""

import re
from typing import TypeVar

from huggingface_hub import HfApi
from huggingface_hub.utils import validate_repo_id

from inference_gateway.profiles.models import (
    ModelServingProfile,
    ProfileSettings,
    parse_profile,
)

Default = TypeVar("Default")


def edit(profile: ProfileSettings, target: str) -> ModelServingProfile:
    """Prompt for model settings and resolve the revision to a commit.

    Args:
        profile: Existing settings used as prompt defaults.
        target: Selected local runtime, either apple or nvidia.

    Returns:
        A newly validated profile ready for operator review.
    """

    def ask(label: str, default: Default) -> str | Default:
        """Read a stripped response, preserving the default on empty input.

        Args:
            label: Text identifying the setting.
            default: Value used when the operator presses Enter.

        Returns:
            The entered text or the original default value.
        """
        return input(f"{label} [{default or ''}]: ").strip() or default

    model = ask("Hugging Face model ID", profile.get("model"))
    if not isinstance(model, str):
        raise ValueError("Enter a Hugging Face model ID.")
    validate_repo_id(model)
    ref = (
        ask(
            "Model revision",
            profile.get("revision") if model == profile.get("model") else "main",
        )
        or "main"
    )
    revision = (
        ref
        if re.fullmatch(r"[a-f0-9]{40}", ref)
        else HfApi().model_info(model, revision=ref).sha
    )
    inputs = ask("Inputs (text / text-image)", profile.get("inputs", "text"))
    result = {"model": model, "revision": revision, "inputs": inputs}
    result["max-model-len"] = int(
        ask("Context limit in tokens", profile.get("max-model-len", 4096))
    )
    if inputs == "text-image":
        result["images-per-request"] = int(
            ask("Images per request", profile.get("images-per-request", 1))
        )
    if target == "nvidia":
        result["gpu-memory-utilization"] = float(
            ask("GPU memory fraction", profile.get("gpu-memory-utilization", 0.85))
        )
    public_name = ask(
        "Public model name (use the checkpoint ID for the default)",
        profile.get("public-model-name") or model,
    )
    if public_name != model:
        result["public-model-name"] = public_name
    return parse_profile(result, target)


def choose(profile: ProfileSettings, target: str) -> ModelServingProfile | None:
    """Offer profile editing with a retry after validation or I/O errors.

    Args:
        profile: Settings used to seed the editor.
        target: Selected local runtime, either apple or nvidia.

    Returns:
        Edited settings, or None when the operator cancels after an error.
    """
    while True:
        try:
            return edit(profile, target)
        except (ValueError, OSError) as exc:
            print(f"Profile error: {exc}")
            if input("Edit again? [y/N] ").strip().lower() != "y":
                return None
