"""Start inference and exercise the running gateway."""

import argparse
import asyncio
import subprocess
import sys

import yaml

from inference_gateway.config.loader import load_settings


def register(commands: argparse._SubParsersAction) -> None:
    """Expose launcher flags and the streaming check.

    Args:
        commands: Top-level operator subcommands.
    Returns:
        None after binding startup and smoke commands.
    """
    launch = commands.add_parser(
        "start",
        help="Configure or launch a local model",
        description="Select a runtime and profile, prepare the checkpoint and wait for readiness.",
        epilog="Example: gateway start --target nvidia --profile coding --non-interactive",
    )
    launch.add_argument(
        "--target", choices=["apple", "nvidia"], help="Runtime (default: detect host)"
    )
    launch.add_argument("--profile", help="Saved profile name without .yaml")
    launch.add_argument(
        "--non-interactive",
        action="store_true",
        default=None,
        help="Require a configured model and exit after readiness",
    )
    launch.add_argument(
        "--timeout", type=int, help="Serving readiness deadline in seconds"
    )
    launch.add_argument("--expected-digest", help=argparse.SUPPRESS)
    launch.set_defaults(handler=start)
    check = commands.add_parser(
        "smoke",
        help="Check streaming with GATEWAY_API_KEY",
        description="Discover a model and verify multiple content chunks and [DONE]. Set GATEWAY_API_KEY with models:read and inference:generate.",
    )
    check.set_defaults(handler=smoke)


def start(args: argparse.Namespace) -> None:
    """Launch with the same configuration precedence as the compatibility scripts.

    Args:
        args: Parsed target, profile and readiness settings.
    Returns:
        None after readiness or cancellation. Exit 1 on failure or 130 on interruption.
    """
    from inference_gateway.operations.startup import start as launch

    try:
        settings = load_settings(
            args.root,
            target=args.target,
            profile=args.profile,
            non_interactive=args.non_interactive,
            timeout=args.timeout,
        )
        if not settings.non_interactive and not sys.stdin.isatty():
            print(
                "Use --non-interactive when stdin is not a terminal.", file=sys.stderr
            )
            raise SystemExit(2)
        launch(args.root, settings, args.expected_digest)
    except (KeyboardInterrupt, EOFError):
        print("Startup interrupted.", file=sys.stderr)
        raise SystemExit(130) from None
    except (
        ValueError,
        OSError,
        RuntimeError,
        subprocess.SubprocessError,
        yaml.YAMLError,
    ) as exc:
        print(f"Startup failed: {exc}", file=sys.stderr)
        raise SystemExit(1) from None


def smoke(args: argparse.Namespace) -> None:
    """Run the loopback streaming check.

    Args:
        args: Parsed installation root.
    Returns:
        None after a verified response. Failures exit 1 and interruptions exit 130.
    """
    from inference_gateway.operations.smoke import smoke_stream

    try:
        asyncio.run(smoke_stream(args.root))
    except KeyboardInterrupt:
        raise SystemExit(130) from None
    except (ValueError, OSError) as exc:
        print(f"Streaming check failed: {exc}", file=sys.stderr)
        raise SystemExit(1) from None
