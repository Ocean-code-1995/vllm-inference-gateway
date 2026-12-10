"""Select and read operator profiles, including unconfigured first-use defaults."""

import re
from pathlib import Path

import yaml

from .models import ProfileSettings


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
