"""Read operator YAML without silently overwriting repeated keys."""

from pathlib import Path
from typing import Any

import yaml


class UniqueKeyLoader(yaml.SafeLoader):
    """Check explicit keys before PyYAML resolves merge aliases."""

    def compose_mapping_node(self, anchor: str | None) -> yaml.MappingNode:
        """Check each mapping before expanding any inherited keys.

        Args:
            anchor: Optional YAML anchor for later alias references.
        Returns:
            Mapping with distinct explicit keys, before any aliases are merged.
        """
        node = super().compose_mapping_node(anchor)
        seen = set()
        for key, _ in node.value:
            if not isinstance(key, yaml.ScalarNode):
                raise ValueError("Expected a scalar YAML key.")
            identity = (key.tag, key.value)
            if identity in seen:
                raise ValueError(
                    f"Duplicate key {key.value!r} on line {key.start_mark.line + 1}."
                )
            seen.add(identity)
        return node


def read_mapping(path: Path) -> dict[str, Any]:
    """Read a YAML configuration file and report errors without raw values.

    Args:
        path: Operator configuration or model profile.
    Returns:
        Parsed mapping with string keys for subsequent schema validation.
    """
    try:
        data = yaml.load(path.read_text(encoding="utf-8"), Loader=UniqueKeyLoader)
    except yaml.YAMLError:
        raise ValueError(f"{path}: invalid YAML.") from None
    except ValueError as exc:
        raise ValueError(f"{path}: {exc}") from None
    if not isinstance(data, dict) or not all(isinstance(key, str) for key in data):
        raise ValueError(f"{path}: expected a YAML mapping with string keys.")
    return data
