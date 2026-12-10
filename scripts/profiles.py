"""Resolve launcher profiles and prepare pinned, offline model snapshots."""

import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any, Literal, TypeVar, overload

import yaml
from huggingface_hub import DryRunFileInfo, HfApi, hf_hub_download, snapshot_download
from huggingface_hub.utils import validate_repo_id


Profile = dict[str, Any]  # Decoded YAML, validated before launch.
Default = TypeVar("Default")


def write_atomic(path: Path, data: bytes) -> None:
    """Replace a file atomically using a temporary file in its directory.

    Args:
        path: Destination, including any parent directories to create.
        data: Complete replacement contents.

    Returns:
        None. The replacement is visible at path on success.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
    try:
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def save_yaml(path: Path, value: object) -> None:
    """Persist settings as YAML while preserving mapping order.

    Args:
        path: Destination YAML file.
        value: YAML-serializable settings.

    Returns:
        None. The serialized settings are written to disk.
    """
    write_atomic(path, yaml.safe_dump(value, sort_keys=False).encode())


def read_profile(directory: Path, name: str | None) -> tuple[Path, Profile]:
    """Resolve and load a profile for one hardware target.

    Args:
        directory: Directory holding this target’s profiles.
        name: Explicit profile stem, or None to prefer local over default.

    Returns:
        The selected path and its settings. An absent implicit default yields empty settings.
    """
    if name and not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*", name):
        raise ValueError(
            "Profile names may contain letters, digits, hyphens and underscores."
        )
    explicit = name is not None
    if not name:
        name = "local" if (directory / "local.yaml").exists() else "default"
    path = directory / f"{name}.yaml"
    if not explicit and name == "default" and not path.exists():
        return path, {}
    try:
        data = yaml.safe_load(path.read_text())
    except yaml.YAMLError as exc:
        raise ValueError(f"{path}: invalid YAML ({exc.problem})") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected a YAML mapping")  # noqa: TRY004 - invalid file contents
    return path, data


def validate(profile: Profile, target: str) -> None:
    """Check that a profile can be passed to the selected runtime.

    Args:
        profile: Validated or editable gateway settings keyed by their YAML names.
        target: Selected local runtime, either apple or nvidia.

    Returns:
        None on success. Invalid settings raise a validation error.
    """
    allowed = {"model", "revision", "inputs", "max-model-len", "images-per-request"}
    if target == "nvidia":
        allowed.add("gpu-memory-utilization")
    unknown = profile.keys() - allowed
    if unknown:
        raise ValueError(f"Unknown settings for {target}: {unknown}")
    validate_repo_id(profile["model"])
    if not isinstance(profile.get("revision"), str) or not re.fullmatch(
        r"[a-f0-9]{40}", profile["revision"]
    ):
        raise ValueError("Specify a full 40-character Hugging Face model commit SHA.")
    if profile.get("inputs") not in ("text", "text-image"):
        raise ValueError("Choose text or text-image inputs.")
    for key in ["max-model-len"] + (
        ["images-per-request"] if profile["inputs"] == "text-image" else []
    ):
        if type(profile.get(key)) is not int or profile[key] <= 0:
            raise ValueError(f"{key} must be a positive integer.")
    if target == "nvidia":
        fraction = profile.get("gpu-memory-utilization")
        if (
            isinstance(fraction, bool)
            or not isinstance(fraction, (int, float))
            or not 0 < fraction <= 1
        ):
            raise ValueError("gpu-memory-utilization must be in (0, 1].")


def edit(profile: Profile, target: str) -> Profile:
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
    validate(result, target)
    return result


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
    profile: Profile, cache: Path, *, dry_run: Literal[True], **kwargs: Any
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
    profile: Profile, cache: Path, *, dry_run: Literal[False] = False, **kwargs: Any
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
    profile: Profile, cache: Path, **kwargs: Any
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
        profile["model"],
        revision=profile["revision"],
        cache_dir=cache,
        allow_patterns=PATTERNS,
        ignore_patterns=EXCLUDE,
        **kwargs,
    )


def cached_files(profile: Profile, cache: Path, manifest: Path) -> Path | None:
    """Check cached snapshot files against a recorded manifest.

    Args:
        profile: Validated or editable gateway settings keyed by their YAML names.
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
    profile: Profile, cache: Path, manifest: Path
) -> tuple[str, list[tuple[str, int]] | None]:
    """Estimate the remaining weight download without fetching weights.

    Args:
        profile: Validated or editable gateway settings keyed by their YAML names.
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


def check_vision(profile: Profile, cache: Path, target: str) -> None:
    """Check pinned checkpoint metadata for recognized vision capabilities.

    Args:
        profile: Validated or editable gateway settings keyed by their YAML names.
        cache: Directory containing the Hugging Face Hub cache.
        target: Selected local runtime, either apple or nvidia.

    Returns:
        None for text inputs or compatible metadata. Unsupported configurations raise ValueError.
    """
    if profile["inputs"] != "text-image":
        return
    args = {
        "repo_id": profile["model"],
        "filename": "config.json",
        "revision": profile["revision"],
        "cache_dir": cache,
    }
    try:
        config_path = hf_hub_download(**args, local_files_only=True)
    except OSError:
        config_path = hf_hub_download(**args)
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
