"""Regression tests for APKPure's client API download path."""

# ruff: noqa: PT009, PT027

from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, Self, cast
from unittest import TestCase
from unittest.mock import patch

from src.downloader.apkpure import ApkPure
from src.exceptions import VersionNotFoundError

if TYPE_CHECKING:
    from src.app import APP
    from src.config import BuilderConfig


def _build(name: str, code: int, kind: str) -> dict[str, Any]:
    """Build one version list entry with its signed file URL."""
    return {"version_name": name, "version_code": str(code), "asset": {"type": kind, "url": f"https://f/{code}/{kind}"}}


BUILDS = [
    _build("2.0", 21, "XAPK"),
    _build("2.0", 20, "APK"),
    _build("1.0", 11, "XAPK"),
    _build("1.0", 10, "XAPK"),
]


def _app(codes: dict[str, Any] | None = None) -> APP:
    """Build the APP fields the APKPure downloader reads."""
    return cast(
        "APP",
        SimpleNamespace(
            app_name="EXAMPLE",
            package_name="com.example.app",
            download_source="https://apkpure.net/-/com.example.app",
            archs_to_build=["arm64-v8a"],
            target_abis=["arm64-v8a"],
            compatible_version_codes=codes or {},
            resolved_version=None,
        ),
    )


class ApkPureDownloaderTests(TestCase):
    """Verify build selection from APKPure's version list."""

    def _download(
        self: Self,
        app: APP,
        version: str | None,
        *,
        builds: list[dict[str, Any]] | None = None,
    ) -> tuple[str, Any]:
        """Run a download with the version list and the file download mocked."""
        downloader = ApkPure(cast("BuilderConfig", SimpleNamespace()))
        with (
            patch.object(ApkPure, "_versions", return_value=BUILDS if builds is None else builds),
            patch.object(downloader, "_download_apk", side_effect=lambda _url, name, **_opts: name) as download,
        ):
            file_name = (
                downloader.latest_version(app) if version is None else downloader.specific_version(app, version)
            )[0]
        return file_name, download

    def test_latest_prefers_plain_apk_of_newest_version(self: Self) -> None:
        """Latest takes the newest version, and a plain APK over a split archive."""
        app = _app()
        file_name, download = self._download(app, None)

        self.assertEqual("EXAMPLE.apk", file_name)
        download.assert_called_once_with("https://f/20/APK", "EXAMPLE.apk")
        self.assertEqual("2.0", app.resolved_version)

    def test_incompatible_native_code_cannot_win_apk_preference(self: Self) -> None:
        """The server's native_code field rules out a mismatched APK before ranking."""
        builds = [
            _build("2.0", 20, "APK") | {"native_code": ["armeabi-v7a"]},
            _build("2.0", 21, "XAPK") | {"native_code": ["arm64-v8a"]},
        ]
        _, download = self._download(_app(), "2.0", builds=builds)
        download.assert_called_once_with("https://f/21/XAPK", "EXAMPLE.xapk")

    def test_specific_version_prefers_targeted_version_code(self: Self) -> None:
        """A version code the patches target wins over the other builds of the version."""
        file_name, download = self._download(_app({"1.0": {"arm64-v8a": {10}}}), "1.0")

        self.assertEqual("EXAMPLE.xapk", file_name)
        download.assert_called_once_with("https://f/10/XAPK", "EXAMPLE.xapk")

    def _download_direct(self: Self, app: APP, sizes: dict[str, int]) -> tuple[str, Any, Any]:
        """Download an unlisted version while the direct endpoint serves only the kinds with a size."""

        def redirect(url: str, **_kwargs: Any) -> SimpleNamespace:
            kind = url.split("/b/", 1)[1].split("/", 1)[0]
            location = (
                f"https://data.winudf.com/{kind}/x?full_size={sizes[kind]}" if kind in sizes else "https://apkpure.com"
            )
            return SimpleNamespace(headers={"location": location})

        with patch("src.downloader.apkpure.session.get", side_effect=redirect) as get:
            file_name, download = self._download(app, "0.9")
        return file_name, download, get

    def test_build_older_than_the_list_uses_the_direct_endpoint(self: Self) -> None:
        """A targeted code the list omits is fetched directly, as an APK when there is no XAPK."""
        file_name, download, get = self._download_direct(_app({"0.9": {"arm64-v8a": {9}}}), {"APK": 5})

        self.assertEqual("EXAMPLE.apk", file_name)
        download.assert_called_once_with("https://data.winudf.com/APK/x?full_size=5", "EXAMPLE.apk")
        self.assertIn("versionCode=9", get.call_args_list[0].args[0])
        self.assertEqual({"nc": "arm64-v8a"}, get.call_args_list[0].kwargs["params"])

    def test_direct_endpoint_skips_a_base_split(self: Self) -> None:
        """An APK smaller than the XAPK can be only its base split, so the XAPK wins."""
        file_name, download, _ = self._download_direct(_app({"0.9": {"arm64-v8a": {9}}}), {"APK": 5, "XAPK": 7})

        self.assertEqual("EXAMPLE.xapk", file_name)
        download.assert_called_once_with("https://data.winudf.com/XAPK/x?full_size=7", "EXAMPLE.xapk")

    def test_direct_endpoint_keeps_a_standalone_apk(self: Self) -> None:
        """An APK larger than the XAPK is not a split of it, so the usual APK preference holds."""
        file_name, _, _ = self._download_direct(_app({"0.9": {"arm64-v8a": {9}}}), {"APK": 9, "XAPK": 7})

        self.assertEqual("EXAMPLE.apk", file_name)

    def test_direct_endpoint_gets_no_abi_for_multi_abi_builds(self: Self) -> None:
        """The endpoint takes one ABI, so a multi-ABI build does not narrow the request."""
        app = _app({"0.9": {"arm64-v8a": {9}}})
        app.archs_to_build = ["arm64-v8a", "armeabi-v7a"]
        _, _, get = self._download_direct(app, {"XAPK": 7})

        self.assertEqual({}, get.call_args_list[0].kwargs["params"])

    def test_missing_version_lets_the_fallback_try_another(self: Self) -> None:
        """A version APKPure does not list raises the error the version fallback handles."""
        with self.assertRaises(VersionNotFoundError):
            self._download(_app(), "3.0")
