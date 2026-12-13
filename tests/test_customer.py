"""Exercise the customer identity boundary against a disposable OIDC provider."""

import asyncio
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch
from urllib.parse import parse_qs, urlsplit

import httpx
from joserfc import jwt
from joserfc.jwk import RSAKey

from inference_gateway.access.credentials import manage
from inference_gateway.access.grants import Account, Key
from inference_gateway.access.invitations import Invitation, invite
from inference_gateway.api.management.app import console
from inference_gateway.identity.provider import Provider


class CustomerTests(unittest.IsolatedAsyncioTestCase):
    """Use real signed ID tokens with a simulated authorization server."""

    async def asyncSetUp(self) -> None:
        """Create isolated host state and an ASGI session.

        Returns:
            None once the disposable console and signing key are available.
        """
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = self.root = Path(tmp.name)
        (root / "ui/dist/assets").mkdir(parents=True)
        self.origin = "https://admin.example"
        self.provider = Provider.model_validate(
            dict(
                origin=self.origin,
                issuer="https://id.example",
                client_id="console",
                client_secret="disposable",
                authorization_endpoint="https://id.example/authorize",
                token_endpoint="https://id.example/token",
                jwks_uri="https://id.example/keys",
                required_acr="high",
                groups={
                    "operators": "platform",
                    "review": "auditor",
                    "support": "access",
                },
            )
        )
        self.app = console(root, 8443, "unused", provider=self.provider)
        self.client = httpx.AsyncClient(
            base_url=self.origin,
            transport=httpx.ASGITransport(app=self.app),
            headers={"origin": self.origin},
        )
        self.addAsyncCleanup(self.client.aclose)
        self.key = RSAKey.generate_key(2048, parameters={"kid": "one"})

    async def sign_in(self, group: str, **overrides: object) -> httpx.Response:
        """Perform the browser redirects with a controlled code exchange.

        Args:
            group: Test group assigned by the identity provider.
            **overrides: Replacement claims for rejection tests.
        Returns:
            Callback response from signature and authorization validation.
        """
        start = await self.client.get("/manage/oidc/login")
        params = parse_qs(urlsplit(start.headers["location"]).query)
        self.assertEqual(params["code_challenge_method"], ["S256"])
        now = int(time.time())
        claims = dict(
            iss=self.provider.issuer,
            aud="console",
            sub="person-1",
            groups=[group],
            acr="high",
            nonce=params["nonce"][0],
            iat=now,
            exp=now + 300,
        )
        claims.update(overrides)
        token = jwt.encode({"alg": "RS256", "kid": "one"}, claims, self.key)
        from authlib.integrations.starlette_client.apps import StarletteOAuth2App

        self.callback = "/manage/oidc/callback?code=example&state=" + params["state"][0]
        with (
            patch.object(
                StarletteOAuth2App,
                "fetch_access_token",
                return_value={"id_token": token, "access_token": "sample"},
            ) as exchange,
            patch.object(
                StarletteOAuth2App,
                "fetch_jwk_set",
                return_value={"keys": [self.key.as_dict(private=False)]},
            ),
        ):
            response = await self.client.get(self.callback)
            self.assertTrue(exchange.await_args.kwargs["code_verifier"])
            return response

    async def test_exchange_and_signing_key_rotation(self) -> None:
        """Exercise actual token and key-set clients with simulated network responses.

        Returns:
            None after the issuer rotates keys and both login exchanges succeed.
        """

        for kid in ("initial", "next"):
            signing_key = RSAKey.generate_key(2048, parameters={"kid": kid})
            start = await self.client.get("/manage/oidc/login")
            params = parse_qs(urlsplit(start.headers["location"]).query)
            now = int(time.time())
            claims = {
                "iss": self.provider.issuer,
                "aud": "console",
                "sub": "operator",
                "acr": "high",
                "nonce": params["nonce"][0],
                "iat": now,
                "exp": now + 300,
                "groups": ["operators"],
            }
            token = jwt.encode({"alg": "RS256", "kid": kid}, claims, signing_key)
            replies = [
                httpx.Response(
                    200,
                    json={
                        "access_token": "sample",
                        "token_type": "Bearer",
                        "id_token": token,
                    },
                ),
                httpx.Response(
                    200, json={"keys": [signing_key.as_dict(private=False)]}
                ),
            ]
            with patch.object(
                httpx.AsyncHTTPTransport, "handle_async_request", side_effect=replies
            ) as transport:
                response = await self.client.get(
                    "/manage/oidc/callback",
                    params={"state": params["state"][0], "code": "test"},
                )
                self.assertEqual(response.status_code, 303)
                self.assertEqual(transport.await_count, 2)
                self.assertEqual(
                    str(transport.await_args_list[0].args[0].url),
                    self.provider.token_endpoint,
                )
                self.assertEqual(
                    str(transport.await_args_list[1].args[0].url),
                    self.provider.jwks_uri,
                )

    async def test_collection_identity(self) -> None:
        """Keep collection on its own host with verified subject and no operator role.

        Returns:
            None after checking the wrong subject, callback and successful claim.
        """
        origin = "https://collect.example"
        with patch.dict(
            os.environ,
            GATEWAY_COLLECTION_ORIGIN=origin,
            GATEWAY_PUBLIC_BASE_URL="https://api.example/v1",
        ):
            app = console(self.root, 8443, "unused", provider=self.provider)
        keys = self.root / ".gateway/keys"
        manage(
            keys,
            "test",
            "create",
            policy=Account(
                account="demo", owner="test", models=["a"], scopes=["models:read"]
            ),
        )
        request = Invitation(
            key=Key(
                account="demo",
                name="first",
                days=1,
                models=["a"],
                scopes=["models:read"],
            ),
            recipient="person-1",
            minutes=15,
            operation="d" * 20,
        )
        result = invite(keys, "admin", request, self.provider.issuer)
        async with httpx.AsyncClient(
            base_url=origin,
            transport=httpx.ASGITransport(app=app),
            headers={"origin": origin},
        ) as client:
            self.assertEqual((await client.get("/manage/inventory")).status_code, 404)
            self.assertEqual((await client.get("/manage/oidc/login")).status_code, 404)
            self.assertEqual(
                (
                    await client.post(
                        "/collect/claim",
                        json={"token": result["token"], "collection": result["id"]},
                    )
                ).status_code,
                404,
            )
            for sub in ("other", "person-1"):
                start = await client.post(
                    "/collect/preview", json={"token": result["token"]}
                )
                params = parse_qs(urlsplit(start.json()["login"]).query)
                self.assertEqual(params["redirect_uri"], [origin + "/collect/callback"])
                now = int(time.time())
                claims = dict(
                    iss=self.provider.issuer,
                    aud="console",
                    sub=sub,
                    acr="high",
                    nonce=params["nonce"][0],
                    iat=now,
                    exp=now + 300,
                )
                token = jwt.encode({"alg": "RS256", "kid": "one"}, claims, self.key)
                from authlib.integrations.starlette_client.apps import (
                    StarletteOAuth2App,
                )

                with (
                    patch.object(
                        StarletteOAuth2App,
                        "fetch_access_token",
                        return_value={"id_token": token, "access_token": "sample"},
                    ),
                    patch.object(
                        StarletteOAuth2App,
                        "fetch_jwk_set",
                        return_value={"keys": [self.key.as_dict(private=False)]},
                    ),
                ):
                    callback = await client.get(
                        "/collect/callback?code=example&state=" + params["state"][0]
                    )
                self.assertEqual(callback.status_code, 303)
                self.assertNotIn("gateway_operator", client.cookies)
                preview = await client.post("/collect/preview", json={})
                self.assertEqual(preview.status_code, 200 if sub == "person-1" else 404)
            self.assertEqual(preview.json()["endpoint"], "https://api.example/v1")
            claim = await client.post(
                "/collect/claim", json={"collection": result["id"]}
            )
            self.assertEqual(claim.status_code, 200)
            self.assertEqual(
                (await client.post("/collect/preview", json={})).status_code, 404
            )

    async def test_roles(self) -> None:
        """Reject auditor writes and segregate audit review from provisioning.

        Returns:
            None after checking role transitions and logout.
        """
        self.assertEqual(
            (await self.client.post("/manage/login", json="unused")).status_code, 403
        )
        self.assertEqual((await self.sign_in("review")).status_code, 303)
        state = (await self.client.get("/manage/inventory")).json()
        self.assertEqual(state["role"], "auditor")
        for path in ("/manage/invite", "/manage/cancel"):
            response = await self.client.post(
                path, json={}, headers={"x-csrf-token": state["csrf"]}
            )
            self.assertEqual(response.status_code, 403)
        self.assertEqual((await self.client.get(self.callback)).status_code, 403)
        headers = {"x-csrf-token": state["csrf"]}
        self.assertEqual(
            (
                await self.client.post("/manage/change", json={}, headers=headers)
            ).status_code,
            403,
        )
        audit = (await self.client.get("/manage/audit")).json()["events"]
        self.assertEqual(audit[0]["actor"], "https://id.example#person-1")
        self.assertEqual(audit[0]["result"], "denied")
        self.assertEqual(
            (
                await self.client.post("/manage/logout", json={}, headers=headers)
            ).status_code,
            204,
        )
        self.assertEqual((await self.client.get("/manage/inventory")).status_code, 401)
        self.assertEqual((await self.sign_in("support")).status_code, 303)
        self.assertEqual((await self.client.get("/manage/audit")).status_code, 403)
        self.assertEqual((await self.sign_in("operators")).status_code, 303)
        self.assertEqual((await self.client.get("/manage/audit")).status_code, 200)

    async def test_approved_deployment(self) -> None:
        """Check the access boundary, confirmation digest and retry behavior.

        Returns:
            None after running a simulated pinned profile launcher exactly once.
        """
        profiles = self.root / "model-profiles/apple"
        profiles.mkdir(parents=True)
        (profiles / "site.yaml").write_text(
            json.dumps(
                {
                    "model": "org/fixture",
                    "revision": "a" * 40,
                    "inputs": "text",
                    "max-model-len": 256,
                }
            )
        )
        with patch.dict(os.environ, GATEWAY_DEPLOY_PROFILES="apple/site"):
            await self.sign_in("support")
            state = (await self.client.get("/manage/inventory")).json()
            url = "/manage/deployments"
            selection = (await self.client.get(url)).json()["profiles"][0]
            job = {
                "name": "apple/site",
                "digest": selection["digest"],
                "operation": "b" * 36,
            }
            self.assertEqual(
                (
                    await self.client.post(
                        url, json=job, headers={"x-csrf-token": state["csrf"]}
                    )
                ).status_code,
                403,
            )
            await self.sign_in("operators")
            state = (await self.client.get("/manage/inventory")).json()
            headers = {"x-csrf-token": state["csrf"]}
            self.assertEqual(
                (
                    await self.client.post(
                        url, json={**job, "digest": "c" * 64}, headers=headers
                    )
                ).status_code,
                400,
            )
            with patch("asyncio.create_subprocess_exec") as spawn:
                spawn.return_value.wait = AsyncMock(return_value=0)
                for _ in range(2):
                    self.assertEqual(
                        (
                            await self.client.post(url, json=job, headers=headers)
                        ).status_code,
                        200,
                    )
                for _ in range(25):
                    response = await self.client.get(url)
                    if response.json()["job"]["state"] == "ready":
                        break
                    await asyncio.sleep(0.01)
                self.assertEqual(response.json()["job"]["state"], "ready")
                spawn.assert_awaited_once()
                self.assertIn(selection["digest"], spawn.await_args.args)

    async def test_provider_outage(self) -> None:
        """Keep local login unavailable on provider failure.

        Returns:
            None after checking the callback and protected resources.
        """
        from authlib.integrations.starlette_client.apps import StarletteOAuth2App

        with patch.object(
            StarletteOAuth2App,
            "authorize_access_token",
            side_effect=httpx.ConnectError("unavailable"),
        ):
            response = await self.client.get("/manage/oidc/callback")
        self.assertEqual(response.status_code, 403)
        self.assertEqual((await self.client.get("/manage/inventory")).status_code, 401)
        self.assertEqual(
            (await self.client.post("/manage/login", json="unused")).status_code, 403
        )

    async def test_rejections(self) -> None:
        """Deny untrusted or ambiguous identities.

        Returns:
            None after verifying that no failed exchange grants access.
        """
        for changes in (
            {"groups": []},
            {"groups": ["review", "operators"]},
            {"acr": "low"},
            {"iss": "https://other.example"},
            {"aud": "other"},
            {"nonce": "bad"},
            {"exp": 1},
        ):
            with self.subTest(changes=changes):
                self.assertEqual(
                    (await self.sign_in("review", **changes)).status_code, 403
                )
                self.assertEqual(
                    (await self.client.get("/manage/inventory")).status_code, 401
                )


