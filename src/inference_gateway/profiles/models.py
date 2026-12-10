"""Validate operator settings for the selected serving runtime."""

from typing import Any, Literal

from huggingface_hub.utils import validate_repo_id
from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator

ProfileSettings = dict[str, Any]  # Untrusted YAML and interactive editor input.


class ModelServingProfile(BaseModel):
    """Pinned checkpoint and serving limits shared by the local runtimes."""

    model_config = ConfigDict(strict=True, frozen=True, extra="forbid")

    model: str
    public_model_name: str | None = Field(
        default=None, alias="public-model-name", max_length=256,
        pattern=r"^[A-Za-z0-9_-][A-Za-z0-9_.-]*(/[A-Za-z0-9_-][A-Za-z0-9_.-]*)*$",
    )
    revision: str = Field(min_length=40, max_length=40, pattern=r"^[a-f0-9]{40}$")
    inputs: Literal["text", "text-image"]
    max_model_len: int = Field(alias="max-model-len", gt=0)
    # Legacy text profiles may carry an unused value of any YAML type.
    images_per_request: object = Field(
        default=None, alias="images-per-request", validate_default=True
    )

    @property
    def served_model_name(self) -> str:
        """Resolve the model identifier exposed to API clients.

        Returns:
            The configured public name or, by default, the checkpoint repository ID.
        """
        return self.public_model_name or self.model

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


def parse_profile(profile: ProfileSettings, target: str) -> ModelServingProfile:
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
