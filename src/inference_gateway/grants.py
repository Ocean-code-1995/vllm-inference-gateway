"""Account and credential policies shared by management and inference."""

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SCOPES = ("models:read", "inference:generate", "inference:tokenize")
ScopeName = Literal["models:read", "inference:generate", "inference:tokenize"]


class Grants(BaseModel):
    """Explicit, non-empty sets of actions and public aliases."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    scopes: frozenset[ScopeName] = Field(min_length=1)
    models: frozenset[str] = Field(min_length=1)


class Account(Grants):
    """Stable service identity and optional account-wide ceilings."""

    account: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    owner: str = Field(min_length=1, max_length=100)
    rpm: int | None = Field(default=None, gt=0, le=1000000)
    concurrent: int | None = Field(default=None, gt=0, le=10000)
    daily: int | None = Field(default=None, gt=0, le=10**12)


class Key(Grants):
    """Public credential metadata."""

    account: str
    name: str = Field(min_length=1, max_length=100)
    days: int = Field(gt=0, le=365)


class Identity(Grants):
    """Effective permissions for one request."""

    key_id: str
    policy: Account


def check(grants: Grants, parent: Account) -> None:
    """Reject invalid aliases and privilege expansion.

    Args:
        grants: Requested key or account rights.
        parent: Maximum permitted grants.
    Returns:
        None after validating every scope and alias.
    """
    if not grants.scopes <= parent.scopes or not grants.models <= parent.models:
        raise ValueError("Grants exceed account permissions.")
    if any(
        len(m) > 256
        or not re.fullmatch(
            r"[A-Za-z0-9_-][A-Za-z0-9_.-]*(/[A-Za-z0-9_-][A-Za-z0-9_.-]*)*", m
        )
        for m in grants.models
    ):
        raise ValueError("Invalid public model alias.")