class RecoveryTests(unittest.TestCase):
    """Check cold restoration without touching any installed credentials."""

    def test_backup(self) -> None:
        """Verify backup, use of a secret file, revocation on restore and tamper rejection.

        Returns:
            None after confirming only the source credential remains usable.
        """
        from inference_gateway.access.credentials import manage
        from inference_gateway.access.grants import SCOPES, Account
        from inference_gateway.access.store import audit_events
        from inference_gateway.access.usage import ledger
        from inference_gateway.api.inference.auth import authenticate
        from inference_gateway.cli.main import main
        from inference_gateway.operations.recovery import snapshot_state

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            state = root / ".gateway"
            keys = state / "keys"
            manage(
                keys,
                "admin",
                "create",
                policy=Account(
                    account="app", owner="test", scopes=SCOPES, models=["local"]
                ),
            )
            ledger(state / "usage").close()
            secret = root / "secret"
            with patch(
                "sys.argv",
                [
                    "gateway",
                    "keys",
                    "issue",
                    "--name",
                    "staging",
                    "--days",
                    "1",
                    "--scope",
                    "models:read",
                    "--account",
                    "app",
                    "--model",
                    "local",
                    "--secret-file",
                    str(secret),
                ],
            ):
                main(root)
            self.assertEqual(secret.stat().st_mode & 0o777, 0o600)
            header = "Bearer " + secret.read_text()
            backup = root / "backup"
            restored = root / "restore"
            snapshot_state(state, backup, restore=False)
            snapshot_state(backup, restored, restore=True)
            self.assertIsNone(authenticate(restored / "keys", header))
            self.assertIsNotNone(authenticate(keys, header))
            self.assertNotIn(secret.read_text(), json.dumps(audit_events(keys)))
            with self.assertRaises(ValueError):
                snapshot_state(backup, state, restore=True)
            (backup / "usage/usage.sqlite3").write_bytes(b"corrupt")
            with self.assertRaises(ValueError):
                snapshot_state(backup, root / "bad", restore=True)


