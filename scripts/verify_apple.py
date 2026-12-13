"""Rehearse gateway recovery against the running Mac engine with disposable stores."""

import asyncio
import json
import os
import subprocess
import tempfile
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import yaml

from inference_gateway.access.credentials import manage
from inference_gateway.access.grants import SCOPES, Account, Key
from inference_gateway.access.invitations import Invitation, collect, digest, invite
from inference_gateway.access.store import audit_events, check_store
from inference_gateway.access.usage import report
from inference_gateway.api.inference.app import create_app
from inference_gateway.config.loader import load_connection, load_settings
from inference_gateway.operations.recovery import snapshot_state
from inference_gateway.profiles.models import ModelServingProfile, parse_profile

ROOT = Path(__file__).resolve().parents[1]
MODELS = "/v1/models"


def check_listeners(port: int) -> None:
    """Require only IPv4 loopback bindings on a local service port.

    Args:
        port: TCP port expected to be listening on this Mac.
    Returns:
        None after checking every listener visible to lsof.
    """
    result = subprocess.run(
        ["/usr/sbin/lsof", "-nP", "-a", f"-iTCP:{port}", "-sTCP:LISTEN", "-Fn"],
        capture_output=True,
        text=True,
        timeout=5,
    )
    names = {line[1:] for line in result.stdout.splitlines() if line.startswith("n")}
    if result.returncode or not names:
        raise RuntimeError(
            f"No verified listener on {port}. Run make console-local and make start TARGET=apple first."
        )
    if names != {f"127.0.0.1:{port}"}:
        raise RuntimeError(
            f"Expected only 127.0.0.1 on port {port}. Check listener bindings."
        )


@asynccontextmanager
async def gateway(
    state: Path, profile: ModelServingProfile
) -> AsyncIterator[httpx.AsyncClient]:
    """Run a separate gateway in memory with the real local Metal upstream.

    Args:
        state: Disposable state directory containing initialized grants.
        profile: Last successful Apple profile.
    Yields:
        HTTP client bound to this gateway until its shutdown.
    """
    policy = load_settings(ROOT).policy
    secret = (ROOT / ".gateway/upstream.key").read_text().strip()
    if not secret:
        raise RuntimeError("Missing Apple upstream credential.")
    upstream = httpx.AsyncClient(
        base_url="http://127.0.0.1:8001",
        trust_env=False,
        headers={"Authorization": f"Bearer {secret}"},
        timeout=policy.timeouts.upstream_timeout(),
    )
    app = create_app(
        profile,
        state / "keys",
        upstream,
        limits=policy.admission,
        timeouts=policy.timeouts,
    )
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
            trust_env=False,
        ) as client,
    ):
        for _ in range(60):
            if (await client.get("/readyz")).status_code == 200:
                break
            await asyncio.sleep(0.25)
        else:
            raise RuntimeError("Temporary gateway could not reach the saved model.")
        yield client


def auth(key: dict[str, object]) -> dict[str, str]:
    """Prepare a disposable bearer header.

    Args:
        key: Issuance result containing a one-time secret.
    Returns:
        Request headers for the isolated gateway.
    """
    return {"Authorization": f"Bearer {key['secret']}"}


async def stream(
    client: httpx.AsyncClient, key: dict[str, object], payload: dict[str, object]
) -> None:
    """Require generated text and a complete server-sent event stream.

    Args:
        client: Isolated gateway client.
        key: Disposable credential.
        payload: Chat request for the active model.
    Returns:
        None after a completed generation with nonempty text.
    """
    response = await client.post(
        "/v1/chat/completions",
        headers=auth(key),
        json={
            **payload,
            "max_tokens": 16,
            "stream": True,
            "stream_options": {"include_usage": True},
        },
    )
    response.raise_for_status()
    events = [
        line[5:].strip()
        for line in response.text.splitlines()
        if line.startswith("data:")
    ]
    if (
        not events
        or events.pop() != "[DONE]"
        or not any(
            choice["delta"].get("content") or choice["delta"].get("reasoning")
            for event in events
            for choice in json.loads(event)["choices"]
        )
    ):
        raise RuntimeError("Missing generated text or final stream marker.")


