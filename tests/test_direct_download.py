"""Tests for direct binary resource downloads."""

# Direct download headers are part of the integration contract with binary bundle endpoints.
# unittest keeps this test consistent with the existing test suite dependencies.
# ruff: noqa: PT009

import os
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from types import SimpleNamespace
from typing import Self, cast
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile

import pytest
from environs import Env

from src.apks.repack import get_apk_version
from src.app import APP
from src.config import BuilderConfig
from src.downloader.download import Downloader
from src.exceptions import DownloadError


class _BinaryResponse:
    """Small response double that behaves like a successful streaming binary response."""

    status_code = 200
    text = ""

    def __init__(self: Self, body: bytes) -> None:
        """Store bytes so the downloader writes a real file during the test."""
        self._body = body
        self.headers = {"content-length": str(len(body))}
        self.closed = False

    def iter_content(self: Self, chunk_size: int) -> list[bytes]:
        """Return one chunk because chunking behavior is not what this test is verifying."""
        return [self._body]

    def close(self: Self) -> None:
        """Record close calls because streamed responses must release their connection."""
        self.closed = True


def _config(temp_folder: Path) -> BuilderConfig:
    """Build only the config fields needed by the direct downloader."""
    return cast(
        "BuilderConfig",
        # These are the downloader policy fields exercised by the tests without constructing the full env config.
        SimpleNamespace(
            apk_editor="apkeditor.jar",
            existing_downloaded_apks=[],
            github_pat=None,
            gitlab_pat=None,
            git_hosts={},
            dry_run=False,
            disable_caching=False,
            temp_folder=temp_folder,
            repack_split_apks=False,
            device_spec=temp_folder / "device-spec.json",
        ),
    )


def _write_zip(path: Path, names: list[str]) -> None:
    """Create a small archive with controlled entries so APK shape detection is deterministic."""
    with ZipFile(path, "w") as zip_file:
        for name in names:
            # Entry contents do not matter; only root filenames drive the merge decision.
            zip_file.writestr(name, b"content")


