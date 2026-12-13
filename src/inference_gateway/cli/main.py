"""Local credential administration. Run from the repository with uv run gateway."""

import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path

from pydantic import ValidationError

from inference_gateway.access.credentials import manage
from inference_gateway.access.grants import SCOPES, Account, Key
from inference_gateway.access.store import audit_events, check_store
from inference_gateway.access.usage import report
from inference_gateway.identity.sessions import host_actor


def main(root: Path | None = None) -> None:
    """Parse local operator commands and report only safe validation errors.

    Args:
        root: Repository root, defaulting to the current directory.
    Returns:
        None after the requested change or server shutdown.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=root or Path.cwd())
    commands = parser.add_subparsers(dest="group", required=True)
    server = commands.add_parser("console")
    server.add_argument("--cert", required=True, type=Path)
    server.add_argument("--key", required=True, type=Path)
    server.add_argument("--port", default=8443, type=int)
    commands.add_parser("usage")
    commands.add_parser("audit")
    backup = commands.add_parser("backup")
    backup.add_argument("destination", type=Path)
    restore = commands.add_parser("restore")
    restore.add_argument("source", type=Path)
    restore.add_argument("destination", type=Path)
    for group, actions in {
        "accounts": ["create", "update", "disable", "list"],
        "keys": ["issue", "edit", "migrate", "inspect", "list", "rotate", "revoke"],
    }.items():
        sub = commands.add_parser(group).add_subparsers(dest="action", required=True)
        for action in actions:
            cmd = sub.add_parser(action)
            if action in ("issue", "rotate"):
                cmd.add_argument("--secret-file", type=Path)
            if action not in ("list", "issue"):
                cmd.add_argument("subject")
            if action in ("create", "update", "issue", "edit", "migrate"):
                cmd.add_argument("--scope", action="append", choices=SCOPES)
                cmd.add_argument("--model", action="append")
                if group == "accounts":
                    cmd.add_argument("--owner", required=True)
                    for limit in ("rpm", "concurrent", "daily"):
                        cmd.add_argument("--" + limit, type=int)
                else:
                    cmd.add_argument("--account")
                    cmd.add_argument("--name")
                    cmd.add_argument("--days", type=int)
                    if action == "migrate":
                        cmd.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    base = args.root.resolve()
    directory = base / ".gateway" / "keys"
    try:
        if args.group in ("backup", "restore"):
            from inference_gateway.operations.recovery import snapshot_state

            snapshot_state(
                getattr(args, "source", directory.parent),
                args.destination,
                restore=args.group == "restore",
            )
            return
        if args.group == "console":
            from inference_gateway.api.management.app import serve

            serve(base, args.cert, args.key, args.port)
            return
        if args.group == "audit":
            check_store(directory, initialize=True)
            for event in audit_events(directory, -1):
                print(json.dumps(event))
            return
        if args.group == "usage":
            print(json.dumps(report(directory.parent / "usage"), indent=2))
            return
        action = args.action
        subject = getattr(args, "subject", "")
        actor = host_actor()
        if action in ("list", "inspect"):
            records = manage(directory, actor, "list")[args.group]
            assert isinstance(records, list)
            if action == "inspect":
                records = [item for item in records if item["id"] == subject]
                if not records:
                    parser.error("Unknown key.")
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
            for name in ("account", "name", "scope", "model", "days"):
                if getattr(args, name) is None:
                    if not sys.stdin.isatty():
                        parser.error(
                            "Supply --account, --name, --scope, --model and --days."
                        )
                    label = (
                        "scope (" + ", ".join(SCOPES) + ")" if name == "scope" else name
                    )
                    print(label + " > ", end="", file=sys.stderr, flush=True)
                    value = input().strip()
                    setattr(
                        args,
                        name,
                        value.split(",") if name in ("model", "scope") else value,
                    )
            key = Key(
                account=args.account,
                name=args.name,
                scopes=args.scope,
                models=args.model,
                days=args.days,
            )
        legacy = action == "migrate"
        sink = getattr(args, "secret_file", None)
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
    except (ValidationError, sqlite3.Error, OSError, EOFError):
        parser.error(
            "Invalid settings or inaccessible store. Check grants, IDs and file permissions."
        )
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
