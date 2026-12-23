"""Regression tests for builder cache policy."""

# Cache policy bugs can silently reuse stale artifacts, so these tests exercise the public resource path.
# ruff: noqa: PT009

import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock
from types import SimpleNamespace
from typing import TYPE_CHECKING, Self, cast
from unittest import TestCase
from unittest.mock import Mock, patch

from environs import Env

from src._bundle_selector import PatchBase
from src.apks.artifacts import ApkDownloadCache, CachedApk
from src.apks.variant_sorter import Arch
from src.apks.version_fallback import VersionFallback
from src.app import APP, ResourceCache, ResourceKey
from src.config import BuilderConfig
from src.patchers import DEFAULT_CLI_PROFILE, BundleAssetFilter, patcher_for
from src.patches import Patches

if TYPE_CHECKING:
    from src.downloader.download import Downloader


class AppVersionStateTests(TestCase):
    """Verify requested and resolved app versions remain separate."""

    def test_legacy_patch_lists_use_app_base_with_warning(self: Self) -> None:
        """Old variables use the same app-only base as explicit selections."""
        config = Mock()
        config.temp_folder = Path("apks")
        config.global_patches_dl = "https://example.test/patches"
        config.global_cli_argsf = "revanced-cli"
        config.global_cli_lpargs = ""
        config.global_cli_pargs = ""
        values = {
            "SAMPLE_INCLUDE_PATCH": "universal-patch",
            "SAMPLE_EXCLUDE_PATCH": "2:disabled-patch",
        }
        config.env.str.side_effect = lambda key, default=None: values.get(key, default)
        config.env.list.side_effect = lambda _key, default=None: default
        config.env.bool.side_effect = lambda _key, default=None: default

        with patch("src.app.logger.warning") as warning:
            app = APP("sample", "com.example", cast("BuilderConfig", config))

        self.assertIs(PatchBase.APP, app.selection_base)
        self.assertEqual([(True, "universal-patch"), (False, "2:disabled-patch")], app.selection_overrides)
        warning.assert_called_once_with(
            "SAMPLE_INCLUDE_PATCH and SAMPLE_EXCLUDE_PATCH are deprecated. Use SAMPLE_PATCH_SELECTION.",
        )

        values["SAMPLE_INCLUDE_PATCH"] = ""
        values["SAMPLE_EXCLUDE_PATCH"] = ""
        with patch("src.app.logger.warning") as warning:
            app = APP("sample", "com.example", cast("BuilderConfig", config))
        self.assertIs(PatchBase.APP, app.selection_base)
        self.assertEqual([], app.selection_overrides)
        warning.assert_called_once()

        values["SAMPLE_PATCH_SELECTION"] = "NONE,+other-patch"
        with patch("src.app.logger.warning") as warning:
            app = APP("sample", "com.example", cast("BuilderConfig", config))
        self.assertIs(PatchBase.NONE, app.selection_base)
        self.assertEqual([(True, "other-patch")], app.selection_overrides)
        warning.assert_called_once()

        values.pop("SAMPLE_INCLUDE_PATCH")
        values.pop("SAMPLE_EXCLUDE_PATCH")
        values["SAMPLE_PATCH_SELECTION"] = "APP,+universal-patch"
        with patch("src.app.logger.warning") as warning:
            app = APP("sample", "com.example", cast("BuilderConfig", config))
        self.assertIs(PatchBase.APP, app.selection_base)
        self.assertEqual([(True, "universal-patch")], app.selection_overrides)
        warning.assert_not_called()

    def test_explicit_latest_skips_compatible_version_fallback(self) -> None:
        """An unset selector tries compatible versions, while latest delegates to the mirror."""
        env = {"DEMO_DL_SOURCE": "https://example.test/demo", "DISABLE_CACHING": "true"}
        for configured, expected in (("", "2.0"), (" Latest ", "latest"), ("1.0", "1.0")):
            with self.subTest(configured=configured), patch.dict(os.environ, env | {"DEMO_VERSION": configured}):
                config = BuilderConfig(Env())
                app = APP("demo", "app.demo", config)
                app.compatible_versions = {"1.0", "2.0"}
                patcher = Patches.__new__(Patches)
                with patch.object(patcher, "get", return_value=([], "1.0")):
                    patcher.get_app_configs(app)
                downloader = Mock()
                downloader.download.return_value = ("demo.apk", "https://example.test/demo.apk")
                with patch("src.downloader.factory.DownloaderFactory.create_downloader", return_value=downloader):
                    app.download_apk_for_patching(config, ApkDownloadCache())
                downloader.download.assert_called_once_with(expected, app)
                self.assertEqual(bool(configured), app.experiment)

    def test_version_fallback_resolves_candidate_without_overwriting_latest_selector(self: Self) -> None:
        """A successful fallback candidate is concrete download state, not a replacement request selector."""
        app = cast(
            "APP",
            SimpleNamespace(app_name="YOUTUBE", app_version="latest", resolved_version=None, target_abis=None),
        )
        downloader = cast(
            "Downloader",
            SimpleNamespace(download=Mock(return_value=("YOUTUBE.apk", "https://example.test/YOUTUBE.apk"))),
        )

        result = VersionFallback.run(app, downloader, ["20.51.39"])

        self.assertEqual(("YOUTUBE.apk", "https://example.test/YOUTUBE.apk"), result)
        self.assertEqual("latest", app.app_version)
        self.assertEqual("20.51.39", app.resolved_version)

    def test_version_fallback_prefers_code_and_preserves_requested_version(self: Self) -> None:
        """Download order uses codes even when version names disagree."""
        app = cast(
            "APP",
            SimpleNamespace(
                app_name="twitter",
                app_version="12.41.0-prod.01",
                resolved_version=None,
                # The x86 code would win across all archs, but only the built arm64 codes rank versions.
                compatible_version_codes={
                    "12.41.0-prod.01": {"arm64-v8a": {501}, "x86": {1}},
                    "12.43.0-prod.01": {"arm64-v8a": {401}, "x86": {999}},
                },
                archs_to_build=["arm64-v8a"],
            ),
        )
        download = Mock(return_value=("twitter.apkm", "https://example.test"))
        downloader = cast("Downloader", SimpleNamespace(download=download))

        VersionFallback.run(app, downloader, ["12.43.0-prod.01", "12.41.0-prod.01"])

        download.assert_called_once_with("12.41.0-prod.01", app)
        self.assertEqual("12.41.0-prod.01", app.resolved_version)
        self.assertEqual("12.41.0-prod.01", app.app_version)

    def test_direct_url_uses_downloaded_manifest_to_resolve_latest_selector(self: Self) -> None:
        """Direct APK URLs should get the same manifest fallback as source-backed downloads."""
        app = APP.__new__(APP)
        app.app_name = "YOUTUBE"
        app.app_version = "latest"
        app.resolved_version = None
        app.download_dl = "https://example.test/YOUTUBE.apk"
        app.target_abis = None
        app.effective_cli_argsf = "revanced-cli"
        config = cast(
            "BuilderConfig",
            SimpleNamespace(temp_folder=Path("apks"), dry_run=False, repack_split_apks=False, disable_caching=True),
        )

        with (
            patch("src.downloader.download.Downloader._download_apk", return_value="YOUTUBE.apk"),
            patch("src.downloader.download.Downloader.convert_to_apk", return_value="YOUTUBE.apk"),
            patch("src.downloader.download.get_apk_version", return_value="20.51.39") as apk_version,
        ):
            app.download_apk_for_patching(config, ApkDownloadCache())

        self.assertEqual("latest", app.app_version)
        self.assertEqual("20.51.39", app.resolved_version)
        apk_version.assert_called_once_with(Path("apks/YOUTUBE.apk"))


