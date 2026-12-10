"""Prepare the private engine credential and immutable gateway configuration."""

import hashlib
import json
import secrets
from pathlib import Path

from ..persistence import write_atomic
from ..profiles.models import ModelServingProfile


def upstream_secret(state: Path) -> Path:
    """Get the upstream credential under the launcher's start lock.

    Args:
        state: Repository state directory.
    Returns:
        Path to the private bearer secret, created on first deployment.
    """
    path = state / "upstream.key"
    if not path.exists():
        write_atomic(path, secrets.token_urlsafe(48).encode())
    if not path.read_text().strip():
        raise ValueError("Empty private upstream credential.")
    return path


def gateway_config(state: Path, target: str, profile: ModelServingProfile) -> Path:
    """Write configuration under its stable content digest.

    Args:
        state: Repository state directory.
        target: Active serving runtime.
        profile: Validated model settings.
    Returns:
        Immutable settings file for the gateway process.
    """
    data = json.dumps(
        {"target": target, "profile": profile.yaml_settings()}, sort_keys=True
    ).encode()
    path = state / "api" / hashlib.sha256(data).hexdigest() / "gateway.json"
    write_atomic(path, data)
    return path
