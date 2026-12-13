"""Strict, ordered text and inline-image chat messages."""

import base64
import binascii
from io import BytesIO
from typing import Annotated, Literal

from PIL import Image
from pydantic import BaseModel, ConfigDict, Field

from inference_gateway.profiles.models import ModelServingProfile


class Payload(BaseModel):
    """Fields explicitly supported by this gateway."""

    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class TextMessageContent(Payload):
    """One user-supplied text item."""

    type: Literal["text"]
    text: str


class ImageUrl(Payload):
    """Inline image in the OpenAI URL envelope."""

    url: str


class ImageMessageContent(Payload):
    """One image attachment."""

    type: Literal["image_url"]
    image_url: ImageUrl


Content = Annotated[
    TextMessageContent | ImageMessageContent, Field(discriminator="type")
]


class ChatMessage(Payload):
    """One role and its ordered content."""

    role: Literal["system", "user", "assistant"]
    content: str | Annotated[list[Content], Field(min_length=1)]


class TemplateOptions(Payload):
    """Allowlisted template options for reasoning models."""

    enable_thinking: bool


class StreamOptions(Payload):
    """Options for usage reporting in the completion stream."""

    include_usage: bool


class ChatCompletionRequest(Payload):
    """Supported OpenAI-compatible completion request."""

    model: str
    messages: list[ChatMessage] = Field(min_length=1)
    stream: bool = False
    stream_options: StreamOptions | None = None
    max_tokens: int | None = Field(default=None, gt=0)
    temperature: float | None = Field(default=None, ge=0, le=2)
    top_p: float | None = Field(default=None, gt=0, le=1)
    chat_template_kwargs: TemplateOptions | None = None

    def validate_deployment(self, profile: ModelServingProfile) -> None:
        """Check model selection, modality, and image bounds before dispatch.

        Args:
            profile: Active deployment settings.
        Returns:
            None for a supported request.
        """
        if self.model != profile.served_model_name:
            raise ValueError("Unknown model.")
        images = [
            item.image_url.url
            for message in self.messages
            if isinstance(message.content, list)
            for item in message.content
            if isinstance(item, ImageMessageContent)
        ]
        if images and (
            profile.inputs != "text-image"
            or not isinstance(profile.images_per_request, int)
            or len(images) > profile.images_per_request
        ):
            raise ValueError("Image input exceeds this deployment's image limit.")
        for url in images:
            validate_image(url)


def validate_image(url: str) -> None:
    """Verify the encoded bytes, dimensions and declared image format.

    Args:
        url: Inline PNG or JPEG data URL.
    Returns:
        None after validating a single static image.
    """
    prefix, _, data = url.partition(",")
    expected = {"data:image/png;base64": "PNG", "data:image/jpeg;base64": "JPEG"}.get(
        prefix
    )
    if not expected or len(data) > 4 * ((4 * 1024**2 + 2) // 3):
        raise ValueError("Use inline PNG or JPEG images up to 4 MiB each.")
    try:
        raw = base64.b64decode(data, validate=True)
        if len(raw) > 4 * 1024**2:
            raise ValueError("Image exceeds 4 MiB.")
        with Image.open(BytesIO(raw), formats=[expected]) as image:
            if (
                image.width * image.height > 4_000_000
                or getattr(image, "n_frames", 1) != 1
            ):
                raise ValueError("Use a static image of at most 4 million pixels.")
            image.verify()
        with Image.open(BytesIO(raw), formats=[expected]) as image:
            image.load()
    except (OSError, SyntaxError, binascii.Error, Image.DecompressionBombError) as exc:
        raise ValueError("Invalid inline image.") from exc
