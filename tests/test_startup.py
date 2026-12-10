"""Exercise profile selection, model cache reuse and runtime readiness."""

import argparse
import contextlib
from contextlib import AbstractContextManager
from typing import TypeVar
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import serving
import start

import profiles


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
            (serving, "STATE", self.root / ".gateway"),
            (start.constants, "HF_HUB_CACHE", str(self.root / "cache")),
        ]:
            self.enter(patch.object(obj, key, value))
        self.enter(patch.object(start, "detect", return_value="apple"))
        self.runtime = self.enter(
            patch.object(start, "check_runtime", return_value="python")
        )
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
        self.runtime.assert_not_called()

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
        self.runtime.assert_not_called()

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
        cfg = serving.engine_config(self.profile, "apple", "/weights")
        self.assertTrue(cfg["language-model-only"])
        self.assertEqual(cfg["limit-mm-per-prompt"]["image"], 0)
        vision = dict(self.profile, inputs="text-image", **{"images-per-request": 1})
        cfg = serving.engine_config(vision, "apple", "/weights")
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
            self.assertEqual(serving.detect(None), "apple")
            with self.assertRaisesRegex(ValueError, "Linux"):
                serving.detect("nvidia")

    def test_exit_and_timeout_never_promote_failed_profile(self) -> None:
        """Verify failed and timed-out starts preserve recovery state.

        Returns:
            None. Failed expectations raise an assertion error.
        """
        with (
            patch.object(serving, "apple_loaded", side_effect=["", ""]),
            patch.object(serving, "port_free"),
            patch.object(serving, "run"),
            self.assertRaisesRegex(RuntimeError, "unavailable"),
        ):
            serving.deploy("apple", self.profile, self.root, self.root, "/python", 1)
        with (
            patch.object(serving, "apple_loaded", return_value=""),
            patch.object(serving, "port_free"),
            patch.object(serving, "run"),
            patch("time.monotonic", side_effect=[0, 2]),
            self.assertRaisesRegex(RuntimeError, "timed out"),
        ):
            serving.deploy("apple", self.profile, self.root, self.root, "/python", 1)
        self.assertFalse((start.STATE / "apple/last-good.yaml").exists())

    def test_apple_waits_for_first_spawn(self) -> None:
        """Verify a pending first launchd spawn can reach readiness.

        Returns:
            None. Failed expectations raise an assertion error.
        """
        with (
            patch.object(
                serving,
                "apple_loaded",
                side_effect=[
                    "",
                    "state = spawn scheduled\nlast exit code = (never exited)",
                    "state = running",
                ],
            ),
            patch.object(serving, "port_free"),
            patch.object(serving, "run"),
            patch("time.sleep"),
            patch.object(serving, "ready", side_effect=[False, True]),
        ):
            serving.deploy("apple", self.profile, self.root, self.root, "/python", 5)

    def test_confirmed_healthy_profile_can_be_restored(self) -> None:
        """Verify both the previous and current successful profiles are retained.

        Returns:
            None. Failed expectations raise an assertion error.
        """
        with (
            patch.object(
                serving, "apple_loaded", side_effect=["", "state = running"] * 2
            ),
            patch.object(serving, "port_free"),
            patch.object(serving, "run"),
            patch.object(serving, "ready", return_value=True),
        ):
            for limit in [256, 512]:
                serving.deploy(
                    "apple",
                    {**self.profile, "max-model-len": limit},
                    self.root,
                    self.root,
                    "/python",
                    1,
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
            serving.verify_image_request("test", 5)
        body = json.loads(post.call_args.args[0].data)
        image = body["messages"][0]["content"][1]["image_url"]["url"]
        self.assertTrue(image.startswith("data:image/png;base64,"))
        with (
            patch("urllib.request.urlopen", return_value=io.BytesIO(b'{"choices":[]}')),
            self.assertRaisesRegex(ValueError, "no completion"),
        ):
            serving.verify_image_request("test", 5)
