"""Regression tests for builder failure propagation and parallel processing."""

# These tests guard CI/release behavior: failed patch commands must be visible without discarding good app outputs.
# The repo's local test command is unittest, so assertion contexts stay on TestCase instead of pytest.
# ruff: noqa: PT009, PT027, SLF001

import io
import os
from concurrent.futures import Future
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from typing import Self, cast
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile

from environs import Env
from loguru import logger

import main as builder_main
from src.apks.signing import SigningKey
from src.exceptions import PatchingFailedError
from src.parser import Parser
from src.signals import OperationCancelledError
from src.structs.secret import SecretStr
lazy from src.app import APP
lazy from src.config import BuilderConfig
lazy from src.patches import Patches


class _FailedProcess:
    """Process double that emits output but exits non-zero like a failed CLI invocation."""

    def __init__(self: Self) -> None:
        """Store process output on the instance so each mocked run is isolated."""
        self.stdout = io.BytesIO(b"patching failed\n")
        self.returncode = 2
        self.pid = 12345

    def wait(self: Self) -> int:
        """Return the configured non-zero code after stdout has been drained."""
        return self.returncode


class _SuccessfulProcess:
    """Process double that lets tests inspect the generated command without running Java."""

    def __init__(self: Self) -> None:
        """Store successful output so Parser.patch_app reaches its completion path."""
        self.stdout = io.BytesIO(b"patching finished\n")
        self.returncode = 0
        self.pid = 12345

    def wait(self: Self) -> int:
        """Return a successful code after stdout has been drained."""
        return self.returncode


class _FailedProcessProducingOutput:
    """Process double that models Morphe continuing after one patch failure."""

    def __init__(self: Self, output_file: Path) -> None:
        """Store the expected output file so wait can simulate CLI write timing."""
        self.output_file = output_file
        self.stdout = io.BytesIO(b"patching failed\n")
        self.returncode = 2
        self.pid = 12345

    def wait(self: Self) -> int:
        """Create a patched APK before returning Morphe's non-zero patch-failure status."""
        self.output_file.write_bytes(b"patched apk")
        return self.returncode


def _patch_app() -> APP:
    """Build the minimum APP-shaped object needed to assemble a patch command."""
    return cast(
        "APP",
        SimpleNamespace(
            app_name="youtube",
            archs_to_build=[],
            target_abis=None,
            cli_dl="https://github.com/revanced/revanced-cli/releases/latest",
            cli_argsf="revanced-cli",
            effective_cli_argsf="revanced-cli",
            cli_p_args={
                "APK": ["__POSITIONAL__"],
                "CMD": ["patch"],
                "CONTINUE_ON_ERROR": [""],
                "DISABLED": ["-d"],
                "ENABLED": ["-e"],
                "EXCLUSIVE": ["--exclusive"],
                "EXTRA_FLAGS": [],
                "FORCE": ["--force"],
                "KEYSTORE": ["--keystore"],
                "KEYSTORE_ENTRY_ALIAS": [""],
                "KEYSTORE_ENTRY_PASSWORD": [""],
                "KEYSTORE_PASSWORD": [""],
                "OPTIONS": ["-O"],
                "OUTPUT": ["-o"],
                "PATCHES": ["-p"],
                "PATCHES_POST": ["-b"],
                "PURGE": ["--purge"],
                "RIP_LIB": [""],
                "STRIPLIBS": [""],
                "TEMPORARY_FILES_PATH": [""],
                "BYTECODE_MODE": [""],
            },
            compatible_versions={"20.1.0"},
            experiment=False,
            get_effective_version=lambda: "20.1.0",
            download_file_name="youtube.apk",
            get_cli_temporary_files_path=lambda config: str(
                config.temp_folder.joinpath("patch-source-temporary-files", "revanced-patches-youtube"),
            ),
            get_output_file_name=lambda: "youtube-output.apk",
            signing_key=SigningKey(Path("apks/revanced.keystore")),
            old_key=False,
            patch_bundles=[{"file_name": "patches.rvp"}],
            resource={"cli": {"file_name": "revanced-cli.jar"}},
        ),
    )