class ReleaseTests(unittest.TestCase):
    """Check that the offline distribution can locate its staged model."""

    def test_local_snapshot(self) -> None:
        """Exercise snapshot selection and offline discovery without a network.

        Returns:
            None after checking the synthetic checkpoint, filters and Compose override.
        """
        import yaml
        from huggingface_hub import constants

        from inference_gateway.profiles.models import parse_profile
        from inference_gateway.runtime.checkpoints import snapshot
        from scripts.release import manifest, offline

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rev = "f" * 40
            cache = root / "cache"
            source = cache / "models--org--test" / "snapshots" / rev
            source.mkdir(parents=True)
            (source / "config.json").write_text("{}")
            (source / "model.safetensors").write_bytes(b"fixture")
            (source / "ignored.py").write_text("private")
            settings = {
                "model": "org/test",
                "revision": rev,
                "inputs": "text",
                "gpu-memory-utilization": 0.8,
                "max-model-len": 256,
            }
            profile = root / "approved.yaml"
            profile.write_text(json.dumps(settings))
            dest = root / "release"
            (dest / "model-profiles/nvidia").mkdir(parents=True)
            with (
                patch.object(constants, "HF_HUB_CACHE", str(cache)),
                patch("subprocess.run") as commands,
            ):
                offline(dest, "test", profile)
                self.assertEqual(commands.call_count, 6)
            model = parse_profile(settings, "nvidia")
            new = Path(snapshot(model, dest / "hub", local_files_only=True))
            self.assertTrue((new / "model.safetensors").is_file())
            self.assertFalse((new / "ignored.py").exists())
            override = yaml.safe_load((dest / "compose.override.yaml").read_text())
            self.assertTrue(
                all(
                    service["pull_policy"] == "never"
                    for service in override["services"].values()
                )
            )
            hashes = manifest(dest)
            (new / "config.json").write_text("changed")
            self.assertNotEqual(manifest(dest), hashes)
