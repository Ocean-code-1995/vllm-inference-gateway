"""Local operator identities and short-lived session records."""

import os
import pwd
from dataclasses import dataclass

from .provider import Role


def host_actor() -> str:
    """Identify a privileged local operation from the effective operating-system UID.

    Returns:
        Local username with a namespace distinct from federated identities.
    """
    return "host:" + pwd.getpwuid(os.geteuid()).pw_name


@dataclass(frozen=True)
class Session:
    """A short-lived server-side operator session."""

    actor: str
    role: Role
    expires: float
    csrf: str
