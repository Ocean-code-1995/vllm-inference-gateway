"""One-time grants. Only a successful claim creates an inference key."""

import hashlib
import json
import secrets
import sqlite3
import time
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from .access_store import database
from .credentials import issue_credential, validate_key
from .grants import Key


class Invitation(BaseModel):
    """Administrator-approved limits and optional federated recipient subject."""

    model_config = ConfigDict(extra="forbid")
    key: Key
    operation: str = Field(pattern=r"^[a-zA-Z0-9_-]{16,64}$")
    minutes: int = Field(strict=True, ge=1, le=60)
    recipient: str | None = Field(default=None, min_length=1, max_length=255)


def digest(token: str) -> str:
    """Hash a random collection capability.

    Args:
        token: Raw collection fragment.
    Returns:
        Hexadecimal SHA-256 verifier.
    """
    return hashlib.sha256(token.encode()).hexdigest()


def event(
    db: sqlite3.Connection,
    actor: str,
    action: str,
    subject: str,
    now: int,
    details: dict[str, object],
) -> None:
    """Audit the transition in the same transaction.

    Args:
        db: Locked database.
        actor: Operator or collecting identity.
        action: Lifecycle event.
        subject: Public collection ID.
        now: Unix seconds.
        details: Public metadata only.
    Returns:
        None after appending the event.
    """
    db.execute(
        "INSERT INTO events(at,actor,action,subject,result,details) VALUES(?,?,?,?, 'success',?)",
        (now, actor, "collection." + action, subject, json.dumps(details)),
    )


def invite(
    directory: Path, actor: str, request: Invitation, issuer: str | None
) -> dict[str, object]:
    """Create a pending grant without creating a usable credential.

    Args:
        directory: Access store directory.
        actor: Signed-in administrator.
        request: Proposed credential and link lifetime.
        issuer: Trusted issuer for managed collection, absent only on loopback.
    Returns:
        One-time fragment and deadline. Duplicate operations fail closed.
    """
    if bool(issuer) != bool(request.recipient) or (
        request.recipient
        and (
            not request.recipient.isprintable()
            or request.recipient.strip() != request.recipient
        )
    ):
        raise ValueError("Invalid recipient")
    recipient = f"{issuer}#{request.recipient}" if issuer else None
    with database(directory, write=True) as db:
        validate_key(db, request.key)
        now = int(time.time())
        expires = now + request.minutes * 60
        token = secrets.token_urlsafe(32)
        uid = secrets.token_hex(12)
        db.execute(
            """INSERT INTO collections(id,account,verifier,metadata,created,expires,recipient,operation,status)
            VALUES(?,?,?,?,?,?,?,?,'pending')""",
            (
                uid,
                request.key.account,
                digest(token),
                request.key.model_dump_json(),
                now,
                expires,
                recipient,
                request.operation,
            ),
        )
        event(
            db,
            actor,
            "created",
            uid,
            now,
            {
                **request.key.model_dump(mode="json"),
                "recipient": recipient,
                "expires": expires,
            },
        )
        return {"id": uid, "token": token, "expires": expires}


def cancel_invitation(directory: Path, actor: str, uid: str) -> None:
    """Cancel an unexpired link before it can be exchanged for a credential.

    Args:
        directory: Access store directory.
        actor: Authorized operator.
        uid: Public collection ID.
    Returns:
        None after invalidating the verifier and auditing the change.
    """
    with database(directory, write=True) as db:
        now = int(time.time())
        if not db.execute(
            """UPDATE collections SET status='cancelled',verifier=NULL,finished=?
            WHERE id=? AND status='pending' AND expires>?""",
            (now, uid, now),
        ).rowcount:
            raise ValueError("Unavailable")
        event(db, actor, "cancelled", uid, now, {})


def history(directory: Path) -> list[dict[str, object]]:
    """Record elapsed deadlines and return collection summaries.

    Args:
        directory: Access store directory.
    Returns:
        Collection summaries without bearer material.
    """
    with database(directory, write=True) as db:
        now = int(time.time())
        for row in db.execute(
            "SELECT id,expires FROM collections WHERE status='pending' AND expires<=?",
            (now,),
        ).fetchall():
            event(db, "system", "expired", row["id"], row["expires"], {})
        db.execute(
            "UPDATE collections SET status='expired',verifier=NULL,finished=expires WHERE status='pending' AND expires<=?",
            (now,),
        )
        return [
            dict(
                id=r["id"],
                account=r["account"],
                name=json.loads(r["metadata"])["name"],
                recipient=r["recipient"],
                created=r["created"],
                expires=r["expires"],
                status=r["status"],
                finished=r["finished"],
                credential=r["credential"],
            )
            for r in db.execute(
                "SELECT * FROM collections ORDER BY created DESC,rowid DESC"
            )
        ]


def collect(
    directory: Path, verifier: str, actor: str | None, claim: str | None = None
) -> dict[str, object]:
    """Inspect or consume a grant using the same live policy checks.

    Args:
        directory: Private access store.
        verifier: Digest of the presented collection token.
        actor: Verified issuer and subject, or None in local mode.
        claim: Expected public ID for explicit collection. Omit for preview.
    Returns:
        Approved metadata plus a fresh secret only on successful claim.
    """
    with database(directory, write=claim is not None) as db:
        now = int(time.time())
        row = db.execute(
            """SELECT * FROM collections WHERE verifier=? AND status='pending'
            AND expires>? AND recipient IS ?""",
            (verifier, now, actor),
        ).fetchone()
        if not row or (claim is not None and claim != row["id"]):
            raise ValueError("Unavailable")
        key = Key.model_validate_json(row["metadata"])
        account = validate_key(db, key)
        result: dict[str, object] = {
            "collection": row["id"],
            "key": key.model_dump(mode="json"),
            "expires": row["expires"],
            "daily": account.daily,
            "rpm": account.rpm,
            "concurrent": account.concurrent,
        }
        if claim is not None:
            issued = issue_credential(db, key, now, None)
            db.execute(
                "UPDATE collections SET status='collected',finished=?,credential=?,verifier=NULL WHERE id=?",
                (now, issued["id"], claim),
            )
            event(
                db,
                actor or "local:recipient",
                "collected",
                claim,
                now,
                {"credential": issued["id"], **key.model_dump(mode="json")},
            )
            result.update(issued)
        return result
