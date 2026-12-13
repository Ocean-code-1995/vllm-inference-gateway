"""Restrict optional host deployment controls to preapproved local profiles."""

import asyncio
import hashlib
import json
import os
import sys
import time
from pathlib import Path

from anyio import to_thread

from inference_gateway.access.store import record_event
from inference_gateway.persistence import write_atomic
from inference_gateway.profiles.loader import read_profile
from inference_gateway.profiles.models import parse_profile


def approved(root: Path) -> list[dict[str, str]]:
    """Resolve the administrator's explicit target/profile allowlist.

    Args:
        root: Trusted installation with site-controlled profiles.
    Returns:
        Public display fields and digest of each pinned selection.
    """
    profiles = []
    for option in os.environ.get("GATEWAY_DEPLOY_PROFILES", "").split():
        target, name = option.split("/")
        if target not in ("apple", "nvidia") or not name:
            raise ValueError("Invalid deployment target.")
        _, raw = read_profile(root / "model-profiles" / target, name)
        model = parse_profile(raw, target)
        profiles.append(
            dict(
                name=option,
                model=model.served_model_name,
                revision=model.revision,
                checkpoint=model.model,
                digest=hashlib.sha256(
                    json.dumps(raw, sort_keys=True).encode()
                ).hexdigest(),
            )
        )
    return profiles


class Deployments:
    """Track one operator job and keep the last outcome across console restarts."""

    def __init__(self, root: Path) -> None:
        """Attach to the installation's deployment journal.

        Args:
            root: Trusted installation directory.
        Returns:
            None after selecting the journal path.
        """
        self.root = root
        self.journal = root / ".gateway" / "operator-job.json"
        self.task: asyncio.Task[None] | None = None

    def snapshot(self) -> dict[str, object]:
        """Read the latest safe deployment outcome.

        Returns:
            Approved choices and the last known job, with stale jobs marked unknown.
        """
        job = json.loads(self.journal.read_text()) if self.journal.exists() else None
        if job and job["state"] == "running" and (not self.task or self.task.done()):
            job["state"] = "interrupted"
        previous = self.journal.with_name("last-deployment.json")
        return {
            "profiles": approved(self.root),
            "job": job,
            "last": json.loads(previous.read_text()) if previous.is_file() else None,
        }

    def start(self, name: str, digest: str, actor: str, operation: str) -> None:
        """Authorize a pinned host profile and schedule its launcher.

        Args:
            name: Exact allowlisted target/profile identifier.
            digest: Profile digest confirmed in the browser.
            actor: Authenticated platform operator.
            operation: Browser-generated retry identifier.
        Returns:
            None on scheduling or replay of the most recent request.
        """
        if (
            self.journal.exists()
            and json.loads(self.journal.read_text())["id"] == operation
        ):
            return
        if self.task and not self.task.done():
            raise ValueError("Deployment in progress.")
        profile = next(
            (
                p
                for p in approved(self.root)
                if p["name"] == name and p["digest"] == digest
            ),
            None,
        )
        if profile is None:
            raise ValueError("Unknown or changed profile.")
        job = {
            "id": operation,
            "profile": name,
            "state": "running",
            "revision": profile["revision"],
            "started": str(int(time.time())),
        }
        record_event(self.root / ".gateway/keys", actor, "deploy", name, "started")
        write_atomic(self.journal, json.dumps(job).encode())
        self.task = asyncio.create_task(self.run(job, actor, digest))

    async def run(self, job: dict[str, str], actor: str, digest: str) -> None:
        """Launch with the existing startup lock and a bounded runtime.

        Args:
            job: Current public job record.
            actor: Verified operator identity.
            digest: Required profile version.
        Returns:
            None when the launcher finishes and the outcome is recorded.
        """
        target, profile = job["profile"].split("/")
        job["state"] = "failed"
        try:
            process = await asyncio.create_subprocess_exec(
                sys.executable,
                "-m",
                "inference_gateway.cli.main",
                "start",
                "--target",
                target,
                "--profile",
                profile,
                "--non-interactive",
                "--expected-digest",
                digest,
                cwd=self.root,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            try:
                code = await asyncio.wait_for(process.wait(), 3600)
                job["state"] = "ready" if code == 0 else "failed"
            except (asyncio.TimeoutError, asyncio.CancelledError):
                if process.returncode is None:
                    process.kill()
                    await process.wait()
                job["state"] = "interrupted"
        except OSError:
            job["state"] = "failed"
        finally:
            write_atomic(self.journal, json.dumps(job).encode())
            await to_thread.run_sync(
                record_event,
                self.root / ".gateway/keys",
                actor,
                "deploy",
                job["profile"],
                job["state"],
            )
