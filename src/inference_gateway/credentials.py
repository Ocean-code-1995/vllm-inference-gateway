"""Host-only account and key operations shared by the console and CLI."""

import hashlib
import json
import re
import secrets
import sqlite3
import time
from pathlib import Path

from .access_store import database
from .grants import Account, Key, check

ID = re.compile(r"[0-9a-f]{24}")


def validate_key(db: sqlite3.Connection, key: Key) -> Account:
    """Validate current grants while holding the transaction lock.

    Args:
        db: Access database.
        key: Approved credential.
    Returns:
        Enabled account if all requested grants are still valid.
    """
    row = db.execute(
        "SELECT policy FROM accounts WHERE id=? AND disabled=0", (key.account,)
    ).fetchone()
    if not row:
        raise ValueError("Unknown or disabled account.")
    account = Account.model_validate_json(row[0])
    check(key, account)
    return account


def issue_credential(
    db: sqlite3.Connection,
    key: Key,
    now: int,
    operation: str | None,
    legacy_file: Path | None = None,
) -> dict[str, object]:
    """Insert a validated credential in the caller's write transaction.

    Args:
        db: Locked access store.
        key: Grants checked against a live account.
        now: Issuance time in Unix seconds.
        operation: Optional unique request identifier.
        legacy_file: Existing verifier for a migration instead of new issuance.
    Returns:
        Public identifier and, for new credentials only, the one-time secret.
    """
    result: dict[str, object] = {}
    if legacy_file:
        subject = legacy_file.name
        verifier = legacy_file.read_text()
        if not re.fullmatch(r"[0-9a-f]{64}", verifier):
            raise ValueError("Invalid legacy verifier.")
    else:
        subject = secrets.token_hex(12)
        token = f"gw_{subject}.{secrets.token_urlsafe(32)}"
        verifier = hashlib.sha256(token.encode()).hexdigest()
        result["secret"] = token
    db.execute(
        "INSERT INTO credentials VALUES(?,?,?,?,?,?,NULL,?)",
        (
            subject,
            key.account,
            verifier,
            key.model_dump_json(),
            now,
            now + key.days * 86400,
            operation,
        ),
    )
    return {**result, "id": subject}


def cancel_pending(
    db: sqlite3.Connection,
    actor: str,
    now: int,
    account: str | None = None,
    policy: Account | None = None,
) -> None:
    """Cancel stale approvals during restore, account disablement or grant reduction.

    Args:
        db: Write transaction changing the account or recovering the database.
        actor: Privileged identity making the change.
        now: Transition time in Unix seconds.
        account: Restrict to one account, or cancel all during recovery.
        policy: Retain pending grants still covered by this updated policy.
    Returns:
        None after invalidating verifiers and auditing affected links.
    """
    rows = db.execute(
        "SELECT id,metadata FROM collections WHERE status='pending' AND (? IS NULL OR account=?)",
        (account, account),
    ).fetchall()
    for row in rows:
        if policy:
            key = Key.model_validate_json(row[1])
            if key.models <= policy.models and key.scopes <= policy.scopes:
                continue
        db.execute(
            "UPDATE collections SET status='cancelled',finished=?,verifier=NULL WHERE id=?",
            (now, row[0]),
        )
        db.execute(
            """INSERT INTO events(at,actor,action,subject,result,details)
            VALUES(?,?,'collection.cancelled',?,'success',?)""",
            (
                now,
                actor,
                row[0],
                json.dumps({"reason": "account change" if account else "restore"}),
            ),
        )


