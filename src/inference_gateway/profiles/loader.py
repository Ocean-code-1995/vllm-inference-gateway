"""Select and read operator profiles, including unconfigured first-use defaults."""

import re
from pathlib import Path

from ..config.yaml_loader import read_mapping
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
    directories = [directory]
    if directory.parent.name == "model-profiles":
        # Git cannot move ignored local profiles when an existing checkout upgrades.
        directories.append(directory.parent.parent / "profiles" / directory.name)
    for candidate in [name] if name else ["local", "default"]:
        for folder in directories:
            path = folder / f"{candidate}.yaml"
            if path.exists():
                return path, read_mapping(path)
    if name:
        raise FileNotFoundError(directory / f"{name}.yaml")
    return directory / "default.yaml", {}
