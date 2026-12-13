"""Stage or verify a fresh customer release without packaging live host state."""

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def checksum(path: Path) -> str:
    """Hash a staged artifact in bounded memory.

    Args:
        path: Regular artifact file.
    Returns:
        Hexadecimal digest for comparison with the signed release manifest.
    """
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def manifest(root: Path) -> dict[str, str]:
    """Inventory a clean distribution before installation.

    Args:
        root: Dedicated release staging directory.
    Returns:
        Relative file paths and digests, excluding only the manifest itself.
    """
    result = {}
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise ValueError("Links are not accepted in the release tree.")
        if path.is_file() and path != root / "release.json":
            result[str(path.relative_to(root))] = checksum(path)
    return result


def stage(root: Path, version: str) -> None:
    """Copy the explicit application distribution into an empty location.

    Args:
        root: Fresh directory outside the checkout.
        version: Approved site release identifier.
    Returns:
        None after copying runtime code, compiled UI, guides and service templates.
    """
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,62}", version) or ROOT in root.parents:
        raise ValueError(
            "Use a short lowercase version and a new location outside the checkout."
        )
    root.mkdir(mode=0o700)
    for name in (
        "pyproject.toml",
        "uv.lock",
        "compose.yaml",
        "Dockerfile.gateway",
        ".dockerignore",
        "Makefile",
        "make/README.md",
        "config/gateway.yaml",
        "deploy/console.service",
        "deploy/inference.service",
        "deploy/ingress.conf",
        "model-profiles/nvidia/default.yaml",
        "model-profiles/apple/default.yaml",
    ):
        (root / name).parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(ROOT / name, root / name)
    for tree, pattern in (
        ("make", "*.mk"),
        ("src", "*.py"),
        ("scripts", "*.py"),
        ("ui/dist", "*"),
        ("docs/how-to", "*.md"),
        ("docs/handbook/operations", "*.md"),
    ):
        for item in (ROOT / tree).rglob(pattern):
            if item.is_file() and not item.is_symlink():
                dest = root / item.relative_to(ROOT)
                dest.parent.mkdir(exist_ok=True, parents=True)
                shutil.copyfile(item, dest)
    if not (root / "ui/dist/index.html").is_file():
        raise ValueError("Build the operator UI before staging.")


def offline(root: Path, version: str, profile: Path) -> None:
    """Collect locked wheels, local images and one approved checkpoint on a matching builder.

    Args:
        root: Newly staged release tree.
        version: Unique image tag for the site release.
        profile: Pinned NVIDIA profile supplied by the release engineer.
    Returns:
        None after preparing a self-contained offline installation for this platform.
    """
    import yaml
    from huggingface_hub import constants

    from inference_gateway.runtime.checkpoints import snapshot
    from inference_gateway.config.yaml_loader import read_mapping
    from inference_gateway.profiles.models import parse_profile

    model = parse_profile(read_mapping(profile), "nvidia")
    source = Path(snapshot(model, Path(constants.HF_HUB_CACHE), local_files_only=True))
    destination = (
        root / "hub" / source.parent.parent.name / "snapshots" / model.revision
    )
    destination.mkdir(parents=True)
    from inference_gateway.runtime.checkpoints import EXCLUDE, PATTERNS

    for item in source.iterdir():
        if (
            item.is_file()
            and any(item.match(p) for p in PATTERNS)
            and not any(item.match(p) for p in EXCLUDE if "/" not in p)
        ):
            shutil.copyfile(item, destination / item.name)
    if not (destination / "config.json").exists() or not list(
        destination.glob("*.safetensors")
    ):
        raise ValueError("Stage the complete approved snapshot on the builder.")
    for index in destination.glob("*.safetensors.index.json"):
        shards = set(json.loads(index.read_text())["weight_map"].values())
        if not shards or not shards.issubset(
            {p.name for p in destination.glob("*.safetensors")}
        ):
            raise ValueError("Incomplete checkpoint shard set.")
    (root / "model-profiles/nvidia/site.yaml").write_text(
        yaml.safe_dump(model.yaml_settings())
    )
    wheels = root / "wheels"
    wheels.mkdir()
    subprocess.run(
        [
            "uv",
            "export",
            "--locked",
            "--no-dev",
            "--no-emit-project",
            "-o",
            str(root / "requirements.txt"),
        ],
        cwd=ROOT,
        check=True,
        stdout=subprocess.DEVNULL,
    )
    subprocess.run(
        [
            "uvx",
            "--python",
            sys.executable,
            "pip@25.3",
            "download",
            "--only-binary=:all:",
            "--require-hashes",
            "-r",
            str(root / "requirements.txt"),
            "-d",
            str(wheels),
        ],
        check=True,
    )
    subprocess.run(
        ["uv", "build", "--wheel", "--out-dir", str(wheels)], check=True, cwd=ROOT
    )
    images = {
        "inference": "local/inference-engine:" + version,
        "gateway": "local/inference-gateway:" + version,
    }
    engine = yaml.safe_load((ROOT / "compose.yaml").read_text())["services"][
        "inference"
    ]["image"]
    subprocess.run(["docker", "image", "tag", engine, images["inference"]], check=True)
    subprocess.run(
        ["docker", "build", "-f", "Dockerfile.gateway", "-t", images["gateway"], "."],
        check=True,
        cwd=ROOT,
    )
    subprocess.run(
        ["docker", "save", "-o", str(root / "images.tar"), *images.values()], check=True
    )
    (root / "compose.override.yaml").write_text(
        yaml.safe_dump(
            {
                "services": {
                    name: {"image": tag, "pull_policy": "never"}
                    for name, tag in images.items()
                }
            }
        )
    )


def main() -> None:
    """Stage a bundle or verify it against an independently authenticated manifest.

    Returns:
        None after a successful operation. Any digest mismatch stops verification.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["stage", "verify"])
    parser.add_argument("directory", type=Path)
    parser.add_argument("--version")
    parser.add_argument("--offline-profile", type=Path)
    args = parser.parse_args()
    root = args.directory.resolve()
    target = root / "release.json"
    if args.action == "stage":
        if not args.version:
            parser.error("--version is required")
        stage(root, args.version)
        if args.offline_profile:
            offline(root, args.version, args.offline_profile)
        target.write_text(
            json.dumps(
                {
                    "version": args.version,
                    "offline": bool(args.offline_profile),
                    "files": manifest(root),
                },
                indent=2,
            )
        )
    else:
        expected = json.loads(target.read_text())
        if expected["files"] != manifest(root):
            sys.exit("Release inventory or checksum mismatch.")
    print("Release manifest SHA-256", checksum(target))


if __name__ == "__main__":
    main()