def manage(
    directory: Path,
    actor: str,
    action: str,
    subject: str = "",
    *,
    policy: Account | None = None,
    key: Key | None = None,
    operation: str | None = None,
    legacy: bool = False,
    dry_run: bool = False,
) -> dict[str, object]:
    """Execute an authorized local operator action and audit its public identifiers.

    Args:
        directory: Private credential store.
        actor: Authenticated host operator.
        action: Account or key operation.
        subject: Public account or key ID.
        policy: Complete account settings for create or update.
        key: Proposed key metadata for issue or edit.
        operation: Unique issuance request ID for safe retries.
        dry_run: Roll back changes after validating migration.
        legacy: Import the selected legacy verifier without revealing its secret.
    Returns:
        Public inventory or change receipt with a secret only on first issuance.
    """
    with database(directory, write=True) as db:
        now = int(time.time())
        if action == "list":
            accounts = [
                dict(json.loads(row["policy"]), disabled=bool(row["disabled"]))
                for row in db.execute("SELECT * FROM accounts")
            ]
            keys = [
                dict(
                    json.loads(row["metadata"]),
                    id=row["id"],
                    created=row["created"],
                    expires=row["expires"],
                    revoked=row["revoked"],
                )
                for row in db.execute("SELECT * FROM credentials ORDER BY created DESC")
            ]
            return {"accounts": accounts, "keys": keys}
        previous = subject
        result: dict[str, object] = {}
        if action in ("create", "update") and policy:
            subject = policy.account
            check(policy, policy)
            if action == "create":
                db.execute(
                    "INSERT INTO accounts(id,policy) VALUES (?,?)",
                    (subject, policy.model_dump_json()),
                )
            elif not db.execute(
                "UPDATE accounts SET policy=? WHERE id=? AND disabled=0",
                (policy.model_dump_json(), subject),
            ).rowcount:
                raise ValueError("Unknown or disabled account.")
            if action == "update":
                cancel_pending(db, actor, now, subject, policy)
        elif action == "disable":
            if not db.execute(
                "UPDATE accounts SET disabled=1 WHERE id=?", (subject,)
            ).rowcount:
                raise ValueError("Unknown account.")
            cancel_pending(db, actor, now, subject)
        elif action == "revoke":
            if not db.execute(
                "UPDATE credentials SET revoked=? WHERE id=? AND revoked IS NULL",
                (now, subject),
            ).rowcount:
                raise ValueError("Unknown or revoked credential.")
        elif action in ("issue", "edit", "rotate"):
            if operation:
                existing = db.execute(
                    "SELECT id FROM credentials WHERE operation=?", (operation,)
                ).fetchone()
                if existing:
                    return {"id": existing[0]}
            if action != "issue":
                row = db.execute(
                    "SELECT * FROM credentials WHERE id=? AND revoked IS NULL AND expires>?",
                    (subject, now),
                ).fetchone()
                if not row:
                    raise ValueError("Unknown or inactive credential.")
                old = Key.model_validate_json(row["metadata"])
                if action == "rotate":
                    key = old
                elif not key or key.account != old.account:
                    raise ValueError("Cannot transfer a credential.")
                else:
                    key = key.model_copy(update={"days": old.days})
            if not key:
                raise ValueError("Missing key settings.")
            validate_key(db, key)
            if action == "edit":
                db.execute(
                    "UPDATE credentials SET metadata=? WHERE id=?",
                    (key.model_dump_json(), subject),
                )
            else:
                if legacy and not ID.fullmatch(subject):
                    raise ValueError("Invalid legacy ID.")
                result = issue_credential(
                    db, key, now, operation, directory / subject if legacy else None
                )
                subject = str(result["id"])
        else:
            raise ValueError("Invalid operation.")
        if dry_run:
            db.rollback()
            return {"validated": subject}
        # Only record public policy fields. Never include a verifier, operation token or secret.
        details: dict[str, object] = {}
        if action in ("create", "update") and policy:
            details = policy.model_dump(mode="json")
        elif action in ("issue", "edit", "rotate") and key:
            details = key.model_dump(mode="json")
            if action == "rotate":
                details["previous"] = previous
        db.execute(
            "INSERT INTO events(at,actor,action,subject,result,details) VALUES(?,?,?,?,?,?)",
            (
                now,
                actor,
                "migrate" if legacy else action,
                subject,
                "success",
                json.dumps(details),
            ),
        )
        result["id"] = subject
        return result
