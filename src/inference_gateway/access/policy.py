"""Read-only checks against live account and key policies."""

import hashlib
import hmac
import re
import time
from pathlib import Path

from .grants import Account, Identity, Key, ScopeName
from .store import database


def verify_key(directory: Path, key_id: str, token: str) -> Identity | None:
    """Verify a key and intersect its grants with the live account.

    Args:
        directory: Mounted credential directory.
        key_id: Public identifier parsed from the token.
        token: Complete credential to verify.
    Returns:
        Current identity or None for an invalid credential. Store errors propagate.
    """
    with database(directory) as db:
        row = db.execute(
            """SELECT verifier,metadata,policy FROM credentials c JOIN accounts a ON c.account=a.id
        WHERE c.id=? AND revoked IS NULL AND expires>? AND disabled=0""",
            (key_id, int(time.time())),
        ).fetchone()
    if not row or not hmac.compare_digest(
        hashlib.sha256(token.encode()).hexdigest(), row["verifier"]
    ):
        return None
    account = Account.model_validate_json(row["policy"])
    key = Key.model_validate_json(row["metadata"])
    scopes = account.scopes & key.scopes
    models = account.models & key.models
    if not scopes or not models:
        return None
    return Identity(key_id=key_id, policy=account, scopes=scopes, models=models)


def has_access(
    directory: Path, model: str, scope: ScopeName = "inference:generate"
) -> bool:
    """Find a credential with matching effective grants without exposing its secret.

    Args:
        directory: Initialized access directory.
        model: Public name of the deployment.
        scope: Required operation.
    Returns:
        True if an active key and its account both grant this action and model.
    """
    with database(directory) as db:
        for row in db.execute(
            """SELECT metadata,policy,verifier FROM credentials JOIN accounts
            ON credentials.account=accounts.id
            WHERE revoked IS NULL AND expires>? AND disabled=0""",
            (int(time.time()),),
        ):
            key = Key.model_validate_json(row["metadata"])
            account = Account.model_validate_json(row["policy"])
            if (
                model in key.models & account.models
                and scope in key.scopes & account.scopes
                and re.fullmatch("[0-9a-f]{64}", row["verifier"])
            ):
                return True
    return False
