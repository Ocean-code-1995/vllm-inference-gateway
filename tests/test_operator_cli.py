"""Exercise the installed CLI and Make entry points with disposable host state."""

import asyncio
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from inference_gateway.cli.main import main
from inference_gateway.operations import smoke
from scripts import release

ROOT = Path(__file__).resolve().parents[1]
GATEWAY = Path(sys.executable).with_name("gateway")


class OperatorCommands(unittest.TestCase):
    """Run the installed command outside the installation directory."""

    def setUp(self) -> None:
        """Create an independent installation and operator environment.

        Returns:
            None after copying Make targets and shared configuration.
        """
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cwd = Path(tmp.name)
        self.root = self.cwd / "example installation"
        shutil.copytree(ROOT / "make", self.root / "make")
        shutil.copyfile(ROOT / "Makefile", self.root / "Makefile")
        (self.root / "config").mkdir()
        shutil.copyfile(ROOT / "config/gateway.yaml", self.root / "config/gateway.yaml")
        self.env = {"PATH": os.environ["PATH"], "HOME": str(self.cwd)}

    def invoke(
        self, *args: str, make: bool = False, success: bool = True
    ) -> subprocess.CompletedProcess[str]:
        """Run one command without a terminal, setup downloads or host overrides.

        Args:
            *args: CLI arguments or Make targets and variables.
            make: Use Make in the installation instead of the installed executable.
            success: Whether the process should exit successfully.
        Returns:
            Captured diagnostics and output after checking the exit status.
        """
        prefix = (
            ["make", "--no-print-directory", f"GATEWAY={shlex.quote(str(GATEWAY))}"]
            if make
            else [str(GATEWAY), "--root", str(self.root)]
        )
        result = subprocess.run(
            [*prefix, *args],
            env=self.env,
            cwd=self.root if make else self.cwd,
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=20,
            check=False,
        )
        self.assertEqual(result.returncode == 0, success, result.stderr)
        return result

    def test_discovery_and_make_default(self) -> None:
        """Check generated help and ensure neither entry point starts a service.

        Returns:
            None after inspecting top-level, nested and Make help.
        """
        self.env["GATEWAY_API_KEY"] = "private-example"
        help_text = self.invoke("--help").stdout
        for group in (
            "start",
            "smoke",
            "keys",
            "accounts",
            "usage",
            "audit",
            "restore",
            "backup",
            "console",
        ):
            self.assertIn(group, help_text)
        self.assertNotIn("private-example", help_text)
        self.assertIn("--secret-file", self.invoke("keys", "issue", "--help").stdout)
        self.assertIn("--profile", self.invoke("start", "--help").stdout)
        default = self.invoke(make=True).stdout
        self.assertEqual(default, self.invoke("help", make=True).stdout)
        for group in ("Gateway", "Console", "Development", "Release"):
            self.assertIn(group, default)
        for target in (
            "start",
            "smoke-stream",
            "console-local",
            "docs-structure",
            "release-verify",
        ):
            self.assertIn(target, default)
        self.assertFalse((self.root / ".gateway").exists())

    def test_start_settings_and_interrupt(self) -> None:
        """Verify command-line precedence and a bounded startup interruption.

        Returns:
            None after checking the arguments forwarded to the packaged startup operation.
        """
        (self.root / ".env").write_text(
            "TARGET=nvidia\nPROFILE=default\nSTARTUP_TIMEOUT=60\n"
        )
        with (
            patch.dict(
                os.environ, {"PROFILE": "shell", "STARTUP_TIMEOUT": "70"}, clear=True
            ),
            patch(
                "inference_gateway.operations.startup.start",
                side_effect=KeyboardInterrupt,
            ) as launch,
        ):
            with self.assertRaises(SystemExit) as stopped:
                main(
                    self.root,
                    [
                        "start",
                        "--target",
                        "apple",
                        "--timeout",
                        "15",
                        "--non-interactive",
                    ],
                )
        self.assertEqual(stopped.exception.code, 130)
        root, settings, digest = launch.call_args.args
        self.assertEqual(root, self.root.resolve())
        self.assertEqual(
            (settings.target, settings.profile, settings.timeout),
            ("apple", "shell", 15),
        )
        self.assertTrue(settings.non_interactive)
        self.assertIsNone(digest)

    def test_failure_parity(self) -> None:
        """Fail before deployment with the same diagnostic under both interfaces.

        Returns:
            None after checking failed launches, missing keys and untouched state.
        """
        (self.root / ".env").write_text("STARTUP_TIMEOUT=0\n")
        direct = self.invoke("start", "--non-interactive", success=False)
        wrapped = self.invoke("start", "NON_INTERACTIVE=1", make=True, success=False)
        self.assertEqual(direct.returncode, 1)
        self.assertIn("STARTUP_TIMEOUT", direct.stderr)
        self.assertIn(direct.stderr.strip(), wrapped.stderr)
        for call in (
            self.invoke("smoke", success=False),
            self.invoke("smoke-stream", make=True, success=False),
        ):
            self.assertIn("GATEWAY_API_KEY", call.stderr)
        self.env["GATEWAY_API_KEY"] = "private-example\n"
        invalid = self.invoke("smoke", success=False)
        self.assertIn("GATEWAY_API_KEY", invalid.stderr)
        self.assertNotIn("private-example", invalid.stderr)
        self.assertFalse((self.root / ".gateway").exists())

    def test_json_and_key_lifecycle(self) -> None:
        """Check JSON compatibility, secret delivery, overlap and explicit revocation.

        Returns:
            None after verifying that inventory, reports and errors omit secrets.
        """
        grants = ("--scope", "models:read", "--model", "local-chat")
        self.invoke("accounts", "create", "docs", "--owner", "platform", *grants)
        accounts = self.invoke("accounts", "list", "--json").stdout
        self.assertEqual(
            json.loads(accounts), json.loads(self.invoke("accounts", "list").stdout)
        )
        issue = (
            "keys",
            "issue",
            "--account",
            "docs",
            "--name",
            "test",
            "--days",
            "2",
            *grants,
        )
        first = self.invoke(*issue)
        self.assertEqual(first.stderr, "")
        self.assertTrue(
            first.stdout.startswith("gw_") and len(first.stdout.split()) == 1
        )
        records = self.invoke("keys", "list", "--json").stdout
        uid = json.loads(records)[0]["id"]
        rotated = self.invoke("keys", "rotate", uid)
        self.assertTrue(
            rotated.stdout.startswith("gw_") and len(rotated.stdout.split()) == 1
        )
        self.assertNotEqual(first.stdout, rotated.stdout)
        before = self.invoke("keys", "inspect", uid, "--json").stdout
        self.assertIsNone(json.loads(before)[0]["revoked"])
        self.invoke("key-revoke", f"KEY_ID={uid}", make=True)
        after = self.invoke("keys", "inspect", uid).stdout
        self.assertIsNotNone(json.loads(after)[0]["revoked"])
        usage = self.invoke("usage", "--json").stdout
        self.assertEqual(json.loads(usage), [])
        receipt = self.invoke(*issue, "--secret-file", "new.key").stdout
        self.assertEqual(set(json.loads(receipt)), {"id"})
        sink = self.root / "new.key"
        self.assertEqual(sink.stat().st_mode & 0o777, 0o600)
        denied = self.invoke(*issue, "--secret-file", "new.key", success=False)
        self.assertEqual(denied.stdout, "")
        public = (
            records
            + before
            + after
            + usage
            + receipt
            + denied.stderr
            + self.invoke("audit").stdout
        )
        for secret in (first.stdout.strip(), rotated.stdout.strip(), sink.read_text()):
            self.assertTrue(secret and secret not in public)
        self.assertFalse((self.cwd / ".gateway").exists())

    def test_release_makefiles(self) -> None:
        """Exercise the packaged Makefile against a compiled-only console fixture.

        Returns:
            None after verifying includes, prebuilt UI reuse and mandatory TLS settings.
        """
        for name in (
            "pyproject.toml",
            "uv.lock",
            "compose.yaml",
            "Dockerfile.gateway",
            ".dockerignore",
            "deploy/console.service",
            "deploy/inference.service",
            "deploy/ingress.conf",
            "model-profiles/apple/default.yaml",
            "model-profiles/nvidia/default.yaml",
        ):
            dest = self.root / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, dest)
        (self.root / "ui/dist").mkdir(parents=True)
        (self.root / "ui/dist/index.html").touch()
        bundle = self.cwd / "bundle"
        with patch.object(release, "ROOT", self.root):
            release.stage(bundle, "test")
        self.root = bundle
        self.assertIn("console-local", self.invoke("help", make=True).stdout)
        self.assertIn(
            "Set CONSOLE_CERT", self.invoke("console", make=True, success=False).stderr
        )
        self.assertIn(
            "Set CONSOLE_PRIVATE_KEY",
            self.invoke(
                "console", "CONSOLE_CERT=site.crt", make=True, success=False
            ).stderr,
        )
        self.assertFalse((bundle / "ui/node_modules").exists())


