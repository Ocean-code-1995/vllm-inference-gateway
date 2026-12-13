"""Single-host UTC token reservations, separate from read-only authorization."""

import sqlite3
import time
from contextlib import closing
from pathlib import Path

from ..grants import Identity
from .request_diagnostics import RequestDiagnostics


def ledger(directory: Path) -> sqlite3.Connection:
    """Open the writable usage store adjacent to the policy mount.

    Args:
        directory: Usage directory on the local filesystem.
    Returns:
        Connection owned by the caller.
    """
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    file = directory / "usage.sqlite3"
    if not file.exists():
        file.touch(mode=0o600, exist_ok=True)
    db = sqlite3.connect(file, timeout=1)
    db.executescript("""
    CREATE TABLE IF NOT EXISTS usage(
      id TEXT PRIMARY KEY, account TEXT, credential TEXT, started INTEGER,
      prompt INTEGER, ceiling INTEGER, output INTEGER, charge INTEGER, status TEXT);
    CREATE INDEX IF NOT EXISTS account_time ON usage(account,started);
    CREATE INDEX IF NOT EXISTS credential_time ON usage(credential,started);
    """)
    return db


def reserve(
    directory: Path, identity: Identity, request_id: str, prompt: int, ceiling: int
) -> bool:
    """Serialize sibling key admissions and charge the full ceiling until settled.

    Args:
        directory: Usage store.
        identity: Authenticated caller.
        request_id: Gateway correlation ID.
        prompt: Engine prompt count.
        ceiling: Maximum completion tokens.
    Returns:
        True if reserved. Unknown outcomes retain the full provisional charge.
    """
    with closing(ledger(directory)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        now = int(time.time())
        start = now - now % 86400
        account = identity.policy.account
        limit = identity.policy.daily
        amount = prompt + ceiling
        if limit:
            used = db.execute(
                "SELECT COALESCE(SUM(charge),0) FROM usage WHERE account=? AND started>=? AND started<?",
                (account, start, start + 86400),
            ).fetchone()[0]
            if used + amount > limit:
                return False
        db.execute(
            "INSERT INTO usage VALUES(?,?,?,?,?,?,NULL,?,'provisional')",
            (request_id, account, identity.key_id, now, prompt, ceiling, amount),
        )
        return True


def settle(
    directory: Path, details: RequestDiagnostics, rejected: bool = False
) -> None:
    """Settle once, leaving uncertain or crashed dispatches fully charged.

    Args:
        directory: Usage store.
        details: Final observations including reported usage.
        rejected: Whether the engine definitively declined the work.
    Returns:
        None after recording known usage or retaining the provisional charge.
    """
    if rejected:
        with closing(ledger(directory)) as db, db:
            db.execute(
                "UPDATE usage SET charge=0,status='rejected' WHERE id=? AND status='provisional'",
                (details.request_id,),
            )
        return
    if details.output_tokens is None:
        return
    with closing(ledger(directory)) as db, db:
        db.execute(
            """UPDATE usage SET output=?, charge=prompt+?,status='settled'
        WHERE id=? AND status='provisional'""",
            (details.output_tokens, details.output_tokens, details.request_id),
        )


def report(directory: Path) -> list[dict[str, object]]:
    """Summarize today's usage and historical activity by key.

    Args:
        directory: Usage store.
    Returns:
        Key totals in tokens and last generation attempt in Unix seconds.
    """
    with closing(ledger(directory)) as db:
        db.row_factory = sqlite3.Row
        return [
            dict(row)
            for row in db.execute(
                """SELECT credential,account,MAX(started) AS last_used,
          SUM(CASE WHEN started>=?1 THEN charge ELSE 0 END) AS charged,
          SUM(CASE WHEN started>=?1 THEN 1 ELSE 0 END) AS requests,
          SUM(CASE WHEN status='provisional' THEN 1 ELSE 0 END) AS provisional
          FROM usage GROUP BY credential,account""",
                (int(time.time()) // 86400 * 86400,),
            )
        ]
