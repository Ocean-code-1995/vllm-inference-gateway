"""Issue a gateway key on stdout or revoke its public ID."""

import argparse
from pathlib import Path

from inference_gateway.api.auth import issue, revoke


def main() -> None:
    """Manage verifiers for this repository.

    Returns:
        None after issuing or revoking a key.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("issue")
    commands.add_parser("revoke").add_argument("key_id")
    args = parser.parse_args()
    directory = Path(__file__).resolve().parents[1] / ".gateway/keys"
    if args.command == "issue":
        print(issue(directory))
    else:
        revoke(directory, args.key_id)


if __name__ == "__main__":
    main()
