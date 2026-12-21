"""Registry refresh validation and failure preservation."""

# ruff: noqa: PT009

import io
import json
from email.message import Message
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import call, patch
from urllib.error import HTTPError, URLError

import pytest

from scripts.update_git_hosts import PAGE_SIZES, RegistryPage, fetch_page, normalize, refresh


class RegistryResponse(io.StringIO):
    """HTTP response body with pagination headers."""

    headers: dict[str, str]


def _rate_limit(retry_after: str | None = None) -> HTTPError:
    """Build a rate-limit response without a network request."""
    headers = Message()
    if retry_after is not None:
        headers["Retry-After"] = retry_after
    return HTTPError("https://example.test", 429, "rate limited", headers, None)


class RegistryFetchTests(TestCase):
    """Exercise the request and retry contract."""

    def test_fetch_headers_and_pagination(self) -> None:
        """The updater uses its project user agent and advertised pagination."""
        response = RegistryResponse('[{"url":"https://example.test","kind":"future"}]')
        response.headers = {"total-pages": "3", "total-count": "2084"}
        with patch("scripts.update_git_hosts.urlopen", return_value=response) as request:
            page = fetch_page(2)
        self.assertEqual((3, 2084), (page.total_pages, page.total_count))
        self.assertEqual([{"url": "https://example.test", "kind": "future"}], page.rows)
        self.assertIn("page=2", request.call_args.args[0].full_url)
        self.assertEqual("rvx-builds/1.0", request.call_args.args[0].get_header("User-agent"))

    def test_rate_limit_exhausts_three_attempts(self) -> None:
        """429 retries twice then surfaces the third failure."""
        with (
            patch("scripts.update_git_hosts.urlopen", side_effect=_rate_limit("7")) as request,
            patch("scripts.update_git_hosts.time.sleep") as sleep,
            pytest.raises(HTTPError),
        ):
            fetch_page(1)
        self.assertEqual(3, request.call_count)
        self.assertEqual([call(7), call(7)], sleep.call_args_list)

    def test_rate_limit_recovers(self) -> None:
        """Missing Retry-After defaults to thirty seconds before retrying."""
        response = RegistryResponse("[]")
        response.headers = {"total-pages": "1", "total-count": "0"}
        with (
            patch("scripts.update_git_hosts.urlopen", side_effect=[_rate_limit(), response]),
            patch("scripts.update_git_hosts.time.sleep") as sleep,
        ):
            self.assertEqual([], fetch_page(1).rows)
        sleep.assert_called_once_with(30)

    def test_other_failures_are_not_retried(self) -> None:
        """Network failures and non-429 HTTP failures immediately fail the refresh."""
        for error in (URLError("offline"), HTTPError("https://example.test", 503, "unavailable", Message(), None)):
            with (
                patch("scripts.update_git_hosts.urlopen", side_effect=error) as request,
                pytest.raises(URLError),
            ):
                fetch_page(1)
            request.assert_called_once()

    def test_response_schema_is_checked(self) -> None:
        """Invalid JSON, changed response shape or bad paging metadata cannot be accepted."""
        for body, headers in (
            ("not json", {"total-pages": "1", "total-count": "1"}),
            ('{"hosts":[]}', {"total-pages": "1", "total-count": "1"}),
            ("[]", {}),
            ("[]", {"total-pages": "0", "total-count": "0"}),
        ):
            response = RegistryResponse(body)
            response.headers = headers
            with (
                patch("scripts.update_git_hosts.urlopen", return_value=response),
                pytest.raises((ValueError, TypeError, KeyError)),
            ):
                fetch_page(1)


class RegistryNormalizeTests(TestCase):
    """Accept new kinds but reject corrupt inventory shapes."""

    def test_all_kinds_and_duplicate_hosts(self) -> None:
        """Unknown kinds are retained and equivalent duplicate hosts collapse."""
        rows = [
            {"url": "https://GIT.example.test", "kind": "future", "extra": True},
            {"url": "https://git.example.test", "kind": "future"},
            {"url": "https://example.test", "kind": "bitbucket"},
        ]
        self.assertEqual({"example.test": "bitbucket", "git.example.test": "future"}, normalize(rows))

    def test_bad_inventory_is_rejected(self) -> None:
        """Missing fields, conflicting kinds and invalid host URLs fail validation."""
        cases: list[list[object]] = [
            [],
            [None],
            [{"url": "https://example.test"}],
            [{"url": 1, "kind": "gitea"}],
            [{"url": "ftp://example.test", "kind": "gitea"}],
            [{"url": "https://user:password@example.test", "kind": "gitea"}],
            [{"url": "https://example.test", "kind": "gitea"}, {"url": "https://example.test", "kind": "gitlab"}],
        ]
        for rows in cases:
            with pytest.raises(ValueError, match=r"Registry|Refusing"):
                normalize(rows)


def _overlapping_layout(first: str, second: str, repeated: str) -> list[RegistryPage]:
    def row(name: str) -> dict[str, str]:
        return {"url": f"https://{name}.test", "kind": "gitea"}

    return [RegistryPage([row(first), row(repeated)], 2, 4), RegistryPage([row(second), row(repeated)], 2, 4)]


