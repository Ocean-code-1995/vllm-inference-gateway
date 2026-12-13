"""Manage service accounts and keys using the shared access store."""

import argparse
import json
import os
import sys
from pathlib import Path

from inference_gateway.access.credentials import manage
from inference_gateway.access.grants import SCOPES, Account, Key
from inference_gateway.identity.sessions import host_actor

ACTIONS = {
    "accounts": {
        "create": "Create a service account with explicit grants",
        "update": "Replace the account policy and limits",
        "disable": "Block the account and its credentials",
        "list": "List service accounts and policies",
    },
    "keys": {
        "issue": "Issue a scoped key and reveal its secret once",
        "edit": "Update key permissions without changing expiry",
        "migrate": "Validate a legacy verifier or import it with --apply",
        "inspect": "Show metadata for one key",
        "list": "List key metadata including revoked keys",
        "rotate": "Issue a replacement while keeping the original active",
        "revoke": "Block a key on subsequent requests",
    },
}


def register(commands: argparse._SubParsersAction) -> None:
    """Register account and credential commands.

    Args:
        commands: Top-level operator subcommands.
    Returns:
        None after binding the supported actions and flags.
    """
    for group, actions in ACTIONS.items():
        summary = (
            "Manage service accounts and limits"
            if group == "accounts"
            else "Issue, inspect, rotate and revoke API keys"
        )
        parent = commands.add_parser(
            group,
            help=summary,
            description=summary,
            epilog=f"Example: gateway {group} list --json",
        )
        sub = parent.add_subparsers(dest="action", required=True)
        for action, description in actions.items():
            cmd = sub.add_parser(action, help=description, description=description)
            cmd.set_defaults(handler=run)
            if action in ("list", "inspect"):
                cmd.add_argument(
                    "--json", action="store_true", help="Print JSON (default)"
                )
            if action in ("issue", "rotate"):
                cmd.add_argument(
                    "--secret-file",
                    type=Path,
                    help="Write the secret to a new owner-only file and print only the key ID as JSON",
                )
            if action not in ("list", "issue"):
                cmd.add_argument(
                    "subject", metavar="ACCOUNT_ID" if group == "accounts" else "KEY_ID"
                )
            if action in ("create", "update", "issue", "edit", "migrate"):
                account = group == "accounts"
                cmd.add_argument(
                    "--scope",
                    action="append",
                    choices=SCOPES,
                    required=account,
                    help="Allowed operation (repeatable)",
                )
                cmd.add_argument(
                    "--model",
                    action="append",
                    required=account,
                    help="Public model name (repeatable)",
                )
                if account:
                    cmd.add_argument(
                        "--owner", required=True, help="Responsible person or team"
                    )
                    for limit, label in (
                        ("rpm", "Requests per minute"),
                        ("concurrent", "Simultaneous generations"),
                        ("daily", "Tokens per UTC day"),
                    ):
                        cmd.add_argument("--" + limit, type=int, help=label)
                else:
                    cmd.add_argument("--account", help="Owning service account ID")
                    cmd.add_argument("--name", help="Display name for this key")
                    cmd.add_argument(
                        "--days",
                        type=int,
                        help="Existing lifetime in days (expiry stays unchanged)"
                        if action == "edit"
                        else "Key lifetime in days (1–365)",
                    )
                    if action == "migrate":
                        cmd.add_argument(
                            "--apply",
                            action="store_true",
                            help="Commit the import after validation",
                        )


def run(args: argparse.Namespace) -> None:
    """Dispatch an access operation and keep secret output separate from diagnostics.

    Args:
        args: Parsed account or key operation with an absolute installation root.
    Returns:
        None after printing the inventory, receipt or one-time credential.
    """
    directory = args.root / ".gateway/keys"
    action = args.action
    subject = getattr(args, "subject", "")
    actor = host_actor()
    if action in ("list", "inspect"):
        records = manage(directory, actor, "list")[args.group]
        assert isinstance(records, list)
        if action == "inspect":
            records = [item for item in records if item["id"] == subject]
            if not records:
                raise ValueError("Unknown key. Check gateway keys list.")
        print(json.dumps(records, indent=2))
        return
    policy = None
    key = None
    if action in ("create", "update"):
        policy = Account(
            account=subject,
            owner=args.owner,
            scopes=args.scope,
            models=args.model,
            rpm=args.rpm,
            concurrent=args.concurrent,
            daily=args.daily,
        )
    if action in ("issue", "edit", "migrate"):
        key = key_settings(args)
    legacy = action == "migrate"
    sink = args.root / args.secret_file if getattr(args, "secret_file", None) else None
    if sink and (sink.exists() or sink.is_symlink() or not sink.parent.is_dir()):
        raise ValueError("Choose a new secret file in a protected directory.")
    result = manage(
        directory,
        actor,
        "issue" if legacy else action,
        subject,
        policy=policy,
        key=key,
        legacy=legacy,
        dry_run=legacy and not args.apply,
    )
    write_receipt(result, directory, actor, sink)


def key_settings(args: argparse.Namespace) -> Key:
    """Read missing key settings only when an operator can answer prompts.

    Args:
        args: Parsed key flags including optional repeated scopes and models.
    Returns:
        Validated key metadata. Missing unattended inputs raise ValueError.
    """
    for name in ("account", "name", "scope", "model", "days"):
        if getattr(args, name) is None:
            if not sys.stdin.isatty():
                raise ValueError(
                    "Supply --account, --name, --scope, --model and --days."
                )
            label = "scope (" + ", ".join(SCOPES) + ")" if name == "scope" else name
            print(label + " > ", end="", file=sys.stderr, flush=True)
            value = input().strip()
            setattr(
                args,
                name,
                value.split(",") if name in ("model", "scope") else value,
            )
    return Key(
        account=args.account,
        name=args.name,
        scopes=args.scope,
        models=args.model,
        days=args.days,
    )


def write_receipt(
    result: dict[str, object], directory: Path, actor: str, sink: Path | None
) -> None:
    """Deliver a one-time credential or a JSON change receipt.

    Args:
        result: Completed management operation.
        directory: Access store used to revoke a failed delivery.
        actor: Local operator responsible for the operation.
        sink: Optional new file for the secret.
    Returns:
        None after printing the receipt or secret. File failures revoke the new key.
    """
    if sink and "secret" in result:
        try:
            with os.fdopen(
                os.open(sink, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w"
            ) as stream:
                stream.write(str(result["secret"]))
                stream.flush()
                os.fsync(stream.fileno())
        except OSError:
            manage(directory, actor, "revoke", str(result["id"]))
            raise
        print(json.dumps({"id": result["id"]}))
    elif "secret" in result:
        print(result["secret"])
    else:
        print(json.dumps(result))