class DirectDownloadTests(TestCase):
    """Verify generic direct downloads handle patch bundle endpoints explicitly."""

    def test_apk_version_can_be_read_from_inner_split_bundle_apk(self: Self) -> None:
        """Version discovery should inspect a bundled base APK when the outer archive has no manifest."""
        with TemporaryDirectory() as tmp_dir:
            bundle_path = Path(tmp_dir) / "youtube.apkm"
            with ZipFile(bundle_path, "w") as bundle:
                bundle.writestr("base.apk", b"inner-apk")

            with patch(
                "src.apks.repack.APK",
                return_value=SimpleNamespace(version_name="20.51.39"),
            ) as apk_parser:
                version = get_apk_version(bundle_path)

        self.assertEqual("20.51.39", version)
        apk_parser.assert_called_once_with(b"inner-apk", raw=True)

    def test_patch_bundle_direct_download_requests_octet_stream(self: Self) -> None:
        """ReVanced API's `.rvp` endpoint should be requested as raw binary content."""
        with TemporaryDirectory() as tmp_dir:
            config = _config(Path(tmp_dir))
            response = _BinaryResponse(b"patch-bundle")

            with patch("src.downloader.download.session.get", return_value=response) as request_get:
                Downloader(config).direct_download("https://api.revanced.app/v5/patches.rvp", "patches.rvp")

        self.assertEqual("application/octet-stream", request_get.call_args.kwargs["headers"]["Accept"])
        self.assertIn("timeout", request_get.call_args.kwargs)

    def test_authenticated_artifact_redirect_keeps_credentials_on_origin(self: Self) -> None:
        """Cross-origin file delivery does not inherit the release host's headers."""
        with TemporaryDirectory() as tmp_dir:
            config = _config(Path(tmp_dir))
            credentials = {"X-Forge-Credential": "synthetic-token"}
            redirects = [_BinaryResponse(b""), _BinaryResponse(b"")]
            for response, location in zip(redirects, ("/next", "https://files.example.test/artifact"), strict=True):
                response.status_code = 302
                response.headers["location"] = location
            success = _BinaryResponse(b"artifact")
            with (
                patch("src.downloader.download.auth_headers", return_value=credentials) as auth,
                patch("src.downloader.download.session.get", side_effect=[*redirects, success]) as get,
            ):
                Downloader(config).direct_download("https://git.example.test/artifact.mpp", "artifact")
            auth.assert_called_once()
            self.assertEqual(b"artifact", Path(tmp_dir, "artifact").read_bytes())
            self.assertTrue(all(response.closed for response in redirects))
            calls = get.call_args_list
            self.assertIn("X-Forge-Credential", calls[0].kwargs["headers"])
            self.assertIn("X-Forge-Credential", calls[1].kwargs["headers"])
            self.assertEqual({"Accept": "application/octet-stream"}, calls[2].kwargs["headers"])
            self.assertTrue(all(not call.kwargs["allow_redirects"] for call in calls))

    def test_existing_partial_file_is_replaced_when_size_does_not_match(self: Self) -> None:
        """Interrupted downloads should be retried instead of treating a partial target as cache-valid."""
        with TemporaryDirectory() as tmp_dir:
            config = _config(Path(tmp_dir))
            target = Path(tmp_dir, "patches.rvp")
            target.write_bytes(b"partial")
            response = _BinaryResponse(b"complete-patch-bundle")

            with patch("src.downloader.download.session.get", return_value=response):
                Downloader(config).direct_download("https://api.revanced.app/v5/patches.rvp", "patches.rvp")

            self.assertEqual(b"complete-patch-bundle", target.read_bytes())
            self.assertEqual([], list(Path(tmp_dir).glob(".patches.rvp.*.part")))
            self.assertTrue(response.closed)

    def test_existing_complete_file_is_kept_when_size_matches(self: Self) -> None:
        """Matching content length is the cache-valid signal for an already downloaded artifact."""
        with TemporaryDirectory() as tmp_dir:
            config = _config(Path(tmp_dir))
            target = Path(tmp_dir, "patches.rvp")
            target.write_bytes(b"cached-patch-bundle")
            response = _BinaryResponse(b"cached-patch-bundle")

            with patch("src.downloader.download.session.get", return_value=response):
                Downloader(config).direct_download("https://api.revanced.app/v5/patches.rvp", "patches.rvp")

            self.assertEqual(b"cached-patch-bundle", target.read_bytes())
            self.assertEqual([], list(Path(tmp_dir).glob(".patches.rvp.*.part")))
            self.assertTrue(response.closed)

    def test_existing_complete_file_is_replaced_when_caching_is_disabled(self: Self) -> None:
        """DISABLE_CACHING should force a fresh download even when a complete artifact exists."""
        with TemporaryDirectory() as tmp_dir:
            config = _config(Path(tmp_dir))
            config.disable_caching = True
            target = Path(tmp_dir, "patches.rvp")
            target.write_bytes(b"cached-patch-bundle")
            response = _BinaryResponse(b"fresh-patch-bundle")

            with patch("src.downloader.download.session.get", return_value=response):
                Downloader(config).direct_download("https://api.revanced.app/v5/patches.rvp", "patches.rvp")

            self.assertEqual(b"fresh-patch-bundle", target.read_bytes())
            self.assertEqual([], list(Path(tmp_dir).glob(".patches.rvp.*.part")))
            self.assertTrue(response.closed)

    def test_opaque_direct_url_detects_and_repacks_native_splits(self: Self) -> None:
        """A split download without a URL extension still takes the native input path."""
        payload = BytesIO()
        with ZipFile(payload, "w") as bundle:
            bundle.writestr("base.apk", b"base")
            bundle.writestr("split_config.en.apk", b"language")
        app = cast(
            "APP",
            SimpleNamespace(
                app_name="demo",
                download_dl="https://example.test/download?asset=123",
                app_version="1.0",
                effective_cli_argsf="reseam-cli",
            ),
        )
        with TemporaryDirectory() as directory:
            config = _config(Path(directory))
            config.repack_split_apks = True
            config.device_spec.write_text('{"screenDensity":450,"supportedAbis":["arm64-v8a"]}', encoding="utf-8")
            response = _BinaryResponse(payload.getvalue())
            with (
                patch("src.downloader.download.session.get", return_value=response),
                patch("src.apks.merge.subprocess.run") as editor,
            ):
                file_name = Downloader(config).download_direct_apk(app)
            self.assertEqual("demo.apk-repack.apks", Path(file_name).name)
            with ZipFile(config.temp_folder / file_name) as prepared:
                self.assertEqual(["base.apk", "split_config.en.apk"], prepared.namelist())
            editor.assert_not_called()

    def test_opaque_direct_download_keeps_raw_splits_across_backends(self) -> None:
        """A merge must not feed the next backend a prepared APK in place of the raw response."""
        payload = BytesIO()
        with ZipFile(payload, "w") as bundle:
            bundle.writestr("base.apk", b"base")
        app = cast(
            "APP",
            SimpleNamespace(
                app_name="demo",
                download_dl="https://example.test/download",
                app_version="1.0",
                effective_cli_argsf="revanced-cli",
            ),
        )

        def merge_apk(_editor: Path, _source: Path, output: Path) -> None:
            _write_zip(output, ["AndroidManifest.xml"])

        with TemporaryDirectory() as directory:
            root = Path(directory)
            old = root / "demo.apk"
            _write_zip(old, ["AndroidManifest.xml"])
            old_apk = old.read_bytes()
            response, cache_response = (_BinaryResponse(payload.getvalue()) for _ in range(2))
            response.headers = cache_response.headers = {}
            downloader = Downloader(_config(root))
            with (
                patch("src.downloader.download.session.get", side_effect=[response, cache_response]),
                patch("src.downloader.download.merge_split_apks", side_effect=merge_apk) as merge,
            ):
                merged = root / downloader.download_direct_apk(app)
                app.effective_cli_argsf = "reseam-cli"
                native = root / downloader.download_direct_apk(app)
            merge.assert_called_once()
            raw = merge.call_args.args[1]
            self.assertNotEqual(raw, merged)
            self.assertEqual(old_apk, old.read_bytes())
            self.assertEqual(payload.getvalue(), raw.read_bytes())
            self.assertEqual(payload.getvalue(), native.read_bytes())
            self.assertEqual(".apks", native.suffix)

    def test_existing_apk_uses_documented_filename_and_never_discovers_source(self) -> None:
        """Local APKs can be built without configured mirrors, even for unknown apps."""
        with TemporaryDirectory() as directory, patch.dict(os.environ, {"EXISTING_DOWNLOADED_APKS": "demo"}):
            config = BuilderConfig(Env())
            config.temp_folder = Path(directory)
            local = config.temp_folder / "demo.apk"
            _write_zip(local, ["AndroidManifest.xml"])
            app = APP("demo", "app.demo", config)
            with (
                patch("src.downloader.factory.DownloaderFactory.discover_source") as discover,
                patch("src.downloader.download.get_apk_version", return_value="2.1") as version,
            ):
                app.download_apk_for_patching(config, {}, Lock())
            discover.assert_not_called()
            version.assert_called_once_with(local)
            self.assertEqual(
                ("demo.apk", "local://demo.apk", "2.1"),
                (app.download_file_name, app.download_dl, app.resolved_version),
            )

    def test_existing_misnamed_split_keeps_original(self) -> None:
        """A native patcher receives the split suffix without moving the supplied APK."""
        env = {"EXISTING_DOWNLOADED_APKS": "demo", "DEMO_CLI_ARGSF": "reseam-cli"}
        with TemporaryDirectory() as directory, patch.dict(os.environ, env):
            config = BuilderConfig(Env())
            config.temp_folder = Path(directory)
            original = config.temp_folder / "demo.apk"
            _write_zip(original, ["base.apk", "split_config.en.apk"])
            before = original.read_bytes()
            app = APP("demo", "app.demo", config)
            with patch("src.downloader.download.get_apk_version", return_value="2.1"):
                app.download_apk_for_patching(config, {}, Lock())
            self.assertEqual(Path("prepared-apks/demo.apk.apks"), Path(app.download_file_name))
            self.assertEqual(before, original.read_bytes())
            self.assertEqual(before, (config.temp_folder / app.download_file_name).read_bytes())

    def test_zip_named_standalone_apk_is_not_merged(self) -> None:
        """The contents identify a standalone APK regardless of its source or filename."""
        with TemporaryDirectory() as directory:
            root = Path(directory)
            original = root / "demo.zip"
            _write_zip(original, ["AndroidManifest.xml", "assets/embedded.apk"])
            payload = original.read_bytes()
            config = _config(root)
            config.repack_split_apks = True
            config.device_spec.touch()
            downloader = Downloader(config)
            url = "https://example.test/demo.zip"
            for backend in ("revanced-cli", "morphe-cli", "reseam-cli"):
                with self.subTest(backend=backend):
                    app = cast("APP", SimpleNamespace(app_name="demo", effective_cli_argsf=backend))
                    with (
                        patch.object(downloader, "latest_version", return_value=(original.name, url)),
                        patch("src.downloader.download.get_apk_version", return_value="1.0"),
                        patch("src.downloader.download.repack_apks") as repack,
                        patch("src.downloader.download.merge_split_apks") as merge,
                    ):
                        config.existing_downloaded_apks = ["demo"]
                        name, source = downloader.download("latest", app)
                        self.assertEqual("local://demo.zip", source)
                        config.existing_downloaded_apks = []
                        self.assertEqual((name, url), downloader.download("latest", app))
                    repack.assert_not_called()
                    merge.assert_not_called()
                    self.assertEqual(Path("prepared-apks/demo.zip.apk"), Path(name))
                    self.assertEqual(payload, (root / name).read_bytes())
                    self.assertEqual(payload, original.read_bytes())

    def test_existing_invalid_apk_is_not_renamed_by_apkeditor(self) -> None:
        """A local APK without a manifest or nested APKs is not a split archive."""
        with TemporaryDirectory() as directory:
            config = _config(Path(directory))
            config.existing_downloaded_apks = ["demo"]
            original = config.temp_folder / "demo.apk"
            _write_zip(original, ["unexpected.txt"])
            app = cast("APP", SimpleNamespace(app_name="demo", effective_cli_argsf="revanced-cli"))
            with patch("src.apks.merge.subprocess.run") as editor:
                result = Downloader(config).download("latest", app)
            editor.assert_not_called()
            self.assertEqual(("demo.apk", "local://demo.apk"), result)
            self.assertTrue(original.is_file())

    def test_existing_split_merge_does_not_shadow_original_on_next_build(self) -> None:
        """Prepared output uses a different name from any local discovery candidate."""
        with TemporaryDirectory() as directory:
            config = _config(Path(directory))
            config.existing_downloaded_apks = ["demo"]
            original = config.temp_folder / "demo.apks"
            _write_zip(original, ["base.apk"])
            app = cast("APP", SimpleNamespace(app_name="demo", effective_cli_argsf="revanced-cli"))
            downloader = Downloader(config)
            with (
                patch("src.apks.merge.subprocess.run") as editor,
                patch("src.downloader.download.get_apk_version", return_value=None),
            ):
                result = downloader.download("latest", app)
                (config.temp_folder / result[0]).write_bytes(b"merged")
                self.assertEqual(result, downloader.download("latest", app))
            self.assertEqual(Path("prepared-apks/demo.apks-merged.apk"), Path(result[0]))
            self.assertEqual("local://demo.apks", result[1])
            self.assertEqual(2, editor.call_count)
            self.assertTrue(original.is_file())

    def test_missing_existing_apk_reports_expected_path(self) -> None:
        """A missing local input fails rather than falling back to an internet search."""
        with TemporaryDirectory() as directory:
            config = _config(Path(directory))
            config.existing_downloaded_apks = ["demo"]
            app = cast("APP", SimpleNamespace(app_name="demo"))
            with pytest.raises(DownloadError, match=r"Local APK not found: .*demo\.apk"):
                Downloader(config).download("latest", app)

    def test_convert_to_apk_keeps_real_apk_without_apkeditor(self: Self) -> None:
        """A proper APK should not be passed through APKEditor just because APKs are zip archives."""
        with TemporaryDirectory() as tmp_dir:
            config = _config(Path(tmp_dir))
            _write_zip(Path(tmp_dir, "youtube.apk"), ["AndroidManifest.xml", "resources.arsc"])

            with patch("src.apks.merge.subprocess.run") as subprocess_run:
                output_file = Downloader(config).convert_to_apk("youtube.apk")

        self.assertEqual("youtube.apk", output_file)
        subprocess_run.assert_not_called()

    def test_convert_to_apk_merges_xapk_archive_misnamed_as_apk(self: Self) -> None:
        """Uptodown can return split APK archives with `.apk` names, so content decides conversion."""
        with TemporaryDirectory() as tmp_dir:
            config = _config(Path(tmp_dir))
            app_archive = Path(tmp_dir, "youtube_music.apk")
            _write_zip(app_archive, ["base.apk", "split_config.arm64_v8a.apk"])

            with patch("src.apks.merge.subprocess.run") as subprocess_run:
                output_file = Downloader(config).convert_to_apk("youtube_music.apk")

            command = subprocess_run.call_args.args[0]
            self.assertTrue(app_archive.is_file())
        self.assertEqual(Path("prepared-apks/youtube_music.apk-merged.apk"), Path(output_file))
        self.assertIn(str(app_archive), command)
        self.assertIn(str(Path(tmp_dir) / output_file), command)

    def test_download_uses_apk_manifest_when_latest_source_does_not_resolve_version(self: Self) -> None:
        """A downloaded manifest is the final concrete-version fallback for opaque latest URLs."""
        with TemporaryDirectory() as tmp_dir:
            config = _config(Path(tmp_dir))
            app = cast(
                "APP",
                SimpleNamespace(
                    app_name="YOUTUBE",
                    app_version="latest",
                    resolved_version=None,
                    effective_cli_argsf="revanced-cli",
                ),
            )
            downloader = Downloader(config)

            with (
                patch.object(
                    downloader,
                    "latest_version",
                    return_value=("YOUTUBE.apk", "https://example/apk"),
                ),
                patch.object(downloader, "convert_to_apk", return_value="YOUTUBE.apk"),
                patch("src.downloader.download.get_apk_version", return_value="20.51.39") as apk_version,
            ):
                output_file, download_url = downloader.download("latest", app)

        self.assertEqual("YOUTUBE.apk", output_file)
        self.assertEqual("https://example/apk", download_url)
        self.assertEqual("latest", app.app_version)
        self.assertEqual("20.51.39", app.resolved_version)
        apk_version.assert_called_once_with(Path(tmp_dir) / "YOUTUBE.apk")

    def test_download_passes_morphe_apkm_to_patcher_without_apkeditor(self: Self) -> None:
        """Morphe can patch APKM inputs directly, so preserving them avoids corrupting split-bundle patch targets."""
        with TemporaryDirectory() as tmp_dir:
            config = _config(Path(tmp_dir))
            app = cast(
                "APP",
                # The downloader only needs the app name for logging and the effective profile for conversion policy.
                SimpleNamespace(app_name="PIKO_TWITTER", effective_cli_argsf="morphe-cli"),
            )
            downloader = Downloader(config)

            with (
                patch.object(
                    downloader,
                    "latest_version",
                    return_value=("PIKO_TWITTER.apkm", "https://example/apkm"),
                ),
                patch.object(downloader, "convert_to_apk") as convert_to_apk,
            ):
                output_file, download_url = downloader.download("latest", app)

        self.assertEqual("PIKO_TWITTER.apkm", output_file)
        self.assertEqual("https://example/apkm", download_url)
        convert_to_apk.assert_not_called()

    def test_download_keeps_non_morphe_bundle_merge_path(self: Self) -> None:
        """ReVanced-style profiles still need APKEditor conversion for bundle-shaped downloads."""
        with TemporaryDirectory() as tmp_dir:
            config = _config(Path(tmp_dir))
            app = cast(
                "APP",
                # The non-Morphe profile keeps the historical merge behavior even if the source suffix is APKM.
                SimpleNamespace(app_name="INSTAGRAM_REVANCED", effective_cli_argsf="revanced-cli"),
            )
            downloader = Downloader(config)

            with (
                patch.object(
                    downloader,
                    "latest_version",
                    return_value=("INSTAGRAM_REVANCED.apkm", "https://example/apkm"),
                ),
                patch.object(downloader, "convert_to_apk", return_value="INSTAGRAM_REVANCED.apk") as convert_to_apk,
            ):
                output_file, download_url = downloader.download("latest", app)

        self.assertEqual("INSTAGRAM_REVANCED.apk", output_file)
        self.assertEqual("https://example/apkm", download_url)
        convert_to_apk.assert_called_once_with("INSTAGRAM_REVANCED.apkm")
