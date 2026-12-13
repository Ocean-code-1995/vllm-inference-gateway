"""Start the selected local inference runtime."""

import fcntl
import hashlib
import json
import os
from contextlib import ExitStack
from pathlib import Path

import yaml
from huggingface_hub import constants

from inference_gateway.access.policy import has_access
from inference_gateway.access.store import check_store
from inference_gateway.access.usage import ledger
from inference_gateway.config.launcher import LauncherSettings
from inference_gateway.persistence import save_yaml, write_atomic
from inference_gateway.profiles.editor import choose
from inference_gateway.profiles.loader import read_profile
from inference_gateway.profiles.models import ModelServingProfile, parse_profile
from inference_gateway.runtime import select_runtime
from inference_gateway.runtime.checkpoints import (
    cached_files,
    check_vision,
    preview,
    snapshot,
)

from .serving import deploy


def start(
    root: Path, args: LauncherSettings, expected_digest: str | None = None
) -> None:
    """Coordinate profile selection, model retrieval and service readiness.

    Args:
        root: Resolved installation directory.
        args: Validated host configuration and gateway policy.
        expected_digest: Optional approved profile hash from the operator console.

    Returns:
        None on a successful launch or interactive cancellation.
    """
    state = root / ".gateway"
    offline = os.environ.get("GATEWAY_OFFLINE") == "1"
    if offline and (
        os.environ.get("HF_HUB_OFFLINE") != "1" or not args.non_interactive
    ):
        raise ValueError(
            "Offline installations require HF_HUB_OFFLINE=1 and non-interactive startup."
        )
    runtime = select_runtime(args, root)
    target = runtime.name
    directory = root / "model-profiles" / target
    profile: ModelServingProfile | None = None
    path, settings = read_profile(directory, args.profile)
    if (
        expected_digest
        and hashlib.sha256(json.dumps(settings, sort_keys=True).encode()).hexdigest()
        != expected_digest
    ):
        raise ValueError("Profile changed since approval.")
    edited = False
    if settings.get("model") is None:
        message = f"No model is configured for this target yet. Configure with gateway start --target {target} (make start TARGET={target})."
        if args.non_interactive:
            raise ValueError(f"{path}: {message} Or pass --profile NAME.")
        print(message)
        if input("Configure a model? [y/N] ").strip().lower() != "y":
            return
        profile = choose(settings, target)
        if profile is None:
            return
        edited = True
    cache = (args.hf_hub_cache or Path(constants.HF_HUB_CACHE)).expanduser().resolve()
    while True:
        try:
            if profile is None:
                profile = parse_profile(settings, target)
            settings = profile.yaml_settings()
            check_vision(profile, cache, target)
            manifest = (
                state / "snapshots" / profile.model / (profile.revision + ".json")
            )
            if offline:
                status, files = "Offline snapshot required", None
            else:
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
    state.mkdir(exist_ok=True)
    with ExitStack() as session:
        with (state / "start.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise RuntimeError("Another gateway startup is in progress.") from exc
            check_store(state / "keys", initialize=True)
            ledger(state / "usage").close()
            runtime.preflight(cache, args.timeout)
            if edited:
                save_yaml(directory / "local.yaml", settings)
            try:
                model_dir = cached_files(profile, cache, manifest)
            except (OSError, ValueError):
                model_dir = None
            if model_dir is None:
                model_dir = Path(
                    snapshot(profile, cache, local_files_only=True)
                    if offline
                    else snapshot(profile, cache)
                )
                if not (model_dir / "config.json").is_file() or not any(
                    model_dir.glob("*.safetensors")
                ):
                    raise ValueError(
                        "Snapshot requires config.json and safetensors weights."
                    )
                if files:
                    write_atomic(manifest, json.dumps(files).encode())
            follower = deploy(
                runtime,
                profile,
                cache,
                model_dir,
                args.timeout,
                state,
                log_session=None if args.non_interactive else session,
            )
        if not has_access(state / "keys", profile.served_model_name):
            print(
                f"Model ready. No generation key grants {profile.served_model_name}. "
                "Open API Keys to provision access. No restart needed.",
                flush=True,
            )
        if follower is not None and not args.non_interactive:
            print(
                "Following live logs. Press Ctrl-C to leave the logs and keep the model running.",
                flush=True,
            )
            try:
                if follower.wait():
                    raise RuntimeError("The live log viewer exited with an error.")
            except KeyboardInterrupt:
                print("\nDetached from logs. The gateway is still running.")
