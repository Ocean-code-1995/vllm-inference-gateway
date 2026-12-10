"""Atomically persist launcher configuration and recovery files."""

import os
import tempfile
from pathlib import Path

import yaml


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
