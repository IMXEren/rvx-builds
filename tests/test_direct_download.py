"""Tests for direct binary resource downloads."""

# Direct download headers are part of the integration contract with binary bundle endpoints.
# unittest keeps this test consistent with the existing test suite dependencies.
# ruff: noqa: PT009

import os
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from typing import Self, cast
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile

import pytest
from environs import Env

from src.apks.artifacts import ApkDownloadCache
from src.apks.repack import get_apk_version
from src.app import APP
from src.config import BuilderConfig
from src.downloader.download import Downloader
from src.exceptions import DownloadError, VersionNotFoundError


class _BinaryResponse:
    """Small response double that behaves like a successful streaming binary response."""

    status_code = 200
    text = ""
    url = "https://example.test/file"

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
    (temp_folder / "apkeditor.jar").write_bytes(b"editor")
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


def _apk_bytes(manifest: bytes) -> bytes:
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        archive.writestr("AndroidManifest.xml", manifest)
    return output.getvalue()


def _write_editor_output(command: list[str], **_kwargs: object) -> None:
    _write_zip(Path(command[command.index("-o") + 1]), ["AndroidManifest.xml"])


class DirectDownloadTests(TestCase):
    """Verify generic direct downloads handle patch bundle endpoints explicitly."""

    def test_apk_version_can_be_read_from_inner_split_bundle_apk(self: Self) -> None:
        """Version discovery should inspect a bundled base APK when the outer archive has no manifest."""
        with TemporaryDirectory() as tmp_dir:
            bundle_path = Path(tmp_dir) / "youtube.apkm"
            with ZipFile(bundle_path, "w") as bundle:
                bundle.writestr("split_config.en.apk", b"language-split")
                bundle.writestr("base.apk", b"inner-apk")

            with patch(
                "src.apks.repack.APK",
                return_value=SimpleNamespace(version_name="20.51.39", get_android_manifest_xml=dict),
            ) as apk_parser:
                version = get_apk_version(bundle_path)

        self.assertEqual("20.51.39", version)
        apk_parser.assert_called_once_with(b"inner-apk", raw=True)

    def test_package_named_base_takes_precedence_over_split_version(self) -> None:
        """A config split cannot supply the version when the base uses a package filename."""
        with TemporaryDirectory() as directory:
            path = Path(directory) / "demo.xapk"
            with ZipFile(path, "w") as bundle:
                bundle.writestr("split_config.en.apk", b"language")
                bundle.writestr("app.demo.apk", b"base")
            language = SimpleNamespace(version_name="old", get_android_manifest_xml=lambda: {"split": "config.en"})
            base = SimpleNamespace(version_name="actual", get_android_manifest_xml=dict)
            with patch("src.apks.repack.APK", side_effect=[language, base]):
                self.assertEqual("actual", get_apk_version(path))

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
                target_abis=None,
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
                target_abis=None,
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

    def test_equal_size_and_missing_or_weak_validators_never_reuse_stale_apk(self) -> None:
        """A mutable direct URL can replace an APK with a payload of the same length."""
        with TemporaryDirectory() as directory:
            root = Path(directory)
            downloader = Downloader(_config(root))
            app = cast(
                "APP",
                SimpleNamespace(
                    app_name="demo",
                    app_version="latest",
                    effective_cli_argsf="reseam-cli",
                    target_abis=None,
                    download_dl="https://example.test/demo.apk",
                ),
            )
            before, after = _apk_bytes(b"first"), _apk_bytes(b"other")
            for etag in (None, 'W/"unchanged"'):
                first, second = _BinaryResponse(before), _BinaryResponse(after)
                for response in (first, second):
                    if etag:
                        response.headers["etag"] = etag
                    else:
                        response.headers.clear()
                with (
                    patch("src.downloader.download.session.get", side_effect=[first, second]),
                    patch("src.downloader.download.get_apk_version", side_effect=["1.0", "2.0"]),
                ):
                    first_path = root / downloader.download_direct_apk(app)
                    second_path = root / downloader.download_direct_apk(app)
                self.assertNotEqual(first_path, second_path)
                self.assertEqual((before, after), (first_path.read_bytes(), second_path.read_bytes()))
                self.assertEqual("2.0", app.resolved_version)

    def test_strong_validator_reuses_only_the_same_http_representation(self) -> None:
        """A new ETag at the same URL selects distinct bytes even when their lengths match."""
        before, after = _apk_bytes(b"data1"), _apk_bytes(b"data2")
        first, repeated, changed = (_BinaryResponse(body) for body in (before, before, after))
        first.headers["etag"] = repeated.headers["etag"] = '"first"'
        changed.headers["etag"] = '"second"'
        with TemporaryDirectory() as directory:
            root = Path(directory)
            downloader = Downloader(_config(root))
            app = cast(
                "APP",
                SimpleNamespace(
                    app_name="demo",
                    app_version="latest",
                    effective_cli_argsf="reseam-cli",
                    target_abis=None,
                    download_dl="https://example.test/demo.apk",
                ),
            )
            with (
                patch("src.downloader.download.session.get", side_effect=[first, repeated, changed]),
                patch("src.downloader.download.get_apk_version", return_value=None),
                patch.object(repeated, "iter_content", wraps=repeated.iter_content) as body,
            ):
                initial_path = downloader.download_direct_apk(app)
                self.assertEqual(initial_path, downloader.download_direct_apk(app))
                changed_path = downloader.download_direct_apk(app)
            body.assert_not_called()
            self.assertNotEqual(initial_path, changed_path)
            self.assertEqual(before, (root / initial_path).read_bytes())
            self.assertEqual(after, (root / changed_path).read_bytes())

    def test_incomplete_apk_is_not_published_under_its_validator(self) -> None:
        """Even with an ETag, a short response must leave no reusable raw artifact."""
        with TemporaryDirectory() as directory:
            root = Path(directory)
            config = _config(root)
            app = cast(
                "APP",
                SimpleNamespace(
                    app_name="demo",
                    app_version="latest",
                    effective_cli_argsf="reseam-cli",
                    target_abis=None,
                    download_dl="https://example.test/demo.apk",
                ),
            )
            response = _BinaryResponse(b"short")
            response.headers.update({"content-length": "12", "etag": '"release"'})
            with (
                patch("src.downloader.download.session.get", return_value=response),
                pytest.raises(DownloadError, match="Incomplete APK download"),
            ):
                Downloader(config).download_direct_apk(app)
            self.assertTrue(response.closed)
            self.assertFalse(any(path.is_file() for path in (root / "raw-apks").rglob("*")))

    def test_pinned_source_version_must_match_manifest_not_listing(self) -> None:
        """Declared metadata cannot let a pinned APK with a different version reach preparation."""
        with TemporaryDirectory() as directory:
            root = Path(directory)
            _write_zip(root / "demo.apks", ["base.apk"])
            downloader = Downloader(_config(root))
            app = cast("APP", SimpleNamespace(app_name="demo", target_abis=None, effective_cli_argsf="reseam-cli"))

            def source(target: APP, version: str) -> tuple[str, str]:
                target.resolved_version = version
                return "demo.apks", "https://example.test/demo.apks"

            with (
                patch.object(downloader, "specific_version", side_effect=source),
                patch("src.downloader.download.get_apk_version", return_value="2.0"),
                patch("src.downloader.download.repack_apks") as repack,
                pytest.raises(VersionNotFoundError, match=r"version 2\.0, but 1\.0"),
            ):
                downloader.download("1.0", app)
            repack.assert_not_called()
            self.assertFalse((root / "prepared-apks").exists())

    def test_input_abi_validation_and_repack_share_the_requested_target(self: Self) -> None:
        """Read ABI from native entries, then preserve the requested split despite the device spec."""
        with TemporaryDirectory() as directory:
            root = Path(directory)
            config = _config(root)
            config.repack_split_apks = True
            config.existing_downloaded_apks = ["demo"]
            config.device_spec.write_text('{"screenDensity":480,"supportedAbis":["armeabi-v7a"]}', encoding="utf-8")
            app = cast(
                "APP",
                SimpleNamespace(app_name="demo", target_abis=["arm64-v8a"], effective_cli_argsf="reseam-cli"),
            )
            base = root / "base.apk"
            _write_zip(base, ["AndroidManifest.xml"])
            split = root / "demo.apks"
            v7 = root / "split_config.armeabi_v7a.apk"
            v8 = root / "split_config.arm64_v8a.apk"
            _write_zip(v7, ["lib/armeabi-v7a/libsample.so"])
            _write_zip(v8, ["lib/arm64-v8a/libsample.so"])
            with ZipFile(split, "w") as bundle:
                for part in (base, v7):
                    bundle.write(part, part.name)
            downloader = Downloader(config)
            with pytest.raises(VersionNotFoundError, match=r"armeabi-v7a.*arm64-v8a"):
                downloader.download("latest", app)
            self.assertFalse((root / "prepared-apks").exists())

            with ZipFile(split, "a") as bundle:
                bundle.write(v8, v8.name)
            prepared, _ = downloader.download("latest", app)
            with ZipFile(root / prepared) as bundle:
                self.assertEqual({base.name, v8.name}, set(bundle.namelist()))

    def test_repack_reuses_only_matching_input_bytes_and_filters(self) -> None:
        """A normalized device spec hits, but a new ABI or same-sized changed input misses."""
        with TemporaryDirectory() as directory:
            root = Path(directory)
            config = _config(root)
            config.repack_split_apks = True
            config.existing_downloaded_apks = ["demo"]
            split = root / "demo.apks"
            _write_zip(split, ["base.apk", "split_config.arm64_v8a.apk", "split_config.x86.apk"])
            with ZipFile(split, "a") as archive:
                archive.comment = b"initial"
            config.device_spec.write_text('{"screenDensity":470,"supportedAbis":["arm64-v8a"]}', encoding="utf-8")
            app = cast("APP", SimpleNamespace(app_name="demo", target_abis=None, effective_cli_argsf="reseam-cli"))
            from src.apks.repack import repack_apks  # noqa: PLC0415

            with patch("src.downloader.download.repack_apks", wraps=repack_apks) as repack:
                initial, _ = Downloader(config).download("latest", app)
                config.device_spec.write_text('{"supportedAbis":["arm64-v8a"],"screenDensity":480}', encoding="utf-8")
                self.assertEqual(initial, Downloader(config).download("latest", app)[0])
                config.device_spec.write_text('{"supportedAbis":["x86"],"screenDensity":480}', encoding="utf-8")
                x86, _ = Downloader(config).download("latest", app)
                self.assertNotEqual(initial, x86)
                with ZipFile(root / x86) as prepared:
                    self.assertEqual(["base.apk", "split_config.x86.apk"], prepared.namelist())
                with ZipFile(split, "a") as archive:
                    archive.comment = b"changed"
                changed, _ = Downloader(config).download("latest", app)
                self.assertNotEqual(x86, changed)
                config.disable_caching = True
                self.assertEqual(changed, Downloader(config).download("latest", app)[0])
            self.assertEqual(4, repack.call_count)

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
                app.download_apk_for_patching(config, ApkDownloadCache())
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
                app.download_apk_for_patching(config, ApkDownloadCache())
            self.assertEqual("demo.apk.apks", Path(app.download_file_name).name)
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
                    app = cast("APP", SimpleNamespace(app_name="demo", target_abis=None, effective_cli_argsf=backend))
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
                    self.assertEqual("demo.zip.apk", Path(name).name)
                    self.assertEqual(payload, (root / name).read_bytes())
                    self.assertEqual(payload, original.read_bytes())

    def test_existing_invalid_apk_is_not_renamed_by_apkeditor(self) -> None:
        """A local APK without a manifest or nested APKs is not a split archive."""
        with TemporaryDirectory() as directory:
            config = _config(Path(directory))
            config.existing_downloaded_apks = ["demo"]
            original = config.temp_folder / "demo.apk"
            _write_zip(original, ["unexpected.txt"])
            app = cast("APP", SimpleNamespace(app_name="demo", target_abis=None, effective_cli_argsf="revanced-cli"))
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
            app = cast("APP", SimpleNamespace(app_name="demo", target_abis=None, effective_cli_argsf="revanced-cli"))
            downloader = Downloader(config)
            with (
                patch("src.apks.merge.subprocess.run", side_effect=_write_editor_output) as editor,
                patch("src.downloader.download.get_apk_version", return_value=None),
            ):
                result = downloader.download("latest", app)
                self.assertEqual(result, downloader.download("latest", app))
            self.assertEqual("demo.apks-merged.apk", Path(result[0]).name)
            self.assertEqual("local://demo.apks", result[1])
            editor.assert_called_once()
            self.assertTrue(original.is_file())
            (config.temp_folder / config.apk_editor).write_bytes(b"different editor")
            with patch("src.apks.merge.subprocess.run", side_effect=_write_editor_output) as new_editor:
                self.assertNotEqual(result[0], downloader.download("latest", app)[0])
            new_editor.assert_called_once()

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

            with patch("src.apks.merge.subprocess.run", side_effect=_write_editor_output) as subprocess_run:
                output_file = Downloader(config).convert_to_apk("youtube_music.apk")

            command = subprocess_run.call_args.args[0]
            self.assertTrue(app_archive.is_file())
        self.assertEqual("youtube_music.apk-merged.apk", Path(output_file).name)
        self.assertIn(str(app_archive), command)
        self.assertEqual(Path(output_file).name, Path(command[command.index("-o") + 1]).name)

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
                    target_abis=None,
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
                SimpleNamespace(app_name="PIKO_TWITTER", target_abis=None, effective_cli_argsf="morphe-cli"),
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
                SimpleNamespace(app_name="INSTAGRAM_REVANCED", target_abis=None, effective_cli_argsf="revanced-cli"),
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