class StreamingCheck(unittest.IsolatedAsyncioTestCase):
    """Exercise the CLI against a loopback SSE fixture on a non-default port."""

    async def asyncSetUp(self) -> None:
        """Start a temporary server with no model or deployment settings.

        Returns:
            None after writing the port and an intentionally invalid deployment file.
        """
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        server = await asyncio.start_server(self.respond, "127.0.0.1", 0)
        self.addAsyncCleanup(server.wait_closed)
        self.addCleanup(server.close)
        port = server.sockets[0].getsockname()[1]
        (self.root / ".env").write_text(f"GATEWAY_PORT={port}\n")
        (self.root / "config").mkdir()
        (self.root / "config/gateway.yaml").write_text("invalid: [")
        self.ending = "data: [DONE]\n\n"
        self.env = {"PATH": os.environ["PATH"], "GATEWAY_API_KEY": "fixture-key"}

    async def respond(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        """Serve model discovery and one controlled chat response per connection.

        Args:
            reader: Incoming HTTP request bytes.
            writer: Disposable loopback connection.
        Returns:
            None once the response is closed or the client cancels.
        """
        try:
            request = await reader.readuntil(b"\r\n\r\n")
            if b"Authorization: Bearer fixture-key" not in request:
                writer.write(b"HTTP/1.1 401 Unauthorized\r\nConnection: close\r\n\r\n")
            elif request.startswith(b"GET /v1/models "):
                writer.write(
                    b'HTTP/1.1 200 OK\r\nConnection: close\r\n\r\n{"data":[{"id":"local"}]}'
                )
            else:
                size = next(
                    int(line.split(b":")[1])
                    for line in request.splitlines()
                    if line.lower().startswith(b"content-length:")
                )
                await reader.readexactly(size)
                writer.write(
                    b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nConnection: close\r\n\r\n"
                )
                writer.write(b'data: {"choices":[{"delta":{"content":"ok"}}]}\n\n' * 2)
                if self.ending == "wait":
                    await reader.read()
                else:
                    writer.write(self.ending.encode())
            await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    async def test_stream_results(self) -> None:
        """Require complete framing and suppress upstream error bodies.

        Returns:
            None after the positive case and two unsuccessful stream checks.
        """
        for ending, expected in [
            (self.ending, "PASS"),
            ("", "before [DONE]"),
            ('data: {"error":"fixture-key"}\n\n', "streaming error"),
        ]:
            self.ending = ending
            result = await asyncio.to_thread(
                subprocess.run,
                [str(GATEWAY), "smoke"],
                cwd=self.root,
                env=self.env,
                capture_output=True,
                text=True,
                timeout=12,
                check=False,
            )
            self.assertEqual(result.returncode, 0 if expected == "PASS" else 1)
            self.assertIn(expected, result.stdout + result.stderr)
            self.assertNotIn("fixture-key", result.stdout + result.stderr)

    async def test_stalled_stream(self) -> None:
        """Bound a stream that stalls before the terminal marker.

        Returns:
            None when the client reports the timeout and releases its connection.
        """
        self.ending = "wait"
        with (
            patch.dict(os.environ, self.env, clear=True),
            patch.object(smoke, "STREAM_TIMEOUT", 0.15),
        ):
            with self.assertRaisesRegex(ValueError, "Timed out"):
                await smoke.smoke_stream(self.root)
