"""Exercise operator-only mutations, migration and durable usage."""

import asyncio
import errno
import hashlib
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import httpx

from inference_gateway.api.auth import authenticate, has_access
from inference_gateway.api.request_diagnostics import RequestDiagnostics
from inference_gateway.api.usage import report, reserve, settle
from inference_gateway.collections import (
    Invitation,
    cancel_invitation,
    collect,
    digest,
    history,
    invite,
)
from inference_gateway.credentials import manage
from inference_gateway.grants import SCOPES, Account, Key
from inference_gateway.management import console, serve
from inference_gateway.recovery import snapshot_state


class AccessTests(unittest.IsolatedAsyncioTestCase):
    """Use disposable access and usage databases."""

    def setUp(self) -> None:
        """Provision a test account.

        Returns:
            None after creating the temporary directory and account.
        """
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.keys = self.root / ".gateway/keys"
        self.policy = Account(
            account="docs", owner="test", scopes=SCOPES, models=["local"], daily=10
        )
        self.key = Key(
            account="docs",
            name="first",
            days=1,
            models=["local"],
            scopes=["models:read"],
        )
        manage(self.keys, "test", "create", policy=self.policy)

    def test_import(self) -> None:
        """Verify dry-run, explicit migration and revocation without fallback.

        Returns:
            None after checking the legacy file cannot authorize independently.
        """
        identifier = "b" * 24
        token = "gw_" + identifier + "." + "A" * 43
        (self.keys / identifier).write_text(hashlib.sha256(token.encode()).hexdigest())
        manage(
            self.keys,
            "test",
            "issue",
            identifier,
            legacy=True,
            dry_run=True,
            key=self.key,
        )
        self.assertFalse(has_access(self.keys, "local", "models:read"))
        manage(self.keys, "test", "issue", identifier, legacy=True, key=self.key)
        self.assertTrue(has_access(self.keys, "local", "models:read"))
        self.assertFalse(has_access(self.keys, "local"))
        self.assertFalse(has_access(self.keys, "other", "models:read"))
        self.assertIsNotNone(authenticate(self.keys, "Bearer " + token))
        manage(self.keys, "test", "revoke", identifier)
        self.assertIsNone(authenticate(self.keys, "Bearer " + token))
        with self.assertRaises(sqlite3.IntegrityError):
            manage(self.keys, "test", "issue", identifier, legacy=True, key=self.key)

    def test_shared_daily_limit(self) -> None:
        """Serialize sibling reservations and settle exactly once.

        Returns:
            None after reserve, restart, duplicate settlement and UTC rollover.
        """
        usage = self.keys.parent / "usage"
        identities = []
        for _ in range(2):
            token = str(manage(self.keys, "test", "issue", key=self.key)["secret"])
            identities.append(authenticate(self.keys, "Bearer " + token))
        with ThreadPoolExecutor(2) as pool:
            outcomes = list(
                pool.map(reserve, [usage] * 2, identities, ["a", "b"], [2, 2], [5, 5])
            )
        self.assertEqual(sum(outcomes), 1)
        details = RequestDiagnostics(
            ["a", "b"][outcomes.index(True)], "apple", "local", output_tokens=1
        )
        settle(usage, details)
        details.output_tokens = 0
        settle(usage, details)
        self.assertEqual(report(usage)[0]["charged"], 3)
        self.assertTrue(reserve(usage, identities[0], "c", 2, 5))
        self.assertFalse(reserve(usage, identities[1], "d", 1, 1))
        with patch("inference_gateway.api.usage.time.time", return_value=4102444800):
            self.assertTrue(reserve(usage, identities[1], "e", 1, 9))

    def test_console_port_in_use(self) -> None:
        """Avoid announcing credentials for a process that cannot bind its port.

        Returns:
            None after verifying the diagnostic and absence of terminal output.
        """
        (self.root / "ui/dist/assets").mkdir(parents=True)
        (self.root / "ui/dist/index.html").touch()
        with (
            patch("inference_gateway.management.socket.socket") as socket_factory,
            patch("inference_gateway.management.open") as terminal,
            patch("inference_gateway.management.uvicorn.Server") as server,
        ):
            listener = socket_factory.return_value.__enter__.return_value
            listener.bind.side_effect = OSError(errno.EADDRINUSE, "busy")
            with self.assertRaisesRegex(ValueError, "Port 8443 is already in use"):
                serve(self.root, self.root / "cert", self.root / "key", 8443)
            terminal.assert_not_called()
            server.assert_not_called()

    async def test_console_readiness(self) -> None:
        """Check status without sharing operator credentials or model metadata.

        Returns:
            None after verifying readiness, loading, offline and bad configuration.
        """
        (self.root / "ui/dist/assets").mkdir(parents=True)
        app = console(self.root, 8443, "test-login")
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            base_url="https://127.0.0.1:8443", transport=transport
        ) as client:
            path = "/console/gateway-status"
            with (
                patch.dict("os.environ", GATEWAY_PORT="8000"),
                patch("inference_gateway.management.httpx.AsyncClient") as factory,
            ):
                probe = factory.return_value.__aenter__.return_value.get
                probe.return_value = httpx.Response(
                    200, json={"ready": True, "model": "private"}
                )
                response = await client.get(
                    path, headers={"Authorization": "Bearer test"}
                )
                probe.assert_awaited_once_with("http://127.0.0.1:8000/readyz")
                self.assertEqual(response.json(), {"status": "ready"})
                self.assertEqual(response.headers["cache-control"], "no-store")
                self.assertEqual((await client.get("/manage/model")).status_code, 401)
                await client.post(
                    "/manage/login",
                    headers={"origin": "https://127.0.0.1:8443"},
                    json="test-login",
                )
                model = await client.get("/manage/model")
                self.assertEqual(model.json(), {"model": "private"})
                self.assertEqual(model.headers["cache-control"], "no-store")
                probe.return_value = httpx.Response(503, json={"ready": False})
                self.assertEqual((await client.get(path)).json(), {"status": "waiting"})
                probe.return_value = httpx.Response(200, text="unexpected")
                self.assertEqual((await client.get(path)).json(), {"status": "unknown"})
                probe.side_effect = httpx.ConnectError("refused")
                self.assertEqual((await client.get(path)).json(), {"status": "offline"})
                with patch.dict("os.environ", GATEWAY_PORT="8443"):
                    self.assertEqual(
                        (await client.get(path)).json(), {"status": "configuration"}
                    )
                self.assertEqual(probe.await_count, 5)

    def test_collection_schema_upgrade(self) -> None:
        """Open an access database predating collections without replacing credentials.

        Returns:
            None once the old credential works and a new pending grant is visible.
        """
        issued = manage(self.keys, "test", "issue", key=self.key)
        with sqlite3.connect(self.keys / "access.sqlite3") as db:
            db.execute("DROP TABLE collections")
        db.close()
        grant = Invitation(key=self.key, minutes=15, operation="disposable-schema-test")
        invite(self.keys, "test", grant, None)
        self.assertEqual(history(self.keys)[0]["status"], "pending")
        self.assertIsNotNone(authenticate(self.keys, "Bearer " + str(issued["secret"])))

    async def test_one_time_collection(self) -> None:
        """Race two recipients against a disposable store and inspect disclosure.

        Returns:
            None once the unique winning key authenticates and replay fails.
        """
        (self.root / "ui/dist/assets").mkdir(parents=True)
        origin = "https://127.0.0.1:8443"
        transport = httpx.ASGITransport(app=console(self.root, 8443, "test-login"))
        async with (
            httpx.AsyncClient(
                base_url=origin, transport=transport, headers={"origin": origin}
            ) as admin,
            httpx.AsyncClient(
                base_url=origin, transport=transport, headers={"origin": origin}
            ) as client,
        ):
            await admin.post("/manage/login", json="test-login")
            data = (await admin.get("/manage/inventory")).json()
            body = {
                "key": self.key.model_dump(mode="json"),
                "minutes": 15,
                "operation": "x" * 20,
            }
            self.assertEqual(
                (await admin.post("/manage/invite", json=body)).status_code, 403
            )
            admin.headers["x-csrf-token"] = data["csrf"]
            receipt = (await admin.post("/manage/invite", json=body)).json()
            self.assertEqual(
                (await admin.post("/manage/invite", json=body)).status_code, 400
            )
            token = receipt["link"].split("#")[1]
            self.assertEqual((await client.get("/manage/inventory")).status_code, 401)
            self.assertEqual(
                (
                    await client.post(
                        "/collect/preview",
                        json={"token": token},
                        headers={"origin": "https://other.example"},
                    )
                ).status_code,
                403,
            )
            preview = await client.post("/collect/preview", json={"token": token})
            self.assertNotIn("secret", preview.json())
            self.assertEqual(preview.json()["collection"], receipt["id"])
            self.assertEqual((await admin.get("/manage/inventory")).json()["keys"], [])
            claim = {"token": token, "collection": receipt["id"]}
            results = await asyncio.gather(
                *(client.post("/collect/claim", json=claim) for _ in range(2))
            )
            self.assertEqual(sorted(r.status_code for r in results), [200, 404])
            response = next(r for r in results if r.status_code == 200)
            self.assertEqual(response.headers["cache-control"], "no-store")
            secret = response.json()["secret"]
            self.assertIsNotNone(authenticate(self.keys, "Bearer " + secret))
            self.assertEqual(
                (await client.post("/collect/preview", json=claim)).status_code, 404
            )
            inventory = await admin.get("/manage/inventory")
            self.assertEqual(len(inventory.json()["keys"]), 1)
            self.assertEqual(
                inventory.json()["collections"][0]["credential"], response.json()["id"]
            )
            for value in (token, secret):
                self.assertNotIn(value, inventory.text)
                self.assertNotIn(
                    value.encode(), (self.keys / "access.sqlite3").read_bytes()
                )

    def test_collection_invalidations(self) -> None:
        """Cancel, expire, restore and narrow policy without reviving pending grants.

        Returns:
            None after verifying all revoked and stale invitations fail closed.
        """
        request = Invitation(key=self.key, minutes=1, operation="a" * 20)
        cancelled = invite(self.keys, "test", request, None)
        cancel_invitation(self.keys, "test", str(cancelled["id"]))
        with self.assertRaises(ValueError):
            collect(
                self.keys, digest(str(cancelled["token"])), None, str(cancelled["id"])
            )
        expired = invite(
            self.keys, "test", request.model_copy(update={"operation": "b" * 20}), None
        )
        with patch(
            "inference_gateway.collections.time.time", return_value=expired["expires"]
        ):
            with self.assertRaises(ValueError):
                collect(self.keys, digest(str(expired["token"])), None)
            self.assertEqual(history(self.keys)[0]["status"], "expired")
        link = invite(
            self.keys, "test", request.model_copy(update={"operation": "c" * 20}), None
        )
        report(self.root / ".gateway/usage")
        snapshot_state(self.root / ".gateway", self.root / "backup", restore=False)
        snapshot_state(self.root / "backup", self.root / "restored", restore=True)
        self.assertEqual(history(self.root / "restored/keys")[0]["status"], "cancelled")
        with self.assertRaises(ValueError):
            collect(self.root / "restored/keys", digest(str(link["token"])), None)
        manage(
            self.keys,
            "test",
            "update",
            policy=self.policy.model_copy(update={"models": frozenset(["changed"])}),
        )
        with self.assertRaises(ValueError):
            collect(self.keys, digest(str(link["token"])), None, str(link["id"]))
        manage(self.keys, "test", "disable", "docs")
        self.assertFalse(any(c["status"] == "pending" for c in history(self.keys)))

    async def test_console(self) -> None:
        """Verify operator session boundaries and retry-safe issuance.

        Returns:
            None after sign-in, authorization, rotation, revocation and logout.
        """
        (self.root / "ui/dist/assets").mkdir(parents=True)
        origin = "https://127.0.0.1:8443"
        app = console(self.root, 8443, "test-login")
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(base_url=origin, transport=transport) as client:
            for endpoint in (
                "model",
                "settings",
                "inventory",
                "status",
                "audit",
                "deployments",
            ):
                self.assertEqual(
                    (await client.get("/manage/" + endpoint)).status_code, 401
                )
            path = "/manage/inventory"
            self.assertEqual(
                (
                    await client.get(
                        path, headers={"Authorization": "Bearer test-login"}
                    )
                ).status_code,
                401,
            )
            self.assertEqual(
                (await client.post("/manage/login", json="test-login")).status_code, 403
            )
            client.headers["origin"] = origin
            self.assertEqual(
                (await client.post("/manage/login", json="test-login")).status_code, 200
            )
            csrf = (await client.get(path)).json()["csrf"]
            body = {
                "action": "issue",
                "operation": "x" * 20,
                "key": self.key.model_dump(mode="json"),
            }
            url = "/manage/change"
            self.assertEqual((await client.post(url, json=body)).status_code, 403)
            client.headers["x-csrf-token"] = csrf
            issued = (await client.post(url, json=body)).json()
            header = "Bearer " + issued["secret"]
            self.assertEqual(
                (await client.post(url, json=body)).json(), {"id": issued["id"]}
            )
            self.assertNotIn(issued["secret"], (await client.get(path)).text)
            self.assertNotIn(
                issued["secret"].encode(), (self.keys / "access.sqlite3").read_bytes()
            )
            with patch("inference_gateway.api.auth.time.time", return_value=4102444800):
                self.assertIsNone(authenticate(self.keys, header))
            new = manage(self.keys, "test", "rotate", issued["id"])
            self.assertIsNotNone(authenticate(self.keys, header))
            manage(self.keys, "test", "revoke", issued["id"])
            self.assertIsNone(authenticate(self.keys, header))
            self.assertIsNotNone(
                authenticate(self.keys, "Bearer " + str(new["secret"]))
            )
            manage(self.keys, "test", "disable", "docs")
            self.assertIsNone(authenticate(self.keys, "Bearer " + str(new["secret"])))
            self.assertEqual(
                (await client.post("/manage/logout", json={})).status_code, 204
            )
            self.assertEqual((await client.get(path)).status_code, 401)
