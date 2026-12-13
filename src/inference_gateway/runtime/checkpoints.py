"""Inspect and cache pinned model checkpoints for offline serving."""

import json
from pathlib import Path
from typing import Any, Literal, overload

from huggingface_hub import DryRunFileInfo, hf_hub_download, snapshot_download

from inference_gateway.profiles.models import ModelServingProfile


# Support flat safetensors checkpoints. Use the same selection for preview and download.
PATTERNS = [
    "*.safetensors",
    "*.json",
    "*.txt",
    "*.model",
    "*.tiktoken",
    "*.jinja",
    "*.vocab",
    "*.merges",
]
EXCLUDE = ["*/*", "*.bin", "optimizer*"]


@overload
def snapshot(
    profile: ModelServingProfile, cache: Path, *, dry_run: Literal[True], **kwargs: Any
) -> list[DryRunFileInfo]:
    """Resolve the pinned files selected for this launch.

    Args:
        profile: Model ID and pinned revision.
        cache: Local Hugging Face Hub cache.
        dry_run: Whether to preview the files without fetching weights.
        **kwargs: Additional Hub options such as local_files_only.

    Returns:
        Per-file cache and download metadata.
    """
    ...


@overload
def snapshot(
    profile: ModelServingProfile,
    cache: Path,
    *,
    dry_run: Literal[False] = False,
    **kwargs: Any,
) -> str:
    """Resolve the pinned files selected for this launch.

    Args:
        profile: Model ID and pinned revision.
        cache: Local Hugging Face Hub cache.
        dry_run: Whether to preview the files without fetching weights.
        **kwargs: Additional Hub options such as local_files_only.

    Returns:
        The local directory of the pinned snapshot.
    """
    ...


def snapshot(
    profile: ModelServingProfile, cache: Path, **kwargs: Any
) -> str | list[DryRunFileInfo]:
    """Select the same checkpoint artifacts for preview and download.

    Args:
        profile: Settings identifying the model and pinned revision.
        cache: Directory containing the Hugging Face Hub cache.
        **kwargs: Hub download options such as dry_run and local_files_only.

    Returns:
        The snapshot directory, or per-file metadata for a dry run.
    """
    return snapshot_download(
        profile.model,
        revision=profile.revision,
        cache_dir=cache,
        allow_patterns=PATTERNS,
        ignore_patterns=EXCLUDE,
        **kwargs,
    )


def cached_files(
    profile: ModelServingProfile, cache: Path, manifest: Path
) -> Path | None:
    """Check cached snapshot files against a recorded manifest.

    Args:
        profile: Validated model serving settings.
        cache: Directory containing the Hugging Face Hub cache.
        manifest: Path to the saved list of expected filenames and byte sizes.

    Returns:
        The snapshot directory when all recorded sizes match, otherwise None.
    """
    if not manifest.is_file():
        return None
    root = Path(snapshot(profile, cache, local_files_only=True))
    files = json.loads(manifest.read_text())
    if files and all(
        (root / name).is_file() and (root / name).stat().st_size == size
        for name, size in files
    ):
        return root
    return None


def preview(
    profile: ModelServingProfile, cache: Path, manifest: Path
) -> tuple[str, list[tuple[str, int]] | None]:
    """Estimate the remaining weight download without fetching weights.

    Args:
        profile: Validated model serving settings.
        cache: Directory containing the Hugging Face Hub cache.
        manifest: Path to the saved list of expected filenames and byte sizes.

    Returns:
        Display status and optional filename/byte-size pairs for a new manifest.
    """
    try:
        if cached_files(profile, cache, manifest):
            return "Cached locally", None
    except (OSError, ValueError):
        pass
    try:
        files = snapshot(profile, cache, dry_run=True)
    except (OSError, RuntimeError) as error:
        return f"Unknown ({type(error).__name__}); startup may download files", None
    if any(item.filename is None or item.file_size is None for item in files):
        return "Unknown (incomplete Hub metadata); startup may download files", None
    if not any(
        item.filename and item.filename.endswith(".safetensors") for item in files
    ):
        raise ValueError("This launcher requires a flat safetensors checkpoint.")
    missing = [item for item in files if item.will_download]
    total = sum(item.file_size for item in missing if item.file_size is not None)
    state = (
        f"{len(missing)} files to download ({total / 1024**3:.2f} GiB)"
        if missing
        else "Cached locally"
    )
    return state, [
        (item.filename, item.file_size)
        for item in files
        if item.filename is not None and item.file_size is not None
    ]


def check_vision(profile: ModelServingProfile, cache: Path, target: str) -> None:
    """Check pinned checkpoint metadata for recognized vision capabilities.

    Args:
        profile: Validated model serving settings.
        cache: Directory containing the Hugging Face Hub cache.
        target: Selected local runtime, either apple or nvidia.

    Returns:
        None for text inputs or compatible metadata. Unsupported configurations raise ValueError.
    """
    if profile.inputs != "text-image":
        return
    try:
        config_path = hf_hub_download(
            profile.model,
            "config.json",
            revision=profile.revision,
            cache_dir=cache,
            local_files_only=True,
        )
    except OSError:
        config_path = hf_hub_download(
            profile.model, "config.json", revision=profile.revision, cache_dir=cache
        )
    config = json.loads(Path(config_path).read_text())
    if not any(
        key in config
        for key in ("vision_config", "vision_tower", "mm_vision_tower", "visual")
    ):
        raise ValueError(
            "No recognized vision configuration in this checkpoint. Select a supported vision profile."
        )
    quant = config.get("quantization_config") or {}
    if (
        target == "apple"
        and config.get("model_type") in {"qwen3_5", "qwen3_5_moe"}
        and quant.get("quant_method") == "fp8"
    ):
        raise ValueError(
            "The pinned Metal runtime serves this FP8 checkpoint as text only."
        )
    print(
        "Vision checkpoint detected. Image support on this runtime needs an image-request test."
    )
