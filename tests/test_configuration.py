"""Contract tests for host configuration and the private gateway handoff."""

import json
import os
import plistlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pydantic import ValidationError

from inference_gateway.api.inference.app import from_environment
from inference_gateway.config.gateway import (
    GatewayPolicy,
    GatewaySettings,
)
from inference_gateway.config.loader import load_connection, load_settings
from inference_gateway.profiles.loader import read_profile
from inference_gateway.profiles.models import parse_profile
from inference_gateway.runtime import apple, nvidia
from inference_gateway.runtime.gateway import gateway_config


class ConfigurationTests(unittest.TestCase):
    """Use disposable host files and simulated services."""

    def setUp(self) -> None:
        """Isolate process variables and the deployment root.

        Returns:
            A clean environment with automatic cleanup after each test.
        """
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / "config").mkdir()
        self.yaml = self.root / "config/gateway.yaml"
        shipped = Path(__file__).resolve().parents[1] / "config/gateway.yaml"
        self.yaml.write_bytes(shipped.read_bytes())
        environment = patch.dict(os.environ, {"PATH": os.defpath}, clear=True)
        environment.start()
        self.addCleanup(environment.stop)
        self.profile = parse_profile(
            {
                "model": "org/model",
                "revision": "a" * 40,
                "inputs": "text",
                "max-model-len": 256,
            },
            "apple",
        )

    def test_precedence_and_immutable_defaults(self) -> None:
        """Merge overrides per field and ignore empty Make exports.

        Returns:
            None after confirming flags, process, local file and YAML precedence.
        """
        policy = load_settings(self.root).policy
        self.yaml.write_text(self.yaml.read_text().replace("write: 15", "write: 8"))
        self.assertEqual(policy.timeouts.write, 15)
        (self.root / ".env").write_text(
            "TARGET=apple\nPROFILE=local\nNON_INTERACTIVE=true\n"
            "GATEWAY_TIMEOUTS__READ=48\nGATEWAY_ADMISSION__CONCURRENT_CHATS=5\n"
            "HF_HUB_CACHE=custom/cache\nVLLM_METAL_PYTHON=/custom/bin/python\n"
        )
        os.environ.update(PROFILE="", TARGET="nvidia", GATEWAY_TIMEOUTS__READ="66")
        settings = load_settings(self.root, target="apple", profile=None)
        self.assertEqual(settings.target, "apple")
        self.assertEqual(settings.profile, "local")
        self.assertTrue(settings.non_interactive)
        self.assertEqual(settings.hf_hub_cache, self.root / "custom/cache")
        self.assertEqual(settings.vllm_metal_python, "/custom/bin/python")
        self.assertEqual(settings.policy.timeouts.read, 66)
        self.assertEqual(settings.policy.timeouts.write, 8)
        self.assertEqual(settings.policy.admission.concurrent_chats, 5)
        self.assertNotIn("HF_HUB_CACHE", os.environ)
        with self.assertRaises(ValidationError):
            settings.policy.timeouts.read = 7

    def test_invalid_configuration_is_redacted(self) -> None:
        """Reject unsafe or invalid settings before runtime selection.

        Returns:
            None after checking error names and redaction.
        """
        for key, value in [
            ("GATEWAY_TIMEOUTS__READ", "nan"),
            ("GATEWAY_ADMISSION__CONCURRENT_CHATS", "-2"),
            ("GATEWAY_ADMISSION__TYPO", "private-value"),
            ("GATEWAY_PORT", "65536"),
            ("STARTUP_TIMEOUT", "0"),
            ("NON_INTERACTIVE", "private-value"),
        ]:
            with self.subTest(key=key), patch.dict(os.environ, {key: value}):
                with self.assertRaisesRegex(ValueError, key) as error:
                    load_settings(self.root)
                self.assertNotIn("private-value", str(error.exception))
        for content in [
            "timeouts: {read: true}",
            "timeouts: [private-value",
            "unexpected: private-value",
            "[]",
        ]:
            self.yaml.write_text(content)
            with self.assertRaises(ValueError) as error:
                load_settings(self.root)
            self.assertNotIn("private-value", str(error.exception))

    def test_complete_policy_is_required(self) -> None:
        """Prevent silent fallback to historical values on new deployments.

        Returns:
            None after verifying required fields and the shipped baseline.
        """
        self.assertEqual(load_settings(self.root).policy.admission.concurrent_chats, 2)
        self.yaml.write_text("timeouts: {read: 12}\n")
        with self.assertRaisesRegex(ValueError, "GATEWAY_TIMEOUTS__CONNECT"):
            load_settings(self.root)
        with self.assertRaises(ValidationError):
            GatewayPolicy.model_validate({})
        self.yaml.unlink()
        with self.assertRaises(FileNotFoundError):
            load_settings(self.root)

    def test_duplicate_keys(self) -> None:
        """Reject ambiguous profiles and nested gateway policy before validation.

        Returns:
            None after checking key names and source line numbers.
        """
        self.yaml.write_text("timeouts:\n  read: 12\n  read: 19\n")
        with self.assertRaisesRegex(ValueError, "Duplicate key 'read' on line 3"):
            load_settings(self.root)
        local = self.root / "local.yaml"
        local.write_text("model: first\nmodel: second\n")
        with self.assertRaisesRegex(ValueError, "Duplicate key 'model' on line 2"):
            read_profile(self.root, None)
        local.write_text("<<: {model: first, model: second}\n")
        with self.assertRaisesRegex(ValueError, "Duplicate key 'model'"):
            read_profile(self.root, None)
        local.write_text("<<: {model: inherited}\nmodel: explicit\n")
        self.assertEqual(read_profile(self.root, None)[1]["model"], "explicit")

    def test_connection_ignores_draft_deployment(self) -> None:
        """Keep smoke clients usable during invalid policy and launcher edits.

        Returns:
            None after verifying only the selected listener is validated.
        """
        self.yaml.write_text("invalid: [")
        (self.root / ".env").write_text("TARGET=invalid\nGATEWAY_PORT=8111\n")
        self.assertEqual(load_connection(self.root).base_url, "http://127.0.0.1:8111")
        os.environ["GATEWAY_PORT"] = "8123"
        self.assertEqual(load_connection(self.root).gateway_port, 8123)
        os.environ["GATEWAY_PORT"] = "70000"
        with self.assertRaises(ValidationError):
            load_connection(self.root)

    def test_profile_upgrade(self) -> None:
        """Prefer new files while preserving ignored profiles on upgrade.

        Returns:
            None when legacy local and named profiles remain discoverable.
        """
        old = self.root / "profiles/apple"
        current = self.root / "model-profiles/apple"
        old.mkdir(parents=True)
        current.mkdir(parents=True)
        (current / "default.yaml").write_text("model: null")
        for name in ("local", "custom"):
            path = old / f"{name}.yaml"
            path.write_text("model: saved")
            self.assertEqual(read_profile(current, name)[0], path)
        self.assertEqual(read_profile(current, None)[0], old / "local.yaml")
        (current / "local.yaml").write_text("model: updated")
        self.assertEqual(read_profile(current, None)[0], current / "local.yaml")

    def test_gateway_requires_private_connection_settings(self) -> None:
        """Fail closed on missing configuration and invalid URLs.

        Returns:
            None when validation reports no raw credential text.
        """
        with self.assertRaises(ValidationError) as missing:
            GatewaySettings()
        self.assertEqual(missing.exception.error_count(), 4)
        os.environ["GATEWAY_UPSTREAM_URL"] = "private-value"
        with self.assertRaises(ValidationError) as error:
            GatewaySettings()
        self.assertNotIn("private-value", str(error.exception))

    def test_snapshot_and_legacy_gateway(self) -> None:
        """Read policy from the snapshot even if host overrides later change.

        Returns:
            None when a new snapshot changes policy and an old one still loads.
        """
        original = gateway_config(
            self.root, "apple", self.profile, load_settings(self.root).policy
        )
        os.environ["GATEWAY_TIMEOUTS__READ"] = "123"
        policy = load_settings(self.root).policy
        updated = gateway_config(self.root, "apple", self.profile, policy)
        self.assertNotEqual(updated, original)
        legacy = self.root / "legacy.json"
        data = json.loads(original.read_text())
        data.pop("policy_version")
        previous = self.root / "previous.json"
        old = data["policy"]["admission"]
        data["policy"]["admission"] = {
            k: old[k] for k in ("requests_per_minute", "concurrent_chats", "body_bytes")
        }
        data["policy"]["timeouts"]["read"] = 72
        previous.write_text(json.dumps(data))
        data.pop("policy")
        legacy.write_text(json.dumps(data))
        secret = self.root / "upstream.key"
        secret.write_text("private-value")
        os.environ.update(
            GATEWAY_UPSTREAM_URL="http://127.0.0.1:8001",
            GATEWAY_KEYS=str(self.root),
            GATEWAY_UPSTREAM_KEY_FILE=str(secret),
            GATEWAY_TIMEOUTS__READ="99",
        )
        for path, expected in [(legacy, 90), (previous, 72), (updated, 123)]:
            os.environ["GATEWAY_CONFIG"] = str(path)
            with patch("inference_gateway.api.inference.app.create_app") as create:
                from_environment()
                self.assertEqual(create.call_args.kwargs["timeouts"].read, expected)
                self.assertEqual(create.call_args.args[2].timeout.read, expected)

    def test_runtime_handoff(self) -> None:
        """Exercise both adapter entry points without starting a model.

        Returns:
            None after checking port propagation and matching gateway policies.
        """
        os.environ.update(GATEWAY_PORT="8111", GATEWAY_ADMISSION__CONCURRENT_CHATS="7")
        settings = load_settings(self.root)
        runtime = apple.AppleMetalRuntime(self.root, settings=settings)
        with patch.object(apple, "activate_job") as activate:
            runtime.start_api(self.profile, "test", "gui/1")
        job = plistlib.loads(activate.call_args.args[1].read_bytes())
        self.assertIn("8111", job["ProgramArguments"])
        apple_config = Path(job["EnvironmentVariables"]["GATEWAY_CONFIG"])
        profile = parse_profile(
            {**self.profile.yaml_settings(), "gpu-memory-utilization": 0.8}, "nvidia"
        )
        docker = nvidia.NvidiaDockerRuntime(self.root, settings=settings)
        with patch.object(nvidia, "run") as run:
            run.return_value.stdout = "container"
            service = docker.ensure_started(profile, self.root, self.root / "snapshot")
        self.assertEqual(service.base_url, "http://127.0.0.1:8111")
        env = run.call_args.kwargs["env"]
        self.assertEqual(env["GATEWAY_PORT"], "8111")
        for path in (apple_config, Path(env["GATEWAY_CONFIG"])):
            self.assertEqual(
                json.loads(path.read_text())["policy"], settings.policy.model_dump()
            )
