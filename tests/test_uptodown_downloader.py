"""Regression tests for Uptodown's client API download path."""

# ruff: noqa: PT009, SLF001

import base64
import json
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, Self, cast
from unittest import TestCase
from unittest.mock import patch

import pytest

from src.downloader.uptodown import UptoDown
from src.exceptions import VersionNotFoundError

if TYPE_CHECKING:
    from src.app import APP
    from src.config import BuilderConfig

SOURCE = "https://example-app.en.uptodown.com/android"


class _Response(SimpleNamespace):
    """Response double with the fields read by `handle_request_response` and the JSON parsers."""

    status_code: int = 200
    payload: Any = None
    text: str = ""

    def json(self: Self) -> Any:
        """Return the stored JSON payload."""
        return self.payload


def _app(target_abis: list[str] | None = None) -> APP:
    """Build the APP fields the Uptodown downloader reads."""
    return cast(
        "APP",
        SimpleNamespace(
            app_name="EXAMPLE",
            package_name="com.example.app",
            download_source=SOURCE,
            target_abis=target_abis,
        ),
    )


def _api(path: str) -> dict[str, Any]:
    """Answer the client API calls of one app with two files."""
    answers: dict[str, dict[str, Any]] = {
        "/apps/byPackagename/com.example.app": {"appID": 42},
        "/v3/apps/42/device/0": {"urlShare": "https://example-app.uptodown.com/android"},
        "/apps/42/file/200/downloadUrl?update=0": {"downloadURL": "https://dw.uptodown.com/dwn/second"},
        "/apps/42/file/300/downloadUrl?update=0": {"downloadURL": "https://dw.uptodown.com/dwn/v7"},
        "/apps/42/file/400/downloadUrl?update=0": {"downloadURL": "https://dw.uptodown.com/dwn/v8"},
    }
    return answers[path]


VERSIONS = _Response(
    payload={
        "data": [
            {"version": "2.0", "fileID": 100, "kindFile": "apk"},
            {"version": "1.0", "fileID": 200, "kindFile": "xapk"},
        ],
    },
)


def _without_variants() -> list[_Response]:
    """Answer the version list and a download page without a variants button."""
    return [VERSIONS, _Response()]


VARIANTS = _Response(
    payload={
        "content": """
            <section class="variants"><div class="content">
                <p><img src="icon.svg"> armeabi-v7a </p>
                <div class="variant">
                    <img class="v-icon"><div class="v-file"><span>xapk</span></div><div class="v-screen">anydpi</div>
                    <img class="v-report" data-file-id="300">
                </div>
                <p><img src="icon.svg"> arm64-v8a, x86_64 </p>
                <div class="variant">
                    <img class="v-icon"><div class="v-file"><span>apk</span></div><div class="v-screen">anydpi</div>
                    <img class="v-report" data-file-id="400">
                </div>
            </div></section>
        """,
    },
)


class UptodownDownloaderTests(TestCase):
    """Verify that Uptodown downloads go through the client API's signed file URLs."""

    def _downloader(self: Self) -> UptoDown:
        """Build a downloader without the full env config."""
        return UptoDown(cast("BuilderConfig", SimpleNamespace()))

    def test_specific_version_downloads_signed_file_url(self: Self) -> None:
        """The requested version's file id is exchanged for a signed URL, keeping its archive kind."""
        downloader = self._downloader()
        with (
            patch.object(UptoDown, "_api_get", side_effect=_api),
            patch("src.downloader.uptodown.make_request", side_effect=_without_variants()),
            patch.object(downloader, "_download_apk", side_effect=lambda _url, name, **_opts: name) as download,
        ):
            file_name, url = downloader.specific_version(_app(), "1.0")

        self.assertEqual(("EXAMPLE.xapk", "https://dw.uptodown.com/dwn/second"), (file_name, url))
        download.assert_called_once_with("https://dw.uptodown.com/dwn/second", "EXAMPLE.xapk")

    def test_release_with_variants_downloads_the_requested_abi(self: Self) -> None:
        """Each heading covers its own files, and the page's button names the version the endpoint needs."""
        page = _Response(text='<button class="button variants" data-version="77"></button>')
        for abi, name, url in (
            ("armeabi-v7a", "EXAMPLE.xapk", "https://dw.uptodown.com/dwn/v7"),
            ("arm64-v8a", "EXAMPLE.apk", "https://dw.uptodown.com/dwn/v8"),
        ):
            downloader = self._downloader()
            with (
                self.subTest(abi=abi),
                patch.object(UptoDown, "_api_get", side_effect=_api),
                patch("src.downloader.uptodown.make_request", side_effect=[VERSIONS, page, VARIANTS]) as request,
                patch.object(downloader, "_download_apk", side_effect=lambda _url, name, **_opts: name) as download,
            ):
                downloader.specific_version(_app([abi]), "1.0")

                download.assert_called_once_with(url, name)
                self.assertEqual(f"{SOURCE}/download/200", request.call_args_list[1].args[0])
                self.assertTrue(request.call_args.args[0].endswith("/app/42/version/77/files"))

    def test_release_without_the_requested_abi_lets_the_fallback_try_another(self: Self) -> None:
        """A release with no file for the ABI raises the error the version fallback handles."""
        page = _Response(text='<button class="button variants" data-version="77"></button>')
        with (
            patch.object(UptoDown, "_api_get", side_effect=_api),
            patch("src.downloader.uptodown.make_request", side_effect=[VERSIONS, page, VARIANTS]),
            pytest.raises(VersionNotFoundError, match="requested ABIs x86"),
        ):
            self._downloader().specific_version(_app(["x86"]), "1.0")

    def test_latest_version_takes_newest_entry_and_resolves_it(self: Self) -> None:
        """The version list is newest first, and the chosen entry names the concrete version."""
        app = _app()
        downloader = self._downloader()
        with (
            patch.object(
                UptoDown,
                "_api_get",
                side_effect=lambda path: (
                    {"downloadURL": "https://dw.uptodown.com/dwn/newest"} if "/file/100/" in path else _api(path)
                ),
            ),
            patch("src.downloader.uptodown.make_request", side_effect=_without_variants()),
            patch.object(downloader, "_download_apk", side_effect=lambda _url, name, **_opts: name),
        ):
            file_name, _url = downloader.latest_version(app)

        self.assertEqual("EXAMPLE.apk", file_name)
        self.assertEqual("2.0", app.resolved_version)

    def test_source_for_package_uses_english_host(self: Self) -> None:
        """Discovery turns the share URL into the source format the downloader factory recognizes."""
        with patch.object(UptoDown, "_api_get", side_effect=_api):
            self.assertEqual(SOURCE, UptoDown.source_for_package("com.example.app"))

    def test_authorize_caches_token_until_jwt_expiry(self: Self) -> None:
        """The token is reused until shortly before the expiry its JWT payload names."""
        payload = base64.urlsafe_b64encode(json.dumps({"exp": 4_000_000_000}).encode()).decode().rstrip("=")
        token = f"header.{payload}.signature"
        with (
            patch.object(UptoDown, "_token", ""),
            patch.object(UptoDown, "_token_expiry", 0.0),
            patch("src.downloader.uptodown.session.post", return_value=_Response(payload={"token": token})) as post,
        ):
            self.assertEqual(token, UptoDown._authorize())
            self.assertEqual(token, UptoDown._authorize())

        post.assert_called_once()
