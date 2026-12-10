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
from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator


ProfileSettings = dict[str, Any]  # Untrusted YAML and interactive editor input.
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


def read_profile(directory: Path, name: str | None) -> tuple[Path, ProfileSettings]:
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


class ModelServingProfile(BaseModel):
    """Pinned checkpoint and serving limits shared by the local runtimes."""

    model_config = ConfigDict(strict=True, frozen=True, extra="forbid")

    model: str
    revision: str = Field(min_length=40, max_length=40, pattern=r"^[a-f0-9]{40}$")
    inputs: Literal["text", "text-image"]
    max_model_len: int = Field(alias="max-model-len", gt=0)
    # Legacy text profiles may carry an unused value of any YAML type.
    images_per_request: object = Field(
        default=None, alias="images-per-request", validate_default=True
    )

    @field_validator("model")
    @classmethod
    def validate_model_id(cls, value: str) -> str:
        """Check Hub repository naming rules.

        Args:
            value: Hugging Face model identifier.
        Returns:
            The original repository identifier.
        """
        validate_repo_id(value)
        return value

    @field_validator("images_per_request")
    @classmethod
    def validate_image_limit(cls, value: object, info: ValidationInfo) -> object:
        """Require a positive integer when the runtime accepts images.

        Args:
            value: Supplied image limit, or None when absent.
            info: Previously validated fields, including input modality.
        Returns:
            The original value for lossless YAML serialization.
        """
        if info.data.get("inputs") == "text-image" and (
            type(value) is not int or value <= 0
        ):
            raise ValueError("images-per-request must be a positive integer.")
        return value

    def yaml_settings(self) -> ProfileSettings:
        """Serialize the operator-facing settings.

        Returns:
            The supplied YAML keys and values, using their original aliases.
        """
        return self.model_dump(by_alias=True, exclude_unset=True)


class NvidiaModelServingProfile(ModelServingProfile):
    """Serving profile with the required CUDA memory budget."""

    gpu_memory_utilization: int | float = Field(
        alias="gpu-memory-utilization", gt=0, le=1
    )


def validate(profile: ProfileSettings, target: str) -> ModelServingProfile:
    """Construct a serving profile for the selected runtime.

    Args:
        profile: Decoded YAML or complete editor settings.
        target: Selected hardware target.
    Returns:
        Validated settings retaining the original YAML scalar types.
    """
    if target == "nvidia":
        return NvidiaModelServingProfile.model_validate(profile)
    if target == "apple":
        return ModelServingProfile.model_validate(profile)
    raise ValueError(f"Unknown runtime target: {target}")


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
    return validate(result, target)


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
