"""Offline recovery of a quiesced single-node deployment into fresh storage."""

import hashlib
import json
import os
import sqlite3
import tempfile
import time
from contextlib import closing
from pathlib import Path

from inference_gateway.access.credentials import cancel_pending
from inference_gateway.access.store import check_store, record_event
from inference_gateway.identity.sessions import host_actor
from inference_gateway.persistence import write_atomic

DATABASES = ("keys/access.sqlite3", "usage/usage.sqlite3")
PROFILES = tuple(
    f"{target}/{name}.yaml"
    for target in ("apple", "nvidia")
    for name in ("last-good", "previous")
)


def digest(path: Path) -> str:
    """Hash a file in bounded memory.

    Args:
        path: Regular file to read.
    Returns:
        Hexadecimal SHA-256 digest.
    """
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def snapshot_state(source: Path, destination: Path, *, restore: bool) -> None:
    """Copy stopped ledger and policy stores into an isolated new directory.

    Args:
        source: Stopped deployment state or verified backup directory.
        destination: New directory under protected storage.
        restore: Verify recorded hashes and invalidate all restored credentials.
    Returns:
        None after integrity checks and publication. Existing data is never replaced.
    """
    if destination.exists() or destination.is_symlink():
        raise ValueError("Choose a new directory. Existing state cannot be replaced.")
    files = [*DATABASES, *(name for name in PROFILES if (source / name).is_file())]
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        stage = Path(temp) / "state"
        stage.mkdir(mode=0o700)
        if restore:
            manifest = json.loads((source / "checksums.json").read_text())
            if set(manifest) != set(files) or any(
                digest(source / name) != manifest[name] for name in files
            ):
                raise ValueError("Backup file list or digest mismatch.")
        for name in files:
            src, dst = source / name, stage / name
            if src.is_symlink() or not src.is_file():
                raise ValueError("Missing or invalid backup input.")
            if name in PROFILES:
                write_atomic(dst, src.read_bytes())
                continue
            dst.parent.mkdir(mode=0o700)
            dst.touch(mode=0o600)
            with (
                closing(
                    sqlite3.connect(src.resolve().as_uri() + "?mode=ro", uri=True)
                ) as reader,
                closing(sqlite3.connect(dst)) as writer,
            ):
                reader.backup(writer)
                if writer.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise ValueError("SQLite integrity check failed.")
                if name.startswith("usage"):
                    writer.execute("SELECT id,charge,status FROM usage LIMIT 0")
        check_store(stage / "keys", initialize=False)
        if restore:
            check_store(stage / "keys", initialize=True)
            with closing(sqlite3.connect(stage / DATABASES[0])) as db, db:
                db.execute(
                    "UPDATE credentials SET revoked=CAST(strftime('%s','now') AS INTEGER) WHERE revoked IS NULL"
                )
                cancel_pending(db, host_actor(), int(time.time()))
            record_event(
                stage / "keys",
                host_actor(),
                "restore",
                "all credentials revoked",
                "success",
            )
        else:
            write_atomic(
                stage / "checksums.json",
                json.dumps(
                    {name: digest(stage / name) for name in files}, sort_keys=True
                ).encode(),
            )
        os.rename(stage, destination)