def _apk_cache_config() -> BuilderConfig:
    return cast(
        "BuilderConfig",
        SimpleNamespace(disable_caching=False, dry_run=False, existing_downloaded_apks=[], repack_split_apks=False),
    )


class AppCachingTests(TestCase):
    """Verify DISABLE_CACHING prevents shared cache reads and writes."""

    def test_app_selection_changes_build_hash(self: Self) -> None:
        """Different base clauses must produce different build identities."""
        hashes = []
        for selection in ("DEFAULT,+universal-patch", "APP,+universal-patch"):
            app = APP.__new__(APP)
            app.app_version = "1.0"
            app.resolved_version = None
            app.patch_selection = selection
            with patch.object(APP, "compute_pb_norm_hashes", return_value=["hash-a"]):
                hashes.append(app.get_build_hash())

        self.assertNotEqual(hashes[0], hashes[1])

    def test_build_hash_preserves_bundle_order(self: Self) -> None:
        """Bundle positions must affect the build identity for scoped patch selection."""
        hashes = []
        for bundle_hashes in (["hash-a", "hash-b"], ["hash-b", "hash-a"]):
            app = APP.__new__(APP)
            app.app_version = "1.0"
            app.resolved_version = None
            app.patch_selection = "DEFAULT,-2:some-patch"
            with patch.object(APP, "compute_pb_norm_hashes", return_value=bundle_hashes):
                hashes.append(app.get_build_hash())

        self.assertNotEqual(hashes[0], hashes[1])

    def test_cli_temp_path_includes_patch_source_and_app_name(self: Self) -> None:
        """CLI temp directories should identify the patch source so parallel patch families stay isolated."""
        app = APP.__new__(APP)
        # The temp-path helper only needs these fields and should not require full app initialization.
        app.app_name = "YOUTUBE_MORPHE"
        app.effective_cli_argsf = "morphe-cli"
        app.patches_dl_list = ["https://github.com/MorpheApp/morphe-patches/releases/latest-prerelease"]
        config = cast(
            "BuilderConfig",
            SimpleNamespace(cli_temp_folder_name="patch-source-temporary-files", temp_folder=Path("apks")),
        )

        path = app.get_cli_temporary_files_path(config)

        self.assertEqual(
            str(Path("apks", "patch-source-temporary-files", "morpheapp.morphe.patches.youtube_morphe")),
            path,
        )

    def test_apk_cache_restores_resolved_version_for_latest_selector(self: Self) -> None:
        """A cached latest download must carry the concrete version discovered by the original source request."""
        app = APP.__new__(APP)
        app.app_name = "YOUTUBE"
        app.app_version = "latest"
        app.resolved_version = None
        app.download_dl = ""
        app.download_source = "https://example.test/youtube"
        app.effective_cli_argsf = "revanced-cli"
        app.package_name = "com.google.android.youtube"
        app.__dict__["_env_version_set"] = True
        app.compatible_versions = set()
        app.archs_to_build = ["arm64-v8a"]
        app.target_abis = ["arm64-v8a"]
        app.compatible_version_codes = {}
        config = _apk_cache_config()
        cached = CachedApk("YOUTUBE.apk", "https://example.test/YOUTUBE.apk", "20.51.39")
        cache = ApkDownloadCache({app.get_download_cache_key(config): cached})

        app.download_apk_for_patching(config, cache)

        self.assertEqual("latest", app.app_version)
        self.assertEqual("20.51.39", app.resolved_version)
        self.assertEqual("YOUTUBE.apk", app.download_file_name)

    def test_apk_cache_separates_different_split_policies(self: Self) -> None:
        """Merged APKs cannot mask split inputs, and equal policies share a cache key."""
        app = APP.__new__(APP)
        app.app_name = "YOUTUBE"
        app.app_version = "latest"
        app.download_dl = ""
        app.download_source = "https://example.test/youtube"
        app.__dict__["_env_version_set"] = True
        app.effective_cli_argsf = "revanced-cli"
        app.package_name = "com.google.android.youtube"
        app.compatible_versions = set()
        app.archs_to_build = ["arm64-v8a"]
        app.target_abis = ["arm64-v8a"]
        app.compatible_version_codes = {}
        config = _apk_cache_config()
        merged_key = app.get_download_cache_key(config)
        cache = ApkDownloadCache({merged_key: CachedApk("YOUTUBE.apk", "https://example.test/YOUTUBE.apk", "20.51.39")})

        app.effective_cli_argsf = "morphe-cli"
        morphe_key = app.get_download_cache_key(config)
        downloader = Mock()
        downloader.download.return_value = ("YOUTUBE.apkm", "https://example.test/YOUTUBE.apkm")
        with patch("src.downloader.factory.DownloaderFactory.create_downloader", return_value=downloader):
            app.download_apk_for_patching(config, cache)
        self.assertEqual("YOUTUBE.apkm", app.download_file_name)
        self.assertEqual({merged_key, morphe_key}, set(cache.entries))

        app.effective_cli_argsf = "reseam-cli"
        self.assertNotIn(app.get_download_cache_key(config), cache.entries)
        with patch.object(type(patcher_for("reseam-cli")), "split_inputs", morphe_key.split_inputs):
            self.assertEqual(morphe_key, app.get_download_cache_key(config))

    def test_apk_cache_isolates_requested_variant_and_fallback_candidates(self) -> None:
        """Matching source and version alone cannot identify an APK build."""
        app = APP.__new__(APP)
        app.app_version = "1.0"
        app.download_source = "https://example.test/app"
        app.package_name = "example.app"
        app.effective_cli_argsf = "reseam-cli"
        app.compatible_version_codes = {"1.0": {Arch.ARM64_V8A: {10}, Arch.X86: {20}}}
        app.archs_to_build = ["x86", "x86_64"]
        config = _apk_cache_config()
        app.target_abis = None
        original = app.get_download_cache_key(config)
        app.target_abis = ["x86", "x86_64"]
        self.assertNotEqual(original, app.get_download_cache_key(config))
        app.archs_to_build = ["x86"]
        explicit = app.get_download_cache_key(config)
        self.assertNotEqual(original, explicit)
        self.assertNotEqual(explicit, app.get_download_cache_key(config, candidates=("1.0", "0.9")))
        app.package_name = "example.different"
        self.assertNotEqual(explicit, app.get_download_cache_key(config))

    def test_resource_cache_separates_filters_and_reuses_equal_requests(self: Self) -> None:
        """Apps sharing a release can require different assets without duplicate fetches."""
        config = cast(
            "BuilderConfig",
            SimpleNamespace(disable_caching=False, max_resource_workers=2, temp_folder=Path("apks")),
        )
        url = "https://example.test/org/repo/releases/latest"
        apps = []
        for profile in ("revanced-cli", "reseam-cli", "revanced-cli"):
            app = APP.__new__(APP)
            app.effective_cli_argsf = profile
            app._cli_profile_override = profile  # noqa: SLF001
            app.cli_dl = url
            app.patches_dl_list = [url]
            app.patch_bundles = []
            app.resource = {}
            apps.append(app)
        cache: ResourceCache = {}
        locks: dict[ResourceKey, Lock] = {}
        cache_lock, locks_lock = Lock(), Lock()

        def download(_url: str, _config: BuilderConfig, asset_filter: str | BundleAssetFilter) -> tuple[str, str]:
            return "v1", str(asset_filter)

        with patch.object(APP, "download", side_effect=download) as get, ThreadPoolExecutor() as workers:
            futures = [
                workers.submit(app.download_patch_resources, config, cache, cache_lock, locks, locks_lock)
                for app in apps
            ]
            for future in futures:
                future.result()
        self.assertEqual(4, get.call_count)
        self.assertEqual(apps[0].resource, apps[2].resource)
        self.assertNotEqual(apps[0].resource["cli"], apps[1].resource["cli"])
        self.assertNotEqual(apps[0].resource["patches"], apps[1].resource["patches"])

    def test_disabled_resource_cache_downloads_and_leaves_shared_cache_unchanged(self: Self) -> None:
        """Disabled cache mode should resolve resources freshly without mutating shared cache state."""
        app = APP.__new__(APP)
        # The public resource downloader only needs these initialized fields for this cache-policy path.
        app.cli_dl = "https://example.test/resource.jar"
        app.effective_cli_argsf = DEFAULT_CLI_PROFILE
        app._cli_profile_override = DEFAULT_CLI_PROFILE  # noqa: SLF001
        app.patches_dl_list = []
        app.patch_bundles = []
        app.resource = {}
        config = cast(
            "BuilderConfig",
            SimpleNamespace(disable_caching=True, max_resource_workers=1),
        )
        cached_resources: ResourceCache = {("https://example.test/resource.jar", ".*jar"): ("cached-tag", "cached.jar")}

        with patch("src.app.APP.download", return_value=("v1.0.0", "resource.jar")) as download:
            app.download_patch_resources(config, cached_resources, Lock(), {}, Lock())

        download.assert_called_once_with("https://example.test/resource.jar", config, ".*jar")
        expected_cache = {("https://example.test/resource.jar", ".*jar"): ("cached-tag", "cached.jar")}
        self.assertEqual(expected_cache, cached_resources)
        self.assertEqual({"file_name": "resource.jar", "version": "v1.0.0"}, app.resource["cli"])
