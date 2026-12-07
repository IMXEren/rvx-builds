"""Tests for inferring patcher profiles from selected bundle assets."""

# ruff: noqa: PT009, PT027

import os
from threading import Lock
from unittest import TestCase
from unittest.mock import Mock, patch

from environs import Env
from loguru import logger

from src.app import APP
from src.config import BuilderConfig
from src.exceptions import PatchingFailedError
from src.githosts.base import HostKind, Release
from src.parser import Parser
from src.patchers import DEFAULT_CLI_PROFILE, MORPHE_PROFILE, RESEAM_PROFILE, patcher_for
from src.patches import Patches

RELEASE_URL = "https://github.com/example/patches/releases/tag/v1"


class PatcherDetectionTests(TestCase):
    """Check backend, CLI and bundle selection together through the resource downloader."""

    def _app(self, **values: str) -> tuple[APP, BuilderConfig]:
        with patch.dict(os.environ, values, clear=True):
            config = BuilderConfig(Env())
            return APP("demo", "app.demo", config), config

    def test_exact_bundle_urls_determine_cli_profile_and_default_cli(self) -> None:
        """Each known format selects its own backend, including legacy ReVanced JAR bundles."""
        for filename, profile in (
            ("patches.rvp", DEFAULT_CLI_PROFILE),
            ("patches.jar", DEFAULT_CLI_PROFILE),
            ("patches.MPP", MORPHE_PROFILE),
            ("patches.reseam", RESEAM_PROFILE),
        ):
            with self.subTest(filename=filename):
                app, config = self._app(DEMO_PATCHES_DL=f"local://{filename}")
                backend = patcher_for(profile)
                with (
                    patch("src.app.host_for", return_value=None),
                    patch("src.downloader.download.Downloader.direct_download") as download,
                ):
                    app.download_patch_resources(config, {}, Lock(), {}, Lock())
                self.assertEqual(profile, app.effective_cli_argsf)
                self.assertEqual(backend.list_args, app.cli_lp_args)
                self.assertEqual(backend.patch_args, app.cli_p_args)
                self.assertEqual(backend.default_cli, download.call_args.args[0])
                self.assertEqual(filename, app.patch_bundles[0]["file_name"])

    def test_inline_options_are_not_logged_or_exported(self) -> None:
        """The raw options still affect the build hash without appearing in update metadata."""
        marker = "synthetic-inline-option-value"
        app, config = self._app(DEMO_VERSION="1.2", DEMO_OPTIONS_RAW=f"Demo: {{value: {marker}}}")
        other, _ = self._app(DEMO_VERSION="1.2", DEMO_OPTIONS_RAW="Demo: {value: changed}")
        lines: list[str] = []
        sink = logger.add(lines.append, level="DEBUG", format="{message}")
        try:
            patcher = Patches(config, app)
            patcher.get_app_configs(app)
        finally:
            logger.remove(sink)
        self.assertIn("Picked demo version 1.2 from env.", "".join(lines))
        self.assertNotIn(marker, "".join(lines))
        self.assertNotIn(marker, repr(vars(app)))
        self.assertNotIn("options_raw", app.for_dump())
        self.assertNotEqual(app.get_build_hash(), other.get_build_hash())

    def test_invalid_inline_yaml_does_not_print_its_contents(self) -> None:
        """YAML errors can include the original line, so don't propagate them verbatim."""
        marker = "synthetic-inline-option-value"
        app, config = self._app(DEMO_OPTIONS_RAW=f"Demo: {{value: {marker}")
        parser = Parser(Patches(config, app), config)
        with self.assertRaisesRegex(PatchingFailedError, "Invalid YAML patch options in DEMO_OPTIONS_RAW") as failure:
            parser.include_exclude_patch(app, [], {"universal_patch": []})
        self.assertNotIn(marker, str(failure.exception))

    def test_example_leaves_cli_source_to_inference(self) -> None:
        """Copying the stock env does not pin an unrelated patcher's CLI."""
        with patch.dict(os.environ, {"DEMO_PATCHES_DL": "local://demo.mpp"}, clear=True):
            env = Env()
            env.read_env(".env.example", override=True)
            config = BuilderConfig(env)
            app = APP("demo", "app.demo", config)
        with (
            patch("src.app.host_for", return_value=None),
            patch("src.downloader.download.Downloader.direct_download") as download,
        ):
            app.download_patch_resources(config, {}, Lock(), {}, Lock())
        self.assertEqual("", config.global_cli_dl)
        self.assertEqual(patcher_for(MORPHE_PROFILE).default_cli, download.call_args.args[0])

    def test_distinct_sources_resolving_to_one_bundle_are_rejected(self) -> None:
        """Bundle positions must refer to distinct resolved artifacts, not just distinct URLs."""
        url = f"{RELEASE_URL}/patches.rvp"
        app, config = self._app(DEMO_PATCHES_DL=f"{RELEASE_URL},{url}")
        host = Mock(release=Mock(return_value=_release(("patches.rvp", url))))
        with (
            patch("src.app.host_for", side_effect=lambda source, _: host if source == RELEASE_URL else None),
            patch("src.downloader.download.Downloader.direct_download"),
            patch("src.app.update_changelog"),
            self.assertRaisesRegex(PatchingFailedError, "Patch bundles 1 and 2 resolve to the same file"),
        ):
            app.download_patch_resources(config, {}, Lock(), {}, Lock())

    def test_release_prefers_rvp_over_legacy_jar_and_uses_asset_name(self) -> None:
        """ReVanced format priority is independent of API order and URL suffixes."""
        app, config = self._app(DEMO_PATCHES_DL=RELEASE_URL, DEMO_CLI_DL="local://cli.jar")
        release = _release(("patches.jar", f"{RELEASE_URL}/legacy"), ("patches.rvp", f"{RELEASE_URL}/current"))
        with (
            patch("src.app.host_for", return_value=Mock(release=Mock(return_value=release))),
            patch("src.app.update_changelog"),
            patch("src.downloader.download.Downloader.direct_download") as download,
        ):
            app.download_patch_resources(config, {}, Lock(), {}, Lock())
        url, filename = download.call_args.args
        self.assertEqual(f"{RELEASE_URL}/current", url)
        self.assertTrue(filename.endswith(".rvp"))
        self.assertEqual("v1", app.patch_bundles[0]["version"])

    def test_explicit_app_profile_filters_release_and_beats_global_profile(self) -> None:
        """A release can advertise different backends when the app specifies which one to use."""
        app, config = self._app(
            DEMO_PATCHES_DL=RELEASE_URL,
            DEMO_CLI_DL="local://cli.jar",
            DEMO_CLI_ARGSF=MORPHE_PROFILE,
            GLOBAL_CLI_ARGSF=DEFAULT_CLI_PROFILE,
            DEMO_CLI_PARGS="EXTRA_FLAGS=--example",
        )
        release = _release(("patches.rvp", f"{RELEASE_URL}/patches.rvp"), ("patches.mpp", f"{RELEASE_URL}/patches.mpp"))
        with (
            patch("src.app.host_for", return_value=Mock(release=Mock(return_value=release))),
            patch("src.app.update_changelog"),
            patch("src.downloader.download.Downloader.direct_download") as download,
        ):
            app.download_patch_resources(config, {}, Lock(), {}, Lock())
        self.assertEqual(MORPHE_PROFILE, app.effective_cli_argsf)
        self.assertEqual(["--example"], app.cli_p_args["EXTRA_FLAGS"])
        self.assertEqual(f"{RELEASE_URL}/patches.mpp", download.call_args.args[0])

    def test_explicit_profile_rejects_incompatible_direct_and_local_bundles(self) -> None:
        """Explicit flags cannot make an identified bundle belong to another backend."""
        for source in ("local://patches.reseam", "https://example.test/patches.reseam"):
            with self.subTest(source=source):
                app, config = self._app(
                    DEMO_CLI_ARGSF=MORPHE_PROFILE,
                    DEMO_PATCHES_DL=source,
                    DEMO_CLI_DL="local://cli.jar",
                )
                with (
                    patch("src.app.host_for", return_value=None),
                    patch("src.downloader.download.Downloader.direct_download"),
                    self.assertRaisesRegex(PatchingFailedError, "selected morphe-cli.*requires reseam-cli"),
                ):
                    app.download_patch_resources(config, {}, Lock(), {}, Lock())

    def test_explicit_profile_accepts_opaque_bundle(self) -> None:
        """A profile remains useful when an endpoint does not expose the filename."""
        app, config = self._app(
            DEMO_CLI_ARGSF=" Morphe-CLI ",
            DEMO_PATCHES_DL="local://opaque",
            DEMO_CLI_DL="local://cli.jar",
        )
        app.download_patch_resources(config, {}, Lock(), {}, Lock())
        self.assertEqual(MORPHE_PROFILE, app.effective_cli_argsf)

    def test_unknown_profile_fails_at_configuration(self) -> None:
        """Reject a misspelling before it can filter the release assets."""
        with self.assertRaisesRegex(PatchingFailedError, "Unknown CLI_ARGSF profile 'morphee-cli'"):
            self._app(DEMO_CLI_ARGSF="morphee-cli")

    def test_ambiguous_release_fails_before_downloading_an_asset(self) -> None:
        """An automatic profile never chooses a random backend from a mixed release."""
        app, config = self._app(DEMO_PATCHES_DL=RELEASE_URL)
        release = _release(("patches.mpp", f"{RELEASE_URL}/patches.mpp"), ("patches.reseam", f"{RELEASE_URL}/reseam"))
        with (
            patch("src.app.host_for", return_value=Mock(release=Mock(return_value=release))),
            patch("src.downloader.download.Downloader.direct_download") as download,
            self.assertRaisesRegex(PatchingFailedError, "Set CLI_ARGSF"),
        ):
            app.download_patch_resources(config, {}, Lock(), {}, Lock())
        download.assert_not_called()

    def test_bundle_list_cannot_infer_multiple_backends(self) -> None:
        """Multiple bundle URLs must agree on the automatic profile."""
        app, config = self._app(DEMO_PATCHES_DL="local://patches.mpp,local://patches.reseam")
        with self.assertRaisesRegex(PatchingFailedError, "different backends"):
            app.download_patch_resources(config, {}, Lock(), {}, Lock())


def _release(*assets: tuple[str, str]) -> Release:
    return Release(HostKind.GITHUB, "github.com", "example/patches", "v1", "", RELEASE_URL, "", assets)