class RegistryRefreshTests(TestCase):
    """A partial or invalid refresh must never replace the reviewed registry."""

    def test_complete_refresh_is_compact_and_counts_changes(self) -> None:
        """Pagination follows metadata even when a page is shorter than the requested size."""
        pages = [
            RegistryPage([{"url": "https://a.test", "kind": "forgejo"}], 2, 2),
            RegistryPage([{"url": "https://b.test", "kind": "future"}], 2, 2),
        ]
        with TemporaryDirectory() as directory:
            output = Path(directory) / "registry.json"
            output.write_text('{"a.test":"gitea","removed.test":"gitlab"}\n', encoding="utf-8")
            summary = Path(directory) / "summary.md"
            with (
                patch("scripts.update_git_hosts.fetch_page", side_effect=pages) as fetch,
                patch("builtins.print") as report,
            ):
                refresh(output, summary)
            self.assertEqual([call(1, PAGE_SIZES[0]), call(2, PAGE_SIZES[0])], fetch.call_args_list)
            self.assertIn("+ b.test: future\n- removed.test: gitlab\n~ a.test: gitea -> forgejo", summary.read_text())
            self.assertEqual('{"a.test":"forgejo","b.test":"future"}\n', output.read_text(encoding="utf-8"))
            report.assert_called_once_with("2 hosts: 1 added, 1 removed, 1 changed")
            self.assertFalse(output.with_suffix(".tmp").exists())

    def test_failure_preserves_existing_registry(self) -> None:
        """HTTP errors, schema changes and incomplete snapshots leave original bytes unchanged."""
        first = RegistryPage([{"url": "https://a.test", "kind": "gitea"}], 2, 2)
        cases = [
            [first, URLError("offline")],
            [RegistryPage([{"url": "https://a.test"}], 1, 1)],
            [RegistryPage([], 1, 0)],
            [RegistryPage([], 1, 2)],
            [first, RegistryPage([], 3, 3)],
            [first, first] * len(PAGE_SIZES),
        ]
        with TemporaryDirectory() as directory:
            output = Path(directory) / "registry.json"
            original = b'{"old.test":"gitea"}\n'
            for pages in cases:
                output.write_bytes(original)
                with (
                    patch("scripts.update_git_hosts.fetch_page", side_effect=pages),
                    pytest.raises((ValueError, URLError)),
                ):
                    refresh(output)
                self.assertEqual(original, output.read_bytes())

    def test_page_overlap_retries_the_whole_inventory(self) -> None:
        """An alternate page size can recover a consistent inventory."""
        first = RegistryPage([{"url": "https://a.test", "kind": "gitea"}], 2, 2)
        full = RegistryPage([*first.rows, {"url": "https://b.test", "kind": "gitlab"}], 1, 2)
        with TemporaryDirectory() as directory:
            output = Path(directory) / "registry.json"
            with patch("scripts.update_git_hosts.fetch_page", side_effect=[first, first, full]) as fetch:
                refresh(output)
            self.assertEqual(
                [call(1, PAGE_SIZES[0]), call(2, PAGE_SIZES[0]), call(1, PAGE_SIZES[1])],
                fetch.call_args_list,
            )
            self.assertEqual({"a.test": "gitea", "b.test": "gitlab"}, json.loads(output.read_text(encoding="utf-8")))

    def test_overlapping_layouts_recover_confirmed_records(self) -> None:
        """All layouts overlap, but every record is present in at least two layouts."""
        pages = [
            *_overlapping_layout("a", "b", "c"),
            *_overlapping_layout("b", "c", "d"),
            *_overlapping_layout("a", "d", "c"),
        ]
        with TemporaryDirectory() as directory:
            output = Path(directory) / "registry.json"
            with patch("scripts.update_git_hosts.fetch_page", side_effect=pages):
                refresh(output)
            self.assertEqual({f"{name}.test": "gitea" for name in "abcd"}, json.loads(output.read_text()))

    def test_unconfirmed_or_inconsistent_layouts_preserve_registry(self) -> None:
        """A matching total alone cannot publish records seen in only one layout."""
        first = _overlapping_layout("a", "b", "c")
        changed_kind = RegistryPage([{"url": "https://a.test", "kind": "gitlab"}], 1, 1)
        conflicting = RegistryPage([{"url": "https://a.test", "kind": "gitlab"}, first[0].rows[1]], 2, 4)
        cases = [
            ([*first, *first, *_overlapping_layout("b", "c", "d")], "3 confirmed"),
            ([*first, *_overlapping_layout("a", "d", "e"), *first], "5 unique"),
            ([*first, changed_kind], "changed between page layouts"),
            ([*first, conflicting, first[1]], "record changed during refresh"),
            ([RegistryPage([first[0].rows[0]] * 2, 1, 2)], "repeated the record"),
        ]
        with TemporaryDirectory() as directory:
            output = Path(directory) / "registry.json"
            original = b'{"old.test":"gitea"}\n'
            output.write_bytes(original)
            for pages, error in cases:
                with (
                    patch("scripts.update_git_hosts.fetch_page", side_effect=pages),
                    pytest.raises(ValueError, match=error),
                ):
                    refresh(output)
                self.assertEqual(original, output.read_bytes())

    def test_failed_replace_preserves_existing_registry(self) -> None:
        """An interrupted publish cannot truncate the existing registry."""
        with TemporaryDirectory() as directory:
            output = Path(directory) / "registry.json"
            output.write_text('{"old.test":"gitea"}\n', encoding="utf-8")
            page = RegistryPage([{"url": "https://new.test", "kind": "gitea"}], 1, 1)
            with (
                patch("scripts.update_git_hosts.fetch_page", return_value=page),
                patch.object(Path, "replace", side_effect=OSError("unavailable")),
                pytest.raises(OSError, match="unavailable"),
            ):
                refresh(output)
            self.assertEqual({"old.test": "gitea"}, json.loads(output.read_text(encoding="utf-8")))
