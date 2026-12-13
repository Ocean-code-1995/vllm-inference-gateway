"""Parse inference bearer credentials before checking live grants."""

import re
from pathlib import Path

from inference_gateway.access.grants import Identity
from inference_gateway.access.policy import verify_key

TOKEN = re.compile(r"gw_([0-9a-f]{24})\.[A-Za-z0-9_-]{43}")


def authenticate(directory: Path, header: str) -> Identity | None:
    """Verify a bearer key and intersect its grants with the live account.

    Args:
        directory: Mounted credential directory.
        header: Sole Authorization field.
    Returns:
        Current identity or None for an invalid credential. Store errors propagate.
    """
    scheme, _, token = header.partition(" ")
    match = TOKEN.fullmatch(token)
    if scheme.lower() != "bearer" or not match:
        return None
    return verify_key(directory, match[1], token)