async def rehearse(path: Path, profile: ModelServingProfile) -> None:
    """Exercise authorization, rotation and cold recovery without modifying live grants.

    Args:
        path: Empty temporary directory for the drill.
        profile: Active model configuration.
    Returns:
        None after successful inference with a newly issued post-restore key.
    """
    state, backup, restored = path / "source", path / "backup", path / "restored"
    keys = state / "keys"
    check_store(keys, initialize=True)
    model = profile.served_model_name
    other = "unserved" if model != "unserved" else "other"
    grant = Key(account="docs", name="demo", days=1, scopes=SCOPES, models=[model])
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": "Reply with the single word OK."}],
        "chat_template_kwargs": {"enable_thinking": False},
    }
    async with gateway(state, profile) as client:
        if (await client.get(MODELS)).status_code != 401:
            raise RuntimeError("Expected 401 without a key.")
        manage(
            keys,
            "test",
            "create",
            policy=Account(
                account="docs",
                owner="test",
                models=[model, other],
                scopes=SCOPES,
                daily=500,
            ),
        )
        wrong = manage(
            keys,
            "test",
            "issue",
            key=grant.model_copy(update={"models": frozenset([other])}),
        )
        count = "/gateway/v1/token-count"
        if (await client.get(MODELS, headers=auth(wrong))).json()["data"] or (
            await client.post(count, headers=auth(wrong), json=payload)
        ).status_code != 403:
            raise RuntimeError(
                "Expected empty discovery and 403 for a different model."
            )
        request = Invitation(key=grant, minutes=15, operation="apple-drill-claim")
        link = invite(keys, "test", request, None)
        key = collect(keys, digest(str(link["token"])), None, str(link["id"]))
        if (await client.get(MODELS, headers=auth(key))).json()["data"][0][
            "id"
        ] != model:
            raise RuntimeError("Unexpected public model.")
        (await client.post(count, headers=auth(key), json=payload)).raise_for_status()
        await stream(client, key, payload)
        replacement = manage(keys, "test", "rotate", str(key["id"]))
        await stream(client, replacement, payload)
        manage(keys, "test", "revoke", str(key["id"]))
        if (await client.get(MODELS, headers=auth(key))).status_code != 401:
            raise RuntimeError("Expected 401 after revocation.")
    print(
        "Passed model restrictions, one-time key collection, token counting, generation, rotation and revocation."
    )
    outstanding = invite(
        keys,
        "test",
        request.model_copy(update={"operation": "apple-drill-pending"}),
        None,
    )
    usage = report(state / "usage")
    history = audit_events(keys)
    if (
        not history
        or not usage
        or any(not row["charged"] or row["provisional"] for row in usage)
    ):
        raise RuntimeError("Expected audit history and settled token charges.")
    snapshot_state(state, backup, restore=False)
    snapshot_state(backup, restored, restore=True)
    keys = restored / "keys"
    try:
        collect(keys, digest(str(outstanding["token"])), None)
    except ValueError:
        pass
    else:
        raise RuntimeError("Pre-restore collection link is still active.")
    if report(restored / "usage") != usage or not all(
        event in audit_events(keys) for event in history
    ):
        raise RuntimeError("Restored ledger or audit history differs.")
    async with gateway(restored, profile) as client:
        for old in (wrong, key, replacement):
            if (await client.get(MODELS, headers=auth(old))).status_code != 401:
                raise RuntimeError("Expected 401 for every pre-restore key.")
        await stream(client, manage(keys, "test", "issue", key=grant), payload)
    print(
        "Passed cold restore, audit and usage checks, old-key and link rejection and fresh inference."
    )


async def main() -> None:
    """Check active local bindings before starting the disposable recovery drill.

    Returns:
        None after all checks pass and temporary files are removed.
    """
    port = load_connection(ROOT).gateway_port
    for listener in (port, 8001, int(os.environ.get("CONSOLE_PORT", "8443"))):
        check_listeners(listener)
    profile = parse_profile(
        yaml.safe_load((ROOT / ".gateway/apple/last-good.yaml").read_text()), "apple"
    )
    async with httpx.AsyncClient(
        base_url=f"http://127.0.0.1:{port}", trust_env=False
    ) as client:
        ready = await client.get("/readyz")
        if (
            ready.status_code != 200
            or ready.json()["model"] != profile.served_model_name
        ):
            raise RuntimeError(
                "Start the saved Apple deployment and wait for readiness."
            )
        if (await client.get(MODELS)).status_code != 401:
            raise RuntimeError("Expected live gateway to deny anonymous discovery.")
    print("Passed loopback bindings, readiness and anonymous access checks.")
    with tempfile.TemporaryDirectory() as directory:
        await rehearse(Path(directory), profile)


if __name__ == "__main__":
    asyncio.run(main())
