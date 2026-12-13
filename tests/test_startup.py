"""Exercise profile selection, model cache reuse and runtime readiness."""

import contextlib
import hashlib
import io
import json
import tempfile
import unittest
from contextlib import AbstractContextManager
from pathlib import Path
from typing import TypeVar
from unittest.mock import Mock, patch

from inference_gateway.access.credentials import manage
from inference_gateway.access.grants import SCOPES, Account, Key
from inference_gateway.config.gateway import LEGACY_POLICY
from inference_gateway.config.launcher import LauncherSettings
from inference_gateway.operations import serving
from inference_gateway.operations import startup as start
from inference_gateway.persistence import save_yaml
from inference_gateway.profiles.loader import read_profile
from inference_gateway.profiles.models import parse_profile
from inference_gateway.runtime import apple, checkpoints, nvidia, select_runtime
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
        self.directory = self.root / "model-profiles/apple"
        self.directory.mkdir(parents=True)
        directory = self.root / ".gateway/keys"
        manage(
            directory,
            "test",
            "create",
            policy=Account(
                account="test", owner="tester", scopes=SCOPES, models=["model"]
            ),
        )
        manage(
            directory,
            "test",
            "issue",
            key=Key(
                account="test", name="test", days=1, scopes=SCOPES, models=["model"]
            ),
        )
        self.settings = {
            "model": "org/checkpoint",
            "revision": "a" * 40,
            "inputs": "text",
            "max-model-len": 256,
        }
        self.profile = parse_profile(self.settings, "apple")
        self.args = LauncherSettings(
            policy=LEGACY_POLICY, target="apple", profile=None, non_interactive=False, timeout=2
        )
        self.state = self.root / ".gateway"
        self.enter(patch.object(start.constants, "HF_HUB_CACHE", str(self.root / "cache")))
        self.enter(patch.object(apple.AppleMetalRuntime, "start_api"))
        self.runtime = Mock(spec=Runtime)
        self.runtime.name = "apple"
        self.runtime.ensure_started.return_value = Service("test-job", "test logs")
        self.enter(patch.object(start, "select_runtime", return_value=self.runtime))
        self.deploy = self.enter(patch.object(start, "deploy", return_value=None))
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
        save_yaml(self.directory / "default.yaml", {"model": None})
        with patch("builtins.input", return_value="n"):
            start.start(self.root, self.args)
        self.assertIn("No model is configured", self.output.getvalue())
        self.args = self.args.model_copy(update={"non_interactive": True})
        with self.assertRaisesRegex(ValueError, "make start TARGET=apple"):
            start.start(self.root, self.args)
        self.assertFalse((self.directory / "local.yaml").exists())
        self.runtime.preflight.assert_not_called()

    def test_missing_named_and_invalid_saved_profile(self) -> None:
        """Check errors for missing, unsafe and malformed profile selections.

        Returns:
            None. Failed expectations raise an assertion error.
        """
        self.args = self.args.model_copy(update={"profile": "typo"})
        with self.assertRaises(FileNotFoundError):
            start.start(self.root, self.args)
        self.args = self.args.model_copy(update={"profile": "../unowned"})
        with self.assertRaises(ValueError):
            start.start(self.root, self.args)
        (self.directory / "local.yaml").write_text("[]")
        with self.assertRaisesRegex(ValueError, "local.yaml"):
            read_profile(self.directory, None)

    def test_clean_offline_start_without_credentials(self) -> None:
        """Launch from a local snapshot with no keys or remote metadata calls.

        Returns:
            None after verifying the access store and the deployment handoff.
        """
        empty = self.root / "empty"
        state = empty / ".gateway"
        directory = empty / "model-profiles/apple"
        directory.mkdir(parents=True)
        (directory/"site.yaml").write_text(json.dumps(self.settings))
        checkpoint=self.root/"cache"/"snapshot"
        checkpoint.mkdir(parents=True)
        for name in ("config.json","weights.safetensors"):
            (checkpoint/name).write_bytes(b"{}")
        args=self.args.model_copy(update={"profile":"site","non_interactive":True})
        with (
            patch.dict("os.environ",GATEWAY_OFFLINE="1",HF_HUB_OFFLINE="1"),
            patch.object(start,"preview") as preview,
            patch.object(start,"snapshot",return_value=str(checkpoint)) as snapshot,
        ):
            with self.assertRaisesRegex(ValueError,"Profile changed"):
                start.start(empty, args, "f" * 64)
            start.start(empty, args)
            preview.assert_not_called()
            self.assertTrue(snapshot.call_args.kwargs["local_files_only"])
            self.deploy.assert_called_once()
            self.assertFalse(start.has_access(state/"keys","org/checkpoint"))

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
            patch(
                "builtins.input",
                side_effect=["y", "org/checkpoint", "a" * 40, "", "256", "", ""],
            ),
            patch.object(start, "snapshot", return_value=str(checkpoint)) as download,
        ):
            start.start(self.root, self.args)
            download.assert_called_once()
        self.assertEqual(read_profile(self.directory, None)[1], self.settings)
        self.args = self.args.model_copy(update={"non_interactive": True})
        with (
            patch.object(
                checkpoints, "snapshot", return_value=str(checkpoint)
            ) as lookup,
            patch.object(start, "snapshot") as download,
        ):
            start.start(self.root, self.args)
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
        save_yaml(self.directory / "local.yaml", self.settings)
        with (
            patch.object(start, "preview", return_value=("cached", [])),
            patch.object(
                start,
                "choose",
                return_value=parse_profile(
                    {**self.settings, "max-model-len": 512}, "apple"
                ),
            ),
            patch("builtins.input", side_effect=["e", "q"]),
        ):
            start.start(self.root, self.args)
        self.assertEqual(read_profile(self.directory, None)[1], self.settings)
        self.runtime.preflight.assert_not_called()

    def test_incomplete_cache_and_failed_metadata(self) -> None:
        """Verify incomplete local data and failed Hub metadata yield unknown status.

        Returns:
            None. Failed expectations raise an assertion error.
        """
        manifest = self.root / "manifest"
        manifest.write_text(json.dumps([["shard.safetensors", 10]]))
        with patch.object(
            checkpoints, "snapshot", side_effect=[str(self.root), OSError()]
        ):
            status, files = checkpoints.preview(self.profile, self.root, manifest)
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
        vision = parse_profile(
            {**self.settings, "inputs": "text-image", "images-per-request": 1}, "apple"
        )
        cfg = engine_config(vision, "127.0.0.1", "/weights")
        self.assertEqual(
            cfg["limit-mm-per-prompt"], {"image": 1, "audio": 0, "video": 0}
        )
        config = self.root / "config.json"
        with patch.object(checkpoints, "hf_hub_download", return_value=str(config)):
            config.write_text("{}")
            with self.assertRaisesRegex(ValueError, "vision configuration"):
                checkpoints.check_vision(vision, self.root, "apple")
            config.write_text(
                '{"vision_config": {}, "model_type":"qwen3_5","quantization_config":{"quant_method":"fp8"}}'
            )
            with self.assertRaisesRegex(ValueError, "text only"):
                checkpoints.check_vision(vision, self.root, "apple")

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
            self.assertEqual(select_runtime(self.args.model_copy(update={"target": None}), self.root).name, "apple")
            with self.assertRaisesRegex(ValueError, "Linux"):
                select_runtime(self.args.model_copy(update={"target": "nvidia"}), self.root)

    def test_exit_and_timeout_never_promote_failed_profile(self) -> None:
        """Verify failed and timed-out starts preserve recovery state.

        Returns:
            None. Failed expectations raise an assertion error.
        """
        self.runtime.status.return_value = "exited"
        with self.assertRaisesRegex(RuntimeError, "test logs"):
            serving.deploy(
                self.runtime, self.profile, self.root, self.root, 1, self.state
            )
        self.runtime.status.return_value = "starting"
        with (
            patch("time.monotonic", side_effect=[0, 0, 2]),
            patch("time.sleep"),
            self.assertRaisesRegex(RuntimeError, "timed out"),
        ):
            serving.deploy(
                self.runtime, self.profile, self.root, self.root, 1, self.state
            )
        self.assertFalse((self.state / "apple/last-good.yaml").exists())

    def test_terminal_labels_follow_tail_source_switches(self) -> None:
        """Check model and gateway prefixes through repeated tail header switches.

        Returns:
            None once the output contains labeled lines without tail headers.
        """
        lines = b"==> /a dir/serve.log <==\nready\n==> /a dir/api.log <==\nrequest\n==> /a dir/serve.log <==\nworking\n"
        serving.display_logs(io.BytesIO(lines), False, {"/a dir/serve.log": "model", "/a dir/api.log": "gateway"})
        self.assertEqual(self.output.getvalue().splitlines(), ["[model] ready", "[gateway] request", "[model] working"])

    def test_interactive_logs_follow_until_session_closes(self) -> None:
        """Verify the log follower survives readiness and detaches on cleanup.

        Returns:
            None once the disposable follower has exited.
        """
        log = self.root / "engine.log"
        log.touch()
        self.runtime.ensure_started.return_value = Service(
            "test-job", str(log), follow_logs=("tail", "-n", "0", "-f", str(log))
        )
        self.runtime.status.return_value = "running"
        with contextlib.ExitStack() as session, patch.object(serving, "ready", return_value=True):
            follower = serving.deploy(
                self.runtime, self.profile, self.root, self.root, 2, self.state, session
            )
            assert follower is not None
            self.assertIsNone(follower.poll())
        self.assertIsNotNone(follower.poll())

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
                self.runtime, self.profile, self.root, self.root, 5, self.state
            )
        self.assertEqual(probe.call_count, 2)
        self.assertTrue((self.state / "apple/last-good.yaml").is_file())

    def test_same_public_name_for_target_specific_checkpoints(self) -> None:
        """Keep separate checkpoint paths and expose one model name on both targets.

        Returns:
            None after verifying the engine configuration and saved profile values.
        """
        for target in ("apple", "nvidia"):
            checkpoint = f"org/{target}-weights"
            settings = {**self.settings, "model": checkpoint, "public-model-name": "chat-model"}
            if target == "nvidia":
                settings["gpu-memory-utilization"] = 0.8
            profile = parse_profile(settings, target)
            model_dir = self.root / checkpoint
            cfg = engine_config(profile, "127.0.0.1", model_dir)
            self.assertEqual(cfg["model"], str(model_dir))
            self.assertEqual(cfg["served-model-name"], ["chat-model"])
            self.assertEqual(profile.yaml_settings(), settings)

    def test_gateway_revision_tracks_inference_dependencies(self) -> None:
        """Check which package changes require gateway replacement.

        Returns:
            None after checking inference dependencies and unrelated operator files.
        """
        package = self.root / "package"
        (package / "api/management").mkdir(parents=True)
        (package / "api/__init__.py").touch()
        obs = package / "observability"
        obs.mkdir()
        (obs / "__init__.py").touch()
        writer = obs / "events.py"
        writer.write_text("version = 1")
        original = apple.gateway_revision(package, False)
        (obs / "terminal.py").write_text("color = True")
        (package / "api/management/app.py").touch()
        self.assertEqual(apple.gateway_revision(package, False), original)
        self.assertNotEqual(apple.gateway_revision(package, True), original)
        for folder in ("api/inference", "access", "profiles", "config"):
            with self.subTest(folder=folder):
                (package / folder).mkdir()
                source = package / folder / "module.py"
                source.touch()
                self.assertNotEqual(apple.gateway_revision(package, False), original)
                source.unlink()
        writer.write_text("version = 2")
        self.assertNotEqual(apple.gateway_revision(package, False), original)

    def test_launchd_bootstrap_and_reuse(self) -> None:
        """Verify launchd identity, first-spawn classification and healthy reuse.

        Returns:
            None after checking the generated deployment on disk.
        """
        runtime = apple.AppleMetalRuntime(self.root, self.args)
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
            self.assertEqual(job.parent.parent, self.state / "apple")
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
        runtime = apple.AppleMetalRuntime(self.root, self.args)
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
        runtime = nvidia.NvidiaDockerRuntime(self.root, self.args)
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
        profile = parse_profile(
            {**self.settings, "gpu-memory-utilization": 0.8}, "nvidia"
        )
        with patch.object(nvidia, "run") as run:
            run.return_value.stdout = "container-id\n"
            service = runtime.ensure_started(profile, cache, cache / "snapshot")
            self.assertEqual(service.follow_logs[-2:], ("gateway", "inference"))
            up, lookup = run.call_args_list
            self.assertEqual(up.args[0], prefix + ["up", "-d", "--build", "gateway"])
            self.assertEqual(lookup.args[0], prefix + ["ps", "-aq", "inference"])
            env = up.kwargs["env"]
            self.assertEqual(env["GATEWAY_SNAPSHOT_CACHE"], str(cache))
            config = read_profile(Path(env["GATEWAY_DEPLOYMENT"]), "serve")[1]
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
                    parse_profile({**self.settings, "max-model-len": limit}, "apple"),
                    self.root,
                    self.root,
                    1,
                    self.state,
                )
        directory = self.state / "apple"
        self.assertEqual(read_profile(directory, "previous")[1], self.settings)
        self.assertEqual(read_profile(directory, "last-good")[1]["max-model-len"], 512)

    def test_existing_deployment_identities(self) -> None:
        """Verify production adapters reproduce the pre-migration engine files.

        Returns:
            None after comparing engine settings and deployment directories.
        """
        fixture = Path(__file__).parent / "fixtures/profile-compatibility.json"
        for case in json.loads(fixture.read_text()):
            target = case["target"]
            settings = case["profile"]
            with self.subTest(target=target, settings=settings):
                profile = parse_profile(settings, target)
                self.assertEqual(
                    json.dumps(profile.yaml_settings(), sort_keys=True),
                    json.dumps(settings, sort_keys=True),
                )
                if target == "apple":
                    runtime = apple.AppleMetalRuntime(self.root, self.args)
                    runtime.executable = "/python"
                    with (
                        patch.object(apple, "apple_loaded", return_value=""),
                        patch.object(apple, "run"),
                        patch.object(apple, "port_free"),
                    ):
                        runtime.ensure_started(
                            profile, Path("/cache"), Path("/cache/snapshot")
                        )
                else:
                    with patch.object(nvidia, "run") as run:
                        run.return_value.stdout = "container-id"
                        nvidia.NvidiaDockerRuntime(self.root, self.args).ensure_started(
                            profile, self.root, self.root / "snapshot"
                        )
                expected = case["engine"]
                digest = case["digest"]
                if target == "apple":
                    expected = {**expected, "port": 8001}
                    digest = hashlib.sha256(
                        json.dumps(expected, sort_keys=True).encode()
                    ).hexdigest()
                deployment = self.state / target / digest
                self.assertEqual(read_profile(deployment, "serve")[1], expected)

    def test_invalid_profiles_stop_before_cache_lookup(self) -> None:
        """Exercise field errors through unattended startup for both targets.

        Returns:
            None after checking source and field diagnostics for each failure.
        """
        self.args = self.args.model_copy(update={"non_interactive": True})
        for target, key, value in [
            ("apple", "max-model-len", True),
            ("apple", "max-model-len", "256"),
            ("apple", "model", "bad/repo/id"),
            ("apple", "revision", "A" * 40),
            ("apple", "inputs", "video"),
            ("apple", "extra", 1),
            ("apple", "gpu-memory-utilization", None),
            ("apple", "images-per-request", True),
            ("apple", "images-per-request", None),
            ("nvidia", "gpu-memory-utilization", True),
            ("nvidia", "gpu-memory-utilization", "1"),
            ("nvidia", "gpu-memory-utilization", 0),
            ("nvidia", "gpu-memory-utilization", 1.01),
        ]:
            with self.subTest(target=target, key=key, value=value):
                directory = self.root / "model-profiles" / target
                settings = {**self.settings, key: value}
                if key == "images-per-request":
                    settings["inputs"] = "text-image"
                if value is None and key == "images-per-request":
                    del settings[key]
                save_yaml(directory / "local.yaml", settings)
                self.runtime.name = target
                with (
                    patch.object(start, "preview") as preview,
                    self.assertRaises(ValueError) as error,
                ):
                    start.start(self.root, self.args)
                self.assertIn(str(directory / "local.yaml"), str(error.exception))
                self.assertIn(key, str(error.exception))
                preview.assert_not_called()
        self.runtime.preflight.assert_not_called()

    def test_inactive_image_setting_round_trip(self) -> None:
        """Keep legacy text-only settings readable even with inactive image limits.

        Returns:
            None after checking persistence and the effective image limit.
        """
        settings = {**self.settings, "images-per-request": "unused"}
        profile = parse_profile(settings, "apple")
        self.assertEqual(profile.yaml_settings(), settings)
        self.assertEqual(
            engine_config(profile, "localhost", "/model")["limit-mm-per-prompt"][
                "image"
            ],
            0,
        )
