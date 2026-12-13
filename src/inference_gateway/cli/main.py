"""Operate a single-node inference gateway."""

import argparse
import sqlite3
from collections.abc import Sequence
from pathlib import Path

from pydantic import ValidationError

from . import administration, credentials, serving


def main(root: Path | None = None, argv: Sequence[str] | None = None) -> None:
    """Parse operator commands without loading site configuration for help.

    Args:
        root: Default installation directory, otherwise the working directory.
        argv: Explicit arguments for wrappers, otherwise the process arguments.
    Returns:
        None on success. Invalid arguments exit with status 2.
    """
    parser = argparse.ArgumentParser(
        prog="gateway",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Examples:
  gateway start --target apple
  gateway --root /opt/inference/current start --profile site --non-interactive
  gateway keys list --json
  gateway smoke""",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=root or Path.cwd(),
        help="Installation directory for settings, state and relative paths (default: current directory)",
    )
    commands = parser.add_subparsers(dest="group", required=True, metavar="COMMAND")
    serving.register(commands)
    credentials.register(commands)
    administration.register(commands)
    args = parser.parse_args(argv)
    try:
        args.root = args.root.resolve()
        if not args.root.is_dir():
            parser.error("--root must name an existing installation directory.")
        args.handler(args)
    except ValidationError as exc:
        fields = ", ".join(
            ".".join(map(str, issue["loc"]))
            for issue in exc.errors(include_input=False)
        )
        parser.error(
            f"Invalid settings for {fields}. Check gateway {args.group} --help."
        )
    except (sqlite3.Error, OSError, EOFError):
        parser.error(
            "Check file permissions, storage, input and any existing account or key IDs."
        )
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