def _config(temp_folder: Path = Path("apks")) -> BuilderConfig:
    """Build the minimum BuilderConfig-shaped object needed by Parser.patch_app."""
    return cast(
        "BuilderConfig",
        SimpleNamespace(
            ci_test=False,
            apk_editor="apkeditor.jar",
            cli_temp_folder_name="patch-source-temporary-files",
            rip_libs_apps=[],
            temp_folder=temp_folder,
        ),
    )


class BuilderFailureTests(TestCase):
    """Verify failed builder work is surfaced as a failed build."""

    def test_patch_app_checks_native_libraries_before_publication(self: Self) -> None:
        """Incompatible native output is removed, while matching and noarch APKs survive."""
        app = _patch_app()
        app.target_abis = ["arm64-v8a"]

        def write_apk(_app: APP, target: Path) -> None:
            with ZipFile(target, "w") as apk:
                apk.writestr("classes.dex", b"dex")
                if abi:
                    apk.writestr(f"lib/{abi}/libexample.so", b"native")

        with TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            parser = Parser(cast("Patches", object()), _config(root))
            output = root / app.get_output_file_name()
            for abi in ("armeabi-v7a", "arm64-v8a", None):
                with self.subTest(abi=abi), patch.object(parser, "_patch_app", side_effect=write_apk):
                    if abi == "armeabi-v7a":
                        with self.assertRaisesRegex(PatchingFailedError, "armeabi-v7a.*arm64-v8a"):
                            parser.patch_app(app)
                        self.assertFalse(output.exists())
                    else:
                        parser.patch_app(app)
                        self.assertTrue(output.is_file())

    def test_patch_app_raises_when_cli_exits_non_zero(self: Self) -> None:
        """CLI log output is not success; the exit code must be enforced."""
        parser = Parser(cast("Patches", object()), _config())

        with patch("src.parser.Popen", return_value=_FailedProcess()), self.assertRaises(PatchingFailedError):
            parser.patch_app(_patch_app())

    def test_patch_app_passes_continue_on_error_when_profile_enables_it(self: Self) -> None:
        """Morphe profile should skip failed individual patches instead of aborting the app immediately."""
        parser = Parser(cast("Patches", object()), _config())
        app = _patch_app()
        # The test mutates only this app profile so the assertion covers profile-driven command generation.
        app.cli_p_args["CONTINUE_ON_ERROR"] = ["--continue-on-error"]
        # Morphe exposes a temp-path flag, so each app should avoid the shared default Morphe temp directory.
        app.cli_p_args["TEMPORARY_FILES_PATH"] = ["-t"]

        with patch("src.parser.Popen", return_value=_SuccessfulProcess()) as popen:
            parser.patch_app(app)

        command = popen.call_args.args[0]
        self.assertIn("--continue-on-error", command)
        self.assertIn("-t", command)
        self.assertIn(f"apks{os.sep}patch-source-temporary-files{os.sep}revanced-patches-youtube", command)

    def test_patch_app_forces_only_unlisted_versions(self: Self) -> None:
        """The CLI must keep skipping incompatible patches unless the APK version is unlisted."""
        parser = Parser(cast("Patches", object()), _config())
        cases: tuple[tuple[str, set[str], bool, bool], ...] = (
            ("20.1.0", {"20.1.0"}, False, False),
            ("20.2.0", {"20.1.0"}, False, True),
            ("20.2.0", set(), False, False),
            ("20.1.0", {"20.1.0"}, True, True),
        )
        for version, compatible_versions, experiment, forced in cases:
            with self.subTest(version=version, compatible_versions=compatible_versions, experiment=experiment):
                app = _patch_app()
                app.compatible_versions = compatible_versions
                app.experiment = experiment
                with (
                    patch.object(app, "get_effective_version", return_value=version),
                    patch("src.parser.Popen", return_value=_SuccessfulProcess()) as popen,
                ):
                    parser.patch_app(app)
                self.assertEqual(forced, "--force" in popen.call_args.args[0])

    def test_patch_logging_redacts_environment_option_values(self: Self) -> None:
        """Secrets reach the CLI but not the command log or echoed output."""
        app = _patch_app()
        config = _config()
        config.env = Env()
        parser = Parser(cast("Patches", object()), config)
        marker = "synthetic-option-value"
        inline_marker = "inline-option-value"
        app.options_file = config.global_options_file = "options.yml"
        app.options_raw = SecretStr(f"Demo: {{label: {inline_marker}}}")
        parser._load_patch_options(app)
        lines: list[str] = []
        sink = logger.add(lines.append, level="DEBUG", format="{message}")
        try:
            with patch.dict(os.environ, {"DEMO_OPTION": marker}):
                _, secret = parser._resolve_option_env("$__DEMO_OPTION__")
                self.assertIsNotNone(secret)
                assert secret is not None  # noqa: S101
                self.assertEqual("**********", str(secret))
                self.assertNotIn(marker, repr(secret))
                self.assertNotIn(marker, repr([secret]))
                raw = secret.get_secret_value()
                self.assertEqual(marker, raw)
                app.cli_p_args["EXTRA_FLAGS"] = ["--example", raw]
                process = _SuccessfulProcess()
                process.stdout = io.BytesIO(f"echoed: {raw} {inline_marker}\n".encode())
                with patch("src.parser.Popen", return_value=process) as popen:
                    parser.patch_app(app)
        finally:
            logger.remove(sink)
        self.assertIn(marker, popen.call_args.args[0])
        self.assertNotIn(marker, "".join(lines))
        self.assertNotIn(inline_marker, "".join(lines))
        self.assertIn("echoed: [redacted] [redacted]", "".join(lines))

    def test_patch_app_always_passes_extra_flags(self: Self) -> None:
        """Extra flags are always appended to the patch command."""
        parser = Parser(cast("Patches", object()), _config())
        app = _patch_app()
        app.cli_p_args["EXTRA_FLAGS"] = ["--unsigned", "--continue-on-error"]

        with patch("src.parser.Popen", return_value=_SuccessfulProcess()) as popen:
            parser.patch_app(app)

        command = popen.call_args.args[0]
        self.assertNotIn("--force", command)
        self.assertEqual(["--unsigned", "--continue-on-error"], command[-2:])

    def test_ci_patch_command_uses_profile_exclusive_flag(self) -> None:
        """The Java CLI must not enable unrelated patches by default in smoke mode."""
        config = _config()
        config.ci_test = True
        parser = Parser(cast("Patches", object()), config)
        with patch("src.parser.Popen", return_value=_SuccessfulProcess()) as popen:
            parser.patch_app(_patch_app())
        self.assertIn("--exclusive", popen.call_args.args[0])

    def test_patch_app_accepts_nonzero_continue_on_error_when_output_exists(self: Self) -> None:
        """A skipped patch should not fail the app when Morphe still wrote the patched APK."""
        with TemporaryDirectory() as tmp_dir:
            temp_folder = Path(tmp_dir)
            parser = Parser(cast("Patches", object()), _config(temp_folder))
            app = _patch_app()
            # This flag models Morphe's profile behavior and activates the non-zero-output success path.
            app.cli_p_args["CONTINUE_ON_ERROR"] = ["--continue-on-error"]
            output_file = temp_folder.joinpath(app.get_output_file_name())

            with patch("src.parser.Popen", return_value=_FailedProcessProducingOutput(output_file)):
                parser.patch_app(app)

    def test_main_continues_after_writing_partial_metadata_for_failed_apps(self: Self) -> None:
        """The builder should keep partial output usable when at least one app patches successfully."""
        env = SimpleNamespace(read_env=lambda: None)
        config = SimpleNamespace(
            apps=["youtube", "reddit"],
            ci_test=True,
            disable_caching=False,
            dry_run=False,
            max_parallel_apps=4,
        )
        side_effects = [{"youtube": {"output_file_name": "youtube.apk"}}, PatchingFailedError("reddit failed")]

        with (
            patch("main.Env", return_value=env),
            patch("main.BuilderConfig", return_value=config),
            patch("main.Downloader.extra_downloads"),
            patch("main.check_java"),
            patch("main.delete_old_changelog"),
            patch("main.load_older_updates", return_value={}),
            patch("main.process_single_app", side_effect=side_effects),
            patch("main.write_changelog_to_file") as write_changelog,
            patch("main.generate_obtainium_export") as generate_obtainium,
        ):
            builder_main.main()

        write_changelog.assert_called_once()
        generate_obtainium.assert_called_once()

    def test_main_does_not_publish_after_metadata_fetch_failure(self: Self) -> None:
        """A failed metadata fetch must stop before patching or replacing prior records."""
        env = SimpleNamespace(read_env=lambda: None)
        config = SimpleNamespace(apps=["youtube"], dry_run=False)
        with (
            patch("main.Env", return_value=env),
            patch("main.BuilderConfig", return_value=config),
            patch("main.Downloader.extra_downloads"),
            patch("main.check_java"),
            patch("main.delete_old_changelog"),
            patch("main.load_older_updates", side_effect=OSError("503 Backend.max_conn reached")),
            patch("main.process_single_app") as build_app,
            patch("main.write_changelog_to_file") as write_changelog,
            self.assertRaisesRegex(OSError, "Backend.max_conn reached"),
        ):
            builder_main.main()
        build_app.assert_not_called()
        write_changelog.assert_not_called()

    def test_main_fails_when_no_app_builds(self: Self) -> None:
        """Old update records must not turn a failed preferred-app build green."""
        env = SimpleNamespace(read_env=lambda: None)
        config = SimpleNamespace(
            apps=["youtube", "reddit"],
            ci_test=True,
            disable_caching=False,
            dry_run=False,
            max_parallel_apps=4,
        )

        with (
            patch("main.Env", return_value=env),
            patch("main.BuilderConfig", return_value=config),
            patch("main.Downloader.extra_downloads"),
            patch("main.check_java"),
            patch("main.delete_old_changelog"),
            patch("main.load_older_updates", return_value={"youtube": {"old": True}, "reddit": {"old": True}}),
            patch("main.process_single_app", side_effect=PatchingFailedError("patch failed")),
            patch("main.write_changelog_to_file"),
            patch("main.generate_obtainium_export"),
            self.assertRaisesRegex(PatchingFailedError, "reddit, youtube"),
        ):
            builder_main.main()


