"""Start the selected local inference runtime."""

from contextlib import ExitStack
import argparse
import fcntl
import json
import os
import subprocess
import sys
from pathlib import Path

import yaml
from huggingface_hub import constants
from profile_editor import choose
from serving import deploy

from inference_gateway.api.auth import require_keys
from inference_gateway.checkpoints import cached_files, check_vision, preview, snapshot
from inference_gateway.persistence import save_yaml, write_atomic
from inference_gateway.profiles.loader import read_profile
from inference_gateway.profiles.models import ModelServingProfile, parse_profile
from inference_gateway.runtime import select_runtime

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / ".gateway"


def start(args: argparse.Namespace) -> None:
    """Coordinate profile selection, model retrieval and service readiness.

    Args:
        args: Parsed target, profile name, non-interactive flag and timeout in seconds.

    Returns:
        None on a successful launch or interactive cancellation.
    """
    runtime = select_runtime(args.target, ROOT)
    target = runtime.name
    directory = ROOT / "profiles" / target
    profile: ModelServingProfile | None = None
    path, settings = read_profile(directory, args.profile)
    edited = False
    if settings.get("model") is None:
        message = f"No model is configured for this target yet. Configure with make start TARGET={target}."
        if args.non_interactive:
            raise ValueError(f"{path}: {message} Or pass --profile NAME.")
        print(message)
        if input("Configure a model? [y/N] ").strip().lower() != "y":
            return
        profile = choose(settings, target)
        if profile is None:
            return
        edited = True
    cache = Path(constants.HF_HUB_CACHE).expanduser().resolve()
    while True:
        try:
            if profile is None:
                profile = parse_profile(settings, target)
            settings = profile.yaml_settings()
            check_vision(profile, cache, target)
            manifest = (
                STATE / "snapshots" / profile.model / (profile.revision + ".json")
            )
            status, files = preview(profile, cache, manifest)
        except (ValueError, OSError) as exc:
            if args.non_interactive:
                raise ValueError(f"{path}: {exc}") from exc
            print(f"{path}: {exc}")
            if input("Edit profile? [y/N] ").strip().lower() != "y":
                return
            profile = choose(settings, target)
            if profile is None:
                return
            edited = True
            continue
        print(
            f"Target: {target}\nProfile: {directory / 'local.yaml' if edited else path}"
        )
        print(yaml.safe_dump(settings, sort_keys=False).strip())
        print(
            f"Inputs: {'Text and images' if profile.inputs == 'text-image' else 'Text only'}\nWeights: {status}"
        )
        if args.non_interactive:
            break
        label = (
            "Save and start"
            if edited
            else (
                "Start with defaults"
                if path.stem == "default"
                else "Start with saved settings"
            )
        )
        action = input(f"[Enter] {label}   [e] Edit   [q] Cancel: ").strip().lower()
        if not action:
            break
        if action == "q":
            return
        if action == "e":
            profile = choose(settings, target)
            if profile is None:
                return
            edited = True

    # Serialize confirmation-to-readiness changes across interactive and CI invocations.
    STATE.mkdir(exist_ok=True)
    with ExitStack() as session:
        with (STATE / "start.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise RuntimeError("Another gateway startup is in progress.") from exc
            require_keys(STATE / "keys")
            runtime.preflight(cache, args.timeout)
            if edited:
                save_yaml(directory / "local.yaml", settings)
            try:
                model_dir = cached_files(profile, cache, manifest)
            except (OSError, ValueError):
                model_dir = None
            if model_dir is None:
                model_dir = Path(snapshot(profile, cache))
                if not (model_dir / "config.json").is_file() or not any(
                    model_dir.glob("*.safetensors")
                ):
                    raise ValueError(
                        "Snapshot requires config.json and safetensors weights."
                    )
                if files:
                    write_atomic(manifest, json.dumps(files).encode())
            follower = deploy(
                runtime, profile, cache, model_dir, args.timeout, STATE,
                log_session=None if args.non_interactive else session,
            )
        if follower is not None and not args.non_interactive:
            print("Following live logs. Press Ctrl-C to leave the logs and keep the model running.", flush=True)
            try:
                if follower.wait():
                    raise RuntimeError("The live log viewer exited with an error.")
            except KeyboardInterrupt:
                print("\nDetached from logs. The gateway is still running.")


def main() -> int:
    """Parse launcher arguments and translate startup outcomes to exit codes.

    Returns:
        Zero on success, one on startup failure, or 130 on interruption.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--target", choices=["apple", "nvidia"], default=os.getenv("TARGET") or None
    )
    parser.add_argument("--profile", default=os.getenv("PROFILE") or None)
    parser.add_argument(
        "--non-interactive",
        action="store_true",
        default=os.getenv("NON_INTERACTIVE") == "1",
    )
    parser.add_argument(
        "--timeout", type=int, default=600, help="Serving readiness deadline in seconds"
    )
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    if not args.non_interactive and not sys.stdin.isatty():
        parser.error("Use --non-interactive when stdin is not a terminal.")
    try:
        start(args)
    except (KeyboardInterrupt, EOFError):
        print("Startup interrupted.", file=sys.stderr)
        return 130
    except (
        ValueError,
        OSError,
        RuntimeError,
        subprocess.SubprocessError,
        yaml.YAMLError,
    ) as exc:
        print(f"Startup failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
