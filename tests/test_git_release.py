"""Regression tests for choosing a release APK by ABI."""

# ruff: noqa: PT009

from types import SimpleNamespace
from typing import TYPE_CHECKING, Self, cast
from unittest import TestCase
from unittest.mock import MagicMock, patch

import pytest

from src.downloader.git_release import GitRelease
from src.exceptions import DownloadError
from src.githosts import HostKind, Release

if TYPE_CHECKING:
    from src.app import APP
    from src.config import BuilderConfig

BASE = "https://github.com/o/app/releases/download/v1"


class GitReleaseTests(TestCase):
    """Verify which release asset is downloaded."""

    def _selected(self: Self, names: list[str], target_abis: list[str] | None) -> str:
        """Return the asset name downloaded for the requested ABIs."""
        assets = tuple((name, f"{BASE}/{name}") for name in names)
        release = Release(HostKind.GITHUB, "github.com", "o/app", "v1", "", "https://github.com/o/app", "", assets)
        source = "https://github.com/o/app"
        app = cast("APP", SimpleNamespace(app_name="APP", download_source=source, target_abis=target_abis))
        downloader = GitRelease(cast("BuilderConfig", SimpleNamespace(dry_run=False)))
        with (
            patch("src.downloader.git_release.host_for", return_value=MagicMock(release=lambda: release)),
            patch("src.downloader.git_release.update_changelog"),
            patch.object(downloader, "_download_apk", return_value="APP.apk"),
        ):
            return downloader.latest_version(app)[1].removeprefix(f"{BASE}/")

    def test_requested_abi_selects_its_asset(self: Self) -> None:
        """Names decide the ABI, checksums are skipped, and universal covers a multi-ABI build."""
        names = [
            "app-arm64-v8a.apk.sha256",
            "app-armeabi-v7a.apk",
            "app-arm64-v8a.apk",
            "app-x86_64.apk",
            "app-x86.apk",
            "app-universal.apk",
        ]
        for abis, expected in (
            (None, "app-armeabi-v7a.apk"),
            (["arm64-v8a"], "app-arm64-v8a.apk"),
            (["x86"], "app-x86.apk"),
            (["x86_64"], "app-x86_64.apk"),
            (["arm64-v8a", "x86"], "app-universal.apk"),
        ):
            with self.subTest(abis=abis):
                self.assertEqual(expected, self._selected(names, abis))

    def test_unlabelled_asset_is_used_only_without_a_match(self: Self) -> None:
        """A plain name may hold any ABI, so it is left to the check after download."""
        names = ["app.apk", "app-arm64.apk"]
        self.assertEqual("app-arm64.apk", self._selected(names, ["arm64-v8a"]))
        self.assertEqual("app.apk", self._selected(names, ["x86"]))

    def test_only_mismatched_assets_fail(self: Self) -> None:
        """A release labelled for other ABIs names the ones that were requested."""
        with pytest.raises(DownloadError, match="requested ABIs arm64-v8a"):
            self._selected(["app-x86.apk"], ["arm64-v8a"])
