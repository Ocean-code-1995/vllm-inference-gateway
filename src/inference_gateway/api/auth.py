"""Issue opaque client keys and authenticate against revocable disk verifiers."""

import hashlib
import hmac
import re
import secrets
from pathlib import Path

from ..persistence import write_atomic

ID = re.compile(r"[0-9a-f]{24}")
TOKEN = re.compile(r"gw_([0-9a-f]{24})\.[A-Za-z0-9_-]{43}")


def issue(directory: Path) -> str:
    """Issue a client credential.

    Args:
        directory: Private verifier directory.
    Returns:
        The bearer key, exposed only at issuance.
    """
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    identifier = secrets.token_hex(12)
    token = f"gw_{identifier}.{secrets.token_urlsafe(32)}"
    write_atomic(
        directory / identifier, hashlib.sha256(token.encode()).hexdigest().encode()
    )
    return token


def revoke(directory: Path, identifier: str) -> None:
    """Remove a client's verifier.

    Args:
        directory: Verifier directory.
        identifier: Public key ID from issuance.
    Returns:
        None after revocation.
    """
    if not ID.fullmatch(identifier):
        raise ValueError("Invalid key ID.")
    (directory / identifier).unlink()


def authenticate(directory: Path, header: str) -> str | None:
    """Verify one bearer credential without caching revocation state.

    Args:
        directory: Verifier directory.
        header: HTTP Authorization value.
    Returns:
        The public key ID on success.
    """
    scheme, _, token = header.partition(" ")
    match = TOKEN.fullmatch(token)
    if scheme.lower() != "bearer" or match is None:
        return None
    identifier = match[1]
    try:
        verifier = (directory / identifier).read_bytes()
    except OSError:
        return None
    digest = hashlib.sha256(token.encode()).hexdigest().encode()
    return identifier if hmac.compare_digest(digest, verifier) else None


def require_keys(directory: Path) -> None:
    """Check that the deployment has at least one usable verifier.

    Args:
        directory: Verifier directory.
    Returns:
        None when an operator has configured access.
    """
    if directory.is_dir():
        for path in directory.iterdir():
            if ID.fullmatch(path.name) and re.fullmatch(
                b"[0-9a-f]{64}", path.read_bytes()
            ):
                return
    raise ValueError(
        "Issue a client key with make key-issue before starting inference."
    )