class _RecordingExecutor:
    """Executor double that exposes exact shutdown mode and submitted futures."""

    def __init__(self, futures: list[Future[dict[str, object]]], events: list[str]) -> None:
        self._futures = iter(futures)
        self.events = events
        self.shutdown_calls: list[tuple[bool, bool]] = []
        self.submitted: list[str] = []

    def submit(self, _function: object, app_name: str, *_args: object, **_kwargs: object) -> Future[dict[str, object]]:
        self.submitted.append(app_name)
        return next(self._futures)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_exc_info: object) -> None:
        self.shutdown(wait=True)

    def shutdown(self, *, wait: bool, cancel_futures: bool = False) -> None:
        self.shutdown_calls.append((wait, cancel_futures))
        self.events.append("executor-shutdown")


def _parallel_config() -> BuilderConfig:
    return cast(
        "BuilderConfig",
        SimpleNamespace(apps=["youtube", "reddit"], max_parallel_apps=2),
    )


class ParallelProcessingTests(TestCase):
    """Verify current parallel processing contract without signal ownership."""

    def test_all_futures_complete_without_signal_uses_one_waiting_shutdown(self: Self) -> None:
        """Use one waiting executor shutdown after normal completion."""
        events: list[str] = []
        first: Future[dict[str, object]] = Future()
        second: Future[dict[str, object]] = Future()
        first.set_result({"youtube": {}})
        second.set_result({"reddit": {}})
        executor = _RecordingExecutor([first, second], events)
        updates: dict[str, object] = {}

        with patch("main.ThreadPoolExecutor", return_value=executor):
            builder_main._process_apps_in_parallel(
                _parallel_config(),
                builder_main._build_caches(),
                updates,
                [],
                set(),
            )

        self.assertEqual(executor.shutdown_calls, [(True, False)])
        self.assertEqual(set(updates), {"youtube", "reddit"})

    def test_parallel_processing_catches_operation_cancelled_error(self: Self) -> None:
        """Verify OperationCancelledError from CancellationToken is caught in parallel processing."""
        first: Future[dict[str, object]] = Future()
        second: Future[dict[str, object]] = Future()
        first.set_result({"youtube": {}})
        second.set_exception(OperationCancelledError())
        executor = _RecordingExecutor([first, second], [])
        updates: dict[str, object] = {}

        with patch("main.ThreadPoolExecutor", return_value=executor):
            builder_main._process_apps_in_parallel(
                _parallel_config(),
                builder_main._build_caches(),
                updates,
                [],
                set(),
            )

        self.assertEqual(set(updates), {"youtube"})
        self.assertEqual(executor.shutdown_calls, [(True, False)])
