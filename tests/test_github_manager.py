"""Release-check update-file fetch behavior."""

# ruff: noqa: PT009, PT027

import io
from email.message import Message
from types import SimpleNamespace
from typing import cast
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError

lazy from environs import Env

from src.manager.github import GitHubManager
lazy from src.app import APP


class GitHubManagerTests(TestCase):
    """Verify that release metadata is fetched once, with bounded transient retries."""

    def test_reuses_update_file_across_apps_and_fields(self) -> None:
        """Read one snapshot for every field and app in the release check."""
        manager = GitHubManager(cast("Env", SimpleNamespace(str=lambda *_: "example/repo", bool=lambda *_: False)))
        app = cast("APP", SimpleNamespace(app_name="demo"))
        data = b'{"demo":{"patches_versions":["1"],"app_dump":{"patches_dl_list":["bundle"]}}}'
        with patch("src.manager.github.urllib.request.urlopen", return_value=io.BytesIO(data)) as fetch:
            self.assertEqual(manager.get_last_version(app, "patches_versions"), ["1"])
            self.assertEqual(manager.get_last_version_source(app, "patches_dl_list"), ["bundle"])
            self.assertEqual(manager.get_last_version(app, "missing"), "0")
        fetch.assert_called_once()

    def test_retries_transient_backend_error_but_not_other_errors(self) -> None:
        """Retry 503 once in this case, but never retry a permanent 404."""
        env = cast("Env", SimpleNamespace(str=lambda *_: "example/repo", bool=lambda *_: False))
        manager = GitHubManager(env)
        app = cast("APP", SimpleNamespace(app_name="demo"))
        error = HTTPError(manager.update_file_url, 503, "Backend.max_conn reached", Message(), None)
        with (
            patch("src.manager.github.urllib.request.urlopen", side_effect=[error, io.BytesIO(b"{}")]) as fetch,
            patch("src.manager.github.time.sleep") as sleep,
        ):
            self.assertEqual(manager.get_last_version(app, "missing"), "0")
        self.assertEqual(fetch.call_count, 2)
        sleep.assert_called_once_with(1)

        manager = GitHubManager(env)
        error = HTTPError(manager.update_file_url, 404, "", Message(), None)
        with (
            patch("src.manager.github.urllib.request.urlopen", side_effect=error) as fetch,
            self.assertRaises(HTTPError),
        ):
            manager.get_last_version(app, "missing")
        fetch.assert_called_once()
