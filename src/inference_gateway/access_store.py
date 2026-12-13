"""SQLite access transactions, schema initialization and audit history."""

import json
import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (id TEXT PRIMARY KEY, policy TEXT NOT NULL, disabled INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS credentials (
 id TEXT PRIMARY KEY, account TEXT REFERENCES accounts(id), verifier TEXT NOT NULL,
 metadata TEXT NOT NULL, created INTEGER, expires INTEGER, revoked INTEGER,
 operation TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS collections (
 id TEXT PRIMARY KEY, account TEXT REFERENCES accounts(id), verifier TEXT UNIQUE,
 metadata TEXT NOT NULL, created INTEGER NOT NULL, expires INTEGER NOT NULL,
 recipient TEXT, operation TEXT UNIQUE NOT NULL, status TEXT NOT NULL,
 finished INTEGER, credential TEXT REFERENCES credentials(id));
CREATE INDEX IF NOT EXISTS pending_collections ON collections(status,expires);
CREATE TABLE IF NOT EXISTS events (
 id INTEGER PRIMARY KEY AUTOINCREMENT, at INTEGER NOT NULL, actor TEXT NOT NULL,
 action TEXT NOT NULL, subject TEXT NOT NULL, result TEXT NOT NULL, details TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audit (at INTEGER, actor TEXT, action TEXT, subject TEXT);
"""


@contextmanager
def database(directory: Path, *, write: bool = False) -> Iterator[sqlite3.Connection]:
    """Open one short transaction, serializing changes before checking grants.

    Args:
        directory: Private host directory or read-only runtime mount.
        write: Allow host management to initialize and mutate the store.
    Yields:
        Connection closed after commit or rollback.
    """
    path = directory / "access.sqlite3"
    if write:
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not path.exists():
            path.touch(mode=0o600, exist_ok=True)
    db = sqlite3.connect(
        path.resolve().as_uri() + ("?mode=rw" if write else "?mode=ro"),
        uri=True,
        timeout=1,
    )
    db.row_factory = sqlite3.Row
    try:
        with db:
            if write:
                db.execute("PRAGMA foreign_keys=ON")
                db.executescript(SCHEMA)
                db.execute("BEGIN IMMEDIATE")
            yield db
    finally:
        db.close()


def check_store(directory: Path, *, initialize: bool = False) -> None:
    """Verify that the access store is readable even when no keys are active.

    Args:
        directory: Private host directory or read-only runtime mount.
        initialize: Allow the host launcher to create the schema on first use.
    Returns:
        None after checking the columns used by authentication.
    """
    try:
        with database(directory, write=initialize) as db:
            db.execute(
                """SELECT c.id,c.verifier,c.metadata,c.expires,c.revoked,a.policy,a.disabled
                FROM credentials c JOIN accounts a ON c.account=a.id LIMIT 0"""
            )
    except sqlite3.Error as exc:
        raise ValueError(
            "Access store unavailable. Check the mount and database schema."
        ) from exc


def record_event(
    directory: Path, actor: str, action: str, subject: str, result: str
) -> None:
    """Append an operational event using public identifiers only.

    Args:
        directory: Access store directory.
        actor: Authenticated identity or anonymous marker.
        action: Fixed operation name.
        subject: Public resource identifier.
        result: Outcome category.
    Returns:
        None after the event commits.
    """
    with database(directory, write=True) as db:
        db.execute(
            "INSERT INTO events(at,actor,action,subject,result,details) VALUES(?,?,?,?,?,?)",
            (int(time.time()), actor, action, subject, result, "{}"),
        )


def audit_events(directory: Path, limit: int = 100) -> list[dict[str, object]]:
    """Read recent changes including records from before the event migration.

    Args:
        directory: Access store directory initialized by host management.
        limit: Maximum records, or minus one for a full host export.
    Returns:
        Newest records first with JSON-compatible public details.
    """
    with database(directory) as db:
        return [
            dict(dict(row), details=json.loads(row["details"]))
            for row in db.execute(
                """SELECT id,at,actor,action,subject,result,details FROM events
            UNION ALL SELECT -rowid,at,actor,action,subject,'success','{}' FROM audit
            ORDER BY at DESC,id DESC LIMIT ?""",
                (limit,),
            )
        ]
