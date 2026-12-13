"""Console, reporting and offline recovery commands."""

import argparse
import json
from pathlib import Path

from inference_gateway.access.store import audit_events, check_store
from inference_gateway.access.usage import report
from inference_gateway.operations.recovery import snapshot_state


def register(commands: argparse._SubParsersAction) -> None:
    """Register host operations and read-only reports.

    Args:
        commands: Top-level operator subcommands.
    Returns:
        None after binding each command to its handler.
    """
    server = commands.add_parser(
        "console",
        help="Serve the HTTPS operator console",
        description="Start the loopback console with an existing TLS certificate and private key.",
    )
    server.add_argument(
        "--cert", required=True, type=Path, help="Certificate chain in PEM format"
    )
    server.add_argument(
        "--key", required=True, type=Path, help="Private key file in PEM format"
    )
    server.add_argument(
        "--port", default=8443, type=int, help="HTTPS port (default: 8443)"
    )
    server.set_defaults(handler=console)
    usage = commands.add_parser(
        "usage",
        help="Show token charges by key",
        description="Show daily usage and last activity by key.",
    )
    usage.add_argument("--json", action="store_true", help="Print JSON (default)")
    usage.set_defaults(handler=reports)
    audit = commands.add_parser(
        "audit",
        help="Export audit history as JSON lines",
        description="Write one JSON record per audit event.",
    )
    audit.set_defaults(handler=reports)
    for action, summary in (
        ("backup", "Back up stopped gateway state"),
        ("restore", "Restore offline and revoke all recovered keys"),
    ):
        cmd = commands.add_parser(
            action,
            help=summary,
            description=summary
            + ". Stop services first. Choose a new destination directory.",
        )
        if action == "restore":
            cmd.add_argument(
                "source", type=Path, help="Backup directory containing checksums.json"
            )
        cmd.add_argument("destination", type=Path, help="New directory for the result")
        cmd.set_defaults(handler=recovery)


def console(args: argparse.Namespace) -> None:
    """Start the HTTPS console with explicit TLS material.

    Args:
        args: Installation, port and certificate options.
    Returns:
        None after the listener stops.
    """
    from inference_gateway.api.management.app import serve

    if not 1 <= args.port <= 65535:
        raise ValueError("--port must be between 1 and 65535.")
    serve(args.root, args.root / args.cert, args.root / args.key, args.port)


def reports(args: argparse.Namespace) -> None:
    """Read usage or export the audit log.

    Args:
        args: Selected report and installation directory.
    Returns:
        None after writing JSON to standard output.
    """
    state = args.root / ".gateway"
    if args.group == "usage":
        print(json.dumps(report(state / "usage"), indent=2))
    else:
        check_store(state / "keys", initialize=True)
        for event in audit_events(state / "keys", -1):
            print(json.dumps(event))


def recovery(args: argparse.Namespace) -> None:
    """Run a cold backup or restore into a fresh destination.

    Args:
        args: Source, destination and operation selected by the operator.
    Returns:
        None after publishing the verified snapshot.
    """
    restore = args.group == "restore"
    source = args.root / args.source if restore else args.root / ".gateway"
    snapshot_state(source, args.root / args.destination, restore=restore)
