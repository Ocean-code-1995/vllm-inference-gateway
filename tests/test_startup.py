"""Exercise profile selection, model cache reuse and runtime readiness."""

import argparse
import contextlib
import io
import json
import sys
import tempfile
import unittest
from contextlib import AbstractContextManager
from pathlib import Path
from typing import TypeVar
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import serving
import start

from inference_gateway import profiles
from inference_gateway.runtime import apple, nvidia, select_runtime
from inference_gateway.runtime.contract import Runtime, Service, engine_config

Resource = TypeVar("Resource")


class StartupTests(unittest.TestCase):
    """Exercise startup contracts against a disposable repository."""

    def setUp(self) -> None:
        """Prepare an isolated repository, model profile and mocked runtime.

        Returns:
            None. Fixture resources are registered for cleanup.
        """
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.directory = self.root / "profiles/apple"
        self.directory.mkdir(parents=True)
        self.profile = {
            "model": "org/checkpoint",
            "revision": "a" * 40,
            "inputs": "text",
            "max-model-len": 256,
        }
        self.args = argparse.Namespace(
            target="apple", profile=None, non_interactive=False, timeout=2
        )
        for obj, key, value in [
            (start, "ROOT", self.root),
            (start, "STATE", self.root / ".gateway"),
            (start.constants, "HF_HUB_CACHE", str(self.root / "cache")),
        ]:
            self.enter(patch.object(obj, key, value))
        self.runtime = Mock(spec=Runtime)
        self.runtime.name = "apple"
        self.runtime.ensure_started.return_value = Service("test-job", "test logs")
        self.enter(patch.object(start, "select_runtime", return_value=self.runtime))
        self.deploy = self.enter(patch.object(start, "deploy"))
        self.output = self.enter(contextlib.redirect_stdout(io.StringIO()))

    def enter(self, context: AbstractContextManager[Resource]) -> Resource:
        """Enter a fixture context and register its cleanup with unittest.

        Args:
            context: Context manager for the lifetime of this test.

        Returns:
            The value produced by entering the context.
        """
        result = context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        return result

    def test_first_use_cancel_and_unattended(self) -> None:
        """Verify first-use cancellation and unattended failure leave no local profile.

        Returns:
            None. Failed expectations raise an assertion error.
        """
        with patch("builtins.input", return_value="n"):
            start.start(self.args)
        self.assertIn("No model is configured", self.output.getvalue())
        self.args.non_interactive = True
        with self.assertRaisesRegex(ValueError, "make start TARGET=apple"):
            start.start(self.args)
        self.assertFalse((self.directory / "local.yaml").exists())
        self.runtime.preflight.assert_not_called()

    def test_missing_named_and_invalid_saved_profile(self) -> None:
        """Check errors for missing, unsafe and malformed profile selections.

        Returns:
            None. Failed expectations raise an assertion error.
        """
        self.args.profile = "typo"
        with self.assertRaises(FileNotFoundError):
            start.start(self.args)
        self.args.profile = "../unowned"
        with self.assertRaises(ValueError):
            start.start(self.args)
        (self.directory / "local.yaml").write_text("[]")
        with self.assertRaisesRegex(ValueError, "local.yaml"):
            profiles.read_profile(self.directory, None)

    def test_first_confirmation_then_offline_restart(self) -> None:
        """Verify confirmation downloads once and a later start reuses local files.

        Returns:
            None. Failed expectations raise an assertion error.
        """
        checkpoint = self.root / "cache" / "snapshot"
        checkpoint.mkdir(parents=True)
        files = [("config.json", 2), ("weights.safetensors", 2)]
        for name, _ in files:
            (checkpoint / name).write_bytes(b"{}")
        with (
            patch.object(start, "preview", return_value=("missing", files)),
            patch.object(start, "choose", return_value=self.profile),
            patch("builtins.input", side_effect=["y", ""]),
            patch.object(start, "snapshot", return_value=str(checkpoint)) as download,
        ):
            start.start(self.args)
            download.assert_called_once()
        self.assertEqual(profiles.read_profile(self.directory, None)[1], self.profile)
        self.args.non_interactive = True
        with (
            patch.object(profiles, "snapshot", return_value=str(checkpoint)) as lookup,
            patch.object(start, "snapshot") as download,
        ):
            start.start(self.args)
            download.assert_not_called()
            self.assertTrue(
                all(call.kwargs["local_files_only"] for call in lookup.call_args_list)
            )
        self.assertEqual(self.deploy.call_count, 2)

    def test_canceled_edit_preserves_saved_profile(self) -> None:
        """Verify canceling an edit preserves the saved settings.

        Returns:
            None. Failed expectations raise an assertion error.
        """
        profiles.save_yaml(self.directory / "local.yaml", self.profile)
        with (
            patch.object(start, "preview", return_value=("cached", [])),
            patch.object(
                start,
                "choose",
                return_value=dict(self.profile, **{"max-model-len": 512}),
            ),
            patch("builtins.input", side_effect=["e", "q"]),
        ):
            start.start(self.args)
        self.assertEqual(profiles.read_profile(self.directory, None)[1], self.profile)
        self.runtime.preflight.assert_not_called()

    def test_incomplete_cache_and_failed_metadata(self) -> None:
        """Verify incomplete local data and failed Hub metadata yield unknown status.

        Returns:
            None. Failed expectations raise an assertion error.
        """
        manifest = self.root / "manifest"
        manifest.write_text(json.dumps([["shard.safetensors", 10]]))
        with patch.object(
            profiles, "snapshot", side_effect=[str(self.root), OSError()]
        ):
            status, files = profiles.preview(self.profile, self.root, manifest)
        self.assertIn("Unknown", status)
        self.assertIsNone(files)

    def test_modality_limits_and_checkpoint_compatibility(self) -> None:
        """Check per-modality limits and rejection of incompatible image checkpoints.

        Returns:
            None. Failed expectations raise an assertion error.
        """
        cfg = engine_config(self.profile, "127.0.0.1", "/weights")
        self.assertTrue(cfg["language-model-only"])
        self.assertEqual(cfg["limit-mm-per-prompt"]["image"], 0)
        vision = dict(self.profile, inputs="text-image", **{"images-per-request": 1})
        cfg = engine_config(vision, "127.0.0.1", "/weights")
        self.assertEqual(
            cfg["limit-mm-per-prompt"], {"image": 1, "audio": 0, "video": 0}
        )
        config = self.root / "config.json"
        with patch.object(profiles, "hf_hub_download", return_value=str(config)):
            config.write_text("{}")
            with self.assertRaisesRegex(ValueError, "vision configuration"):
                profiles.check_vision(vision, self.root, "apple")
            config.write_text(
                '{"vision_config": {}, "model_type":"qwen3_5","quantization_config":{"quant_method":"fp8"}}'
            )
            with self.assertRaisesRegex(ValueError, "text only"):
                profiles.check_vision(vision, self.root, "apple")

    def test_nvidia_unavailable_on_darwin_arm64(self) -> None:
        """Verify Apple detection and rejection of NVIDIA on ARM macOS.

        Returns:
            None. Failed expectations raise an assertion error.
        """
        with (
            patch("platform.system", return_value="Darwin"),
            patch("platform.machine", return_value="arm64"),
            patch("platform.mac_ver", return_value=("15.0", (), "")),
        ):
            self.assertEqual(select_runtime(None, self.root).name, "apple")
            with self.assertRaisesRegex(ValueError, "Linux"):
                select_runtime("nvidia", self.root)

    def test_exit_and_timeout_never_promote_failed_profile(self) -> None:
        """Verify failed and timed-out starts preserve recovery state.

        Returns:
            None. Failed expectations raise an assertion error.
        """
        self.runtime.status.return_value = "exited"
        with self.assertRaisesRegex(RuntimeError, "test logs"):
            serving.deploy(
                self.runtime, self.profile, self.root, self.root, 1, start.STATE
            )
        self.runtime.status.return_value = "starting"
        with (
            patch("time.monotonic", side_effect=[0, 0, 2]),
            patch("time.sleep"),
            self.assertRaisesRegex(RuntimeError, "timed out"),
        ):
            serving.deploy(
                self.runtime, self.profile, self.root, self.root, 1, start.STATE
            )
        self.assertFalse((start.STATE / "apple/last-good.yaml").exists())

    def test_coordinator_waits_for_model_readiness(self) -> None:
        """Verify startup precedes HTTP probing and a healthy endpoint promotes the profile.

        Returns:
            None after the fake runtime reaches readiness.
        """
        self.runtime.status.side_effect = ["starting", "running", "running"]
        with (
            patch("time.sleep"),
            patch.object(serving, "ready", side_effect=[False, True]) as probe,
        ):
            serving.deploy(
                self.runtime, self.profile, self.root, self.root, 5, start.STATE
            )
        self.assertEqual(probe.call_count, 2)
        self.assertTrue((start.STATE / "apple/last-good.yaml").is_file())

    def test_launchd_bootstrap_and_reuse(self) -> None:
        """Verify launchd identity, first-spawn classification and healthy reuse.

        Returns:
            None after checking the generated deployment on disk.
        """
        runtime = apple.AppleMetalRuntime(self.root)
        with patch.object(apple, "metal_python", return_value="/python"):
            runtime.preflight(self.root, 5)
        with (
            patch.object(apple, "apple_loaded", return_value=""),
            patch.object(apple, "port_free"),
            patch.object(apple, "run") as run,
        ):
            service = runtime.ensure_started(self.profile, self.root, self.root)
            command = run.call_args.args[0]
            job = Path(command[-1])
            self.assertEqual(command[:2], ["launchctl", "bootstrap"])
            self.assertEqual(job.parent.parent, start.STATE / "apple")
        with (
            patch.object(
                apple, "apple_loaded", return_value=f"path = {job}\nstate = running"
            ),
            patch.object(apple, "run") as run,
        ):
            self.assertEqual(
                runtime.ensure_started(self.profile, self.root, self.root), service
            )
            self.assertEqual(runtime.status(service), "running")
            run.assert_not_called()
        with patch.object(
            apple, "apple_loaded", return_value="last exit code = (never exited)"
        ):
            self.assertEqual(runtime.status(service), "starting")
        with patch.object(apple, "apple_loaded", return_value="last exit code = 1"):
            self.assertEqual(runtime.status(service), "exited")

    def test_launchd_waits_for_unload_before_replacement(self) -> None:
        """Verify a changing profile waits for the old job to relinquish its label.

        Returns:
            None once the expected bootout and bootstrap sequence is verified.
        """
        runtime = apple.AppleMetalRuntime(self.root)
        runtime.executable = "/python"
        with (
            patch.object(
                apple,
                "apple_loaded",
                side_effect=["path = /previous/service.plist", "state = SIGTERMed", ""],
            ),
            patch.object(apple, "port_free"),
            patch.object(apple, "run") as run,
            patch("time.sleep") as wait,
        ):
            service = runtime.ensure_started(self.profile, self.root, self.root)
            stop, launch = run.call_args_list
            self.assertEqual(stop.args[0], ["launchctl", "bootout", service.identifier])
            wait.assert_called_once()
            self.assertEqual(launch.args[0][:2], ["launchctl", "bootstrap"])

    def test_compose_uses_repository_and_host_cache(self) -> None:
        """Verify CUDA preflight, Compose mounts and owned container status.

        Returns:
            None after command and generated-config checks.
        """
        runtime = nvidia.NvidiaDockerRuntime(self.root)
        cache = self.root / "hub"
        prefix = ["docker", "compose", "--project-directory", str(self.root)]
        with patch.object(nvidia, "run"), patch("subprocess.run") as probe:
            runtime.preflight(cache, 7)
            self.assertEqual(
                probe.call_args.args[0],
                prefix
                + [
                    "run",
                    "--rm",
                    "--no-deps",
                    "--entrypoint",
                    "nvidia-smi",
                    "inference",
                    "-L",
                ],
            )
            self.assertEqual(probe.call_args.kwargs["timeout"], 7)
        profile = {**self.profile, "gpu-memory-utilization": 0.8}
        with patch.object(nvidia, "run") as run:
            run.return_value.stdout = "container-id\n"
            service = runtime.ensure_started(profile, cache, cache / "snapshot")
            up, lookup = run.call_args_list
            self.assertEqual(up.args[0], prefix + ["up", "-d", "inference"])
            self.assertEqual(lookup.args[0], prefix + ["ps", "-aq", "inference"])
            env = up.kwargs["env"]
            self.assertEqual(env["GATEWAY_SNAPSHOT_CACHE"], str(cache))
            config = profiles.read_profile(Path(env["GATEWAY_DEPLOYMENT"]), "serve")[1]
            self.assertEqual(config["model"], "/cache/snapshot")
            self.assertEqual(config["gpu-memory-utilization"], 0.8)
            self.assertEqual(config["host"], "0.0.0.0")
            for raw, expected in [
                ("created", "starting"),
                ("running", "running"),
                ("exited", "exited"),
            ]:
                run.return_value.stdout = raw
                self.assertEqual(runtime.status(service), expected)
                self.assertEqual(run.call_args.args[0][-1], "container-id")

    def test_confirmed_healthy_profile_can_be_restored(self) -> None:
        """Verify both the previous and current successful profiles are retained.

        Returns:
            None. Failed expectations raise an assertion error.
        """
        self.runtime.status.return_value = "running"
        with patch.object(serving, "ready", return_value=True):
            for limit in [256, 512]:
                serving.deploy(
                    self.runtime,
                    {**self.profile, "max-model-len": limit},
                    self.root,
                    self.root,
                    1,
                    start.STATE,
                )
        directory = start.STATE / "apple"
        self.assertEqual(profiles.read_profile(directory, "previous")[1], self.profile)
        self.assertEqual(
            profiles.read_profile(directory, "last-good")[1]["max-model-len"], 512
        )

    def test_vision_probe_sends_an_inline_image(self) -> None:
        """Verify the probe sends an inline PNG and rejects an empty completion.

        Returns:
            None. Failed expectations raise an assertion error.
        """
        with patch(
            "urllib.request.urlopen",
            return_value=io.BytesIO(b'{"choices":[{"message":{"content":"red"}}]}'),
        ) as post:
            serving.verify_image_request("test", 5, "http://127.0.0.1:8000")
        body = json.loads(post.call_args.args[0].data)
        image = body["messages"][0]["content"][1]["image_url"]["url"]
        self.assertTrue(image.startswith("data:image/png;base64,"))
        with (
            patch("urllib.request.urlopen", return_value=io.BytesIO(b'{"choices":[]}')),
            self.assertRaisesRegex(ValueError, "no completion"),
        ):
            serving.verify_image_request("test", 5, "http://127.0.0.1:8000")
