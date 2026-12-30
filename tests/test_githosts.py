"""Tests for git host routing, release resolution and token scoping."""

# ruff: noqa: PT009

import json
from pathlib import Path
from textwrap import dedent
from types import SimpleNamespace
from typing import Any, Self, cast
from unittest import TestCase
from unittest.mock import MagicMock, patch

import pytest

from src.app import APP
from src.downloader.factory import DownloaderFactory
from src.downloader.git_release import GitRelease
from src.exceptions import DownloadError
from src.githosts import (
    CodebergHost,
    ForgejoHost,
    GiteaHost,
    GithubHost,
    GitlabHost,
    HostKind,
    Release,
    auth_headers,
    host_for,
    parse_hosts,
)
from src.githosts.gitlab import LATEST_PRERELEASE, LATEST_RELEASE
from src.metadata import SourceMetadata
from src.structs.secret import SecretStr
lazy from src.config import BuilderConfig


def _config(
    hosts: dict[str, str] | None = None,
    tokens: dict[str, str] | None = None,
    github_pat: str | None = None,
    gitlab_pat: str | None = None,
) -> BuilderConfig:
    """Build the config fields git hosts read."""
    return cast(
        "BuilderConfig",
        SimpleNamespace(
            git_hosts=parse_hosts(
                json.dumps(
                    {
                        host: {
                            **({"kind": hosts[host]} if hosts and host in hosts else {}),
                            **({"token": tokens[host]} if tokens and host in tokens else {}),
                        }
                        for host in (hosts or {}).keys() | (tokens or {}).keys()
                    },
                ),
            ),
            github_pat=SecretStr(github_pat) if github_pat is not None else None,
            gitlab_pat=SecretStr(gitlab_pat) if gitlab_pat is not None else None,
            dry_run=False,
            temp_folder=Path("apks"),
        ),
    )


def _response(payload: Any, next_url: str | None = None) -> MagicMock:
    """Build a successful API response."""
    headers = {"Link": f'<{next_url}>; rel="next", <https://example.test>; rel="first"'} if next_url else {}
    response = MagicMock(status_code=200, text="", headers=headers)
    response.json.return_value = payload
    return response


GITHUB_RELEASE = {
    "tag_name": "v1.2.3",
    "body": "Notes",
    "html_url": "https://codeberg.org/owner/patches/releases/tag/v1.2.3",
    "published_at": "2026-05-01T00:00:00Z",
    "assets": [
        {
            "name": "notes.txt",
            "browser_download_url": "https://codeberg.org/owner/patches/releases/download/v1.2.3/notes.txt",
        },
        {
            "name": "patches.mpp",
            "browser_download_url": "https://codeberg.org/owner/patches/releases/download/v1.2.3/patches.mpp",
        },
    ],
}


class HostRoutingTests(TestCase):
    """Verify which host kind a URL resolves to."""

    def test_default_hosts(self: Self) -> None:
        """Public hosts route without configuration, while unknown hosts stay unknown."""
        config = _config()
        self.assertIsInstance(host_for("https://github.com/o/r", config), GithubHost)
        self.assertIsInstance(host_for("https://gitlab.com/g/p", config), GitlabHost)
        self.assertIsInstance(host_for("https://codeberg.org/o/r", config), CodebergHost)
        self.assertIsInstance(host_for("https://gitea.com/o/r", config), GiteaHost)
        with patch("src.githosts.probe._identify", return_value=(None, None)):
            self.assertIsNone(host_for("https://gitlab.example.com/g/p", config))
        self.assertIsNone(host_for("https://api.revanced.app/v5/patches.rvp", config))
        self.assertIsNone(host_for("local://patches.mpp", config))

    def test_registry_hosts(self: Self) -> None:
        """Built-ins override registry kinds and unsupported kinds stay unresolved."""
        with patch(
            "src.githosts.base.registry_hosts",
            return_value={
                "codeberg.org": "gitea",
                "forge.example.com": "forgejo",
                "other.example.com": "future-forge",
            },
        ):
            self.assertIsInstance(host_for("https://codeberg.org/o/r", _config()), CodebergHost)
            self.assertIsInstance(host_for("https://forge.example.com/o/r", _config()), ForgejoHost)
            self.assertIsNone(host_for("https://other.example.com/o/r", _config()))
            configured = _config({"forge.example.com": "gitlab"})
            self.assertIsInstance(host_for("https://forge.example.com/o/r", configured), GitlabHost)

    def test_configured_hosts(self: Self) -> None:
        """GIT_HOSTS adds self-hosted instances under any authority, including a port."""
        config = _config(
            {"git.example.com:3000": "gitea", "ghe.example.com": "GitHub", "forge.example.com": "forgejo"},
        )
        self.assertIsInstance(host_for("https://git.example.com:3000/o/r", config), GiteaHost)
        forgejo = host_for("https://forge.example.com/o/r", config)
        self.assertIsInstance(forgejo, ForgejoHost)
        self.assertNotIsInstance(forgejo, CodebergHost)
        self.assertIsInstance(host_for("https://GHE.example.com/o/r", config), GithubHost)

    def test_unknown_kind_is_rejected(self: Self) -> None:
        """A misspelled kind names the accepted kinds instead of being ignored."""
        with pytest.raises(ValueError, match="github, gitlab, gitea, forgejo, codeberg"):
            parse_hosts("{git.example.com: {kind: sourcehut}}")

    def test_file_urls_are_not_release_selectors(self: Self) -> None:
        """Pinned binary URLs on known hosts must not select the latest release."""
        for url in (
            "https://github.com/o/r/releases/download/v1/tools.jar",
            "https://codeberg.org/o/r/releases/download/v1/tools.jar",
            "https://gitlab.com/g/r/-/releases/v1/downloads/tools.jar",
            "https://gitlab.com/g/sub/r/-/raw/v1/patches.mpp",
        ):
            self.assertIsNone(host_for(url, _config()), url)

    def test_factory_routes_git_hosts_to_the_release_downloader(self: Self) -> None:
        """App sources on any git host download their release APK."""
        for source in ("https://github.com/o/app", "https://codeberg.org/o/app", "https://gitlab.com/g/app"):
            self.assertIsInstance(DownloaderFactory.create_downloader(_config(), source), GitRelease)


class TokenScopeTests(TestCase):
    """Verify tokens only reach the authority they are configured for."""

    def test_default_tokens_stay_on_their_hosts(self: Self) -> None:
        """GITHUB_PAT and GITLAB_PAT are not sent to hosts that merely mention github or gitlab."""
        config = _config(github_pat="gh", gitlab_pat="gl")
        self.assertEqual({"Authorization": "Bearer gh"}, auth_headers("https://api.github.com/repos/o/r", config))
        self.assertEqual({"Authorization": "Bearer gh"}, auth_headers("https://github.com/o/r/releases", config))
        self.assertEqual({"PRIVATE-TOKEN": "gl"}, auth_headers("https://gitlab.com/api/v4/projects/1", config))
        self.assertEqual({}, auth_headers("https://example.com/github/gitlab.apk", config))
        self.assertEqual({}, auth_headers("https://gitlab.example.com/api/v4/projects/1", config))
        self.assertEqual({}, auth_headers("http://gitlab.com/api/v4/projects/1", config))

    def test_api_links_must_keep_the_original_origin(self: Self) -> None:
        """The release client refuses API URLs outside the expected origin."""
        host = GitlabHost("https://gitlab.com/g/r", _config(gitlab_pat="synthetic-token"))
        for response in (
            MagicMock(status_code=302, headers={"Location": "https://elsewhere.example.test/api"}),
            _response([], "https://elsewhere.example.test/api"),
        ):
            with (
                patch("src.githosts.base.requests.get", return_value=response) as get,
                pytest.raises(DownloadError, match="leaves the API origin"),
            ):
                host.release()
            get.assert_called_once()
            self.assertFalse(get.call_args.kwargs["allow_redirects"])

    def test_api_redirect_accepts_an_explicit_default_port(self: Self) -> None:
        """An explicit HTTPS port of 443 does not change the API origin."""
        host = GitlabHost("https://gitlab.com/g/r", _config(gitlab_pat="synthetic-token"))
        target = "https://gitlab.com:443/api/v4/projects/g%2Fr/releases"
        redirect = MagicMock(status_code=302, headers={"Location": target})
        with patch("src.githosts.base.requests.get", side_effect=[redirect, _response([{"tag_name": "v1"}])]) as get:
            self.assertEqual("v1", host.release().tag)
        self.assertEqual(target, get.call_args.args[0])
        self.assertEqual("synthetic-token", get.call_args.kwargs["headers"]["PRIVATE-TOKEN"])

    def test_configured_tokens_use_the_host_kind_header(self: Self) -> None:
        """Inline tokens use PRIVATE-TOKEN for GitLab and bearer authentication otherwise."""
        config = _config({"lab.example.com": "gitlab"}, {"lab.example.com": "lab", "codeberg.org": "cb"})
        self.assertEqual({"PRIVATE-TOKEN": "lab"}, auth_headers("https://lab.example.com/api/v4/x", config))
        self.assertEqual({"Authorization": "Bearer cb"}, auth_headers("https://codeberg.org/api/v1/x", config))


class GithubShapedHostTests(TestCase):
    """Verify GitHub, GitHub Enterprise and Gitea release lookups."""

    def _release(self: Self, url: str, config: BuilderConfig, *responses: MagicMock) -> tuple[Release, MagicMock]:
        """Resolve a release URL against canned API responses."""
        host = host_for(url, config)
        assert host is not None  # noqa: S101 - narrows the type
        with patch("src.githosts.base.requests.get", side_effect=list(responses)) as get:
            return host.release(), get

    def test_gitea_latest_release_uses_api_v1(self: Self) -> None:
        """Codeberg resolves through the Gitea API and keeps every asset."""
        release, get = self._release("https://codeberg.org/owner/patches", _config(), _response(GITHUB_RELEASE))
        self.assertEqual("https://codeberg.org/api/v1/repos/owner/patches/releases/latest", get.call_args.args[0])
        self.assertEqual(
            ("v1.2.3", "owner/patches", "codeberg.org/owner/patches"),
            (release.tag, release.repo, release.key),
        )
        self.assertTrue(release.asset(".*mpp").endswith("/patches.mpp"))

    def test_tagged_release(self: Self) -> None:
        """A tag URL requests that tag."""
        _, get = self._release(
            "https://github.com/owner/patches/releases/tag/v1.2.3",
            _config(),
            _response(GITHUB_RELEASE),
        )
        self.assertEqual("https://api.github.com/repos/owner/patches/releases/tags/v1.2.3", get.call_args.args[0])

    def test_tag_with_slashes_and_encoding(self: Self) -> None:
        """Tagged URLs preserve the whole tag and encode it exactly once."""
        for tag in ("dev/v1", "dev%2Fv1"):
            _, get = self._release(
                f"https://github.com/owner/patches/releases/tag/{tag}",
                _config(),
                _response(GITHUB_RELEASE),
            )
            self.assertEqual("https://api.github.com/repos/owner/patches/releases/tags/dev%2Fv1", get.call_args.args[0])

    def test_github_enterprise_uses_api_v3(self: Self) -> None:
        """A configured GitHub Enterprise host serves its API under /api/v3."""
        _, get = self._release(
            "https://ghe.example.com/owner/patches",
            _config({"ghe.example.com": "github"}),
            _response(GITHUB_RELEASE),
        )
        self.assertEqual("https://ghe.example.com/api/v3/repos/owner/patches/releases/latest", get.call_args.args[0])

    def test_latest_prerelease_skips_drafts_with_the_host_page_size(self: Self) -> None:
        """latest-prerelease takes the newest non-draft release, paging with Gitea's `limit`."""
        listing = _response([{"draft": True, "tag_name": "v3"}, {"draft": False, "tag_name": "v2-beta"}])
        _, get = self._release(
            "https://codeberg.org/owner/patches/releases/latest-prerelease",
            _config(),
            listing,
            _response(GITHUB_RELEASE),
        )
        self.assertEqual(
            "https://codeberg.org/api/v1/repos/owner/patches/releases?limit=50",
            get.call_args_list[0].args[0],
        )
        self.assertEqual("https://codeberg.org/api/v1/repos/owner/patches/releases/tags/v2-beta", get.call_args.args[0])

    def test_missing_asset_names_the_filter(self: Self) -> None:
        """A release without a matching asset fails loudly instead of downloading nothing."""
        release, _ = self._release("https://codeberg.org/owner/patches", _config(), _response(GITHUB_RELEASE))
        with pytest.raises(DownloadError, match=r"\.\*jar"):
            release.asset(".*jar")

    def test_release_metadata(self: Self) -> None:
        """Changelog metadata carries the repository path and host kind."""
        release, _ = self._release("https://codeberg.org/owner/patches", _config(), _response(GITHUB_RELEASE))
        metadata = SourceMetadata.from_release(release)
        self.assertEqual(("owner/patches", HostKind.CODEBERG), (metadata.name, metadata.source_type))


class GitlabHostTests(TestCase):
    """Verify GitLab release URL parsing and asset selection."""

    def test_project_and_ref(self: Self) -> None:
        """Bare, UI, GitHub-like and prerelease URLs map onto the release API reference."""
        cases = {
            "https://gitlab.com/group/subgroup/revanced-patches": ("group/subgroup/revanced-patches", LATEST_RELEASE),
            "https://gitlab.com/group/revanced-cli/-/releases/v5.0.0": ("group/revanced-cli", "v5.0.0"),
            "https://gitlab.com/group/revanced-cli/releases/latest": ("group/revanced-cli", LATEST_RELEASE),
            "https://gitlab.com/group/revanced-patches/-/releases/latest-prerelease": (
                "group/revanced-patches",
                LATEST_PRERELEASE,
            ),
        }
        for url, expected in cases.items():
            self.assertEqual(expected, GitlabHost(url, _config()).project_and_ref(), url)

    def test_release_uses_api_v4_and_asset_names(self: Self) -> None:
        """Asset links can hide the file extension, so the asset name is matched too."""
        payload = {
            "tag_name": "v1.2.3",
            "description": "Release notes",
            "released_at": "2026-05-01T00:00:00Z",
            "_links": {"self": "https://gitlab.com/group/revanced-patches/-/releases/v1.2.3"},
            "assets": {"links": [{"name": "revanced-cli.jar", "url": "https://downloads.example.com/artifacts/12345"}]},
        }
        host = GitlabHost("https://gitlab.com/group/revanced-patches", _config(gitlab_pat="glpat"))
        with patch("src.githosts.base.requests.get", return_value=_response([payload])) as get:
            release = host.release()

        self.assertEqual(
            "https://gitlab.com/api/v4/projects/group%2Frevanced-patches/releases"
            "?order_by=released_at&sort=desc&per_page=100",
            get.call_args.args[0],
        )
        self.assertEqual("glpat", get.call_args.kwargs["headers"]["PRIVATE-TOKEN"])
        self.assertEqual("gitlab.com/group/revanced-patches", release.key)
        self.assertEqual("https://downloads.example.com/artifacts/12345", release.asset(".*jar"))

    def test_latest_filters_prerelease_names_and_tags(self) -> None:
        """Stable selection excludes development markers in tags and titles."""
        host = GitlabHost("https://gitlab.com/group/patches/releases/latest", _config())
        for field in ("tag_name", "name"):
            for suffix in ("dev", "alpha.2", "beta2", "rc1", "pre", "preview", "snapshot", "NIGHTLY"):
                candidate = {"tag_name": "v2", field: f"v2-{suffix}"}
                with patch("src.githosts.base.requests.get", return_value=_response([candidate, {"tag_name": "v1"}])):
                    self.assertEqual("v1", host.release().tag, (field, suffix))

    def test_native_flag_overrides_heuristic(self) -> None:
        """Explicit false beats a dev suffix and explicit true beats a stable-looking tag."""
        host = GitlabHost("https://gitlab.com/group/patches", _config())
        payload = [{"tag_name": "v3", "prerelease": True}, {"tag_name": "v2-dev", "prerelease": False}]
        with patch("src.githosts.base.requests.get", return_value=_response(payload)):
            self.assertEqual("v2-dev", host.release().tag)

    def test_latest_prerelease_includes_both_channels(self) -> None:
        """The inclusive selector can return either a development or a stable release."""
        host = GitlabHost("https://gitlab.com/group/patches/releases/latest-prerelease", _config())
        for tag in ("v2-nightly", "v2"):
            with patch("src.githosts.base.requests.get", return_value=_response([{"tag_name": tag}])):
                self.assertEqual(tag, host.release().tag)

    def test_latest_selectors_skip_unpublished_releases(self) -> None:
        """Neither selector returns drafts, upcoming releases or entries without a tag."""
        payload = [
            {"tag_name": "v4", "draft": True},
            {"tag_name": "v3", "upcoming_release": True},
            {"name": "missing tag"},
            {"tag_name": "v1"},
        ]
        for selector in ("latest", "latest-prerelease"):
            host = GitlabHost(f"https://gitlab.com/group/patches/releases/{selector}", _config())
            with patch("src.githosts.base.requests.get", return_value=_response(payload)):
                self.assertEqual("v1", host.release().tag)

    def test_explicit_tags_do_not_conflict_with_channels_or_double_encode(self) -> None:
        """Reserved names and encoded slashes still select their exact tag."""
        for path, encoded in (("tag/latest-prerelease", "latest-prerelease"), ("feature%2Fstable", "feature%2Fstable")):
            host = GitlabHost(f"https://gitlab.com/group/patches/-/releases/{path}", _config())
            self.assertTrue(host.release_api_url().endswith(f"/releases/{encoded}"))

    def test_latest_walks_pages_of_development_releases(self) -> None:
        """A page containing only prereleases cannot hide an older stable release."""
        next_url = "https://gitlab.com/api/v4/projects/group%2Fpatches/releases?page=2"
        responses = [
            _response([{"tag_name": "v2-dev"}], next_url),
            _response([{"tag_name": "v1"}]),
        ]
        with patch("src.githosts.base.requests.get", side_effect=responses) as get:
            self.assertEqual("v1", GitlabHost("https://gitlab.com/group/patches", _config()).release().tag)
        self.assertEqual(next_url, get.call_args.args[0])

    def test_no_stable_release_fails_clearly(self) -> None:
        """An all-prerelease inventory must not silently satisfy a stable selector."""
        with (
            patch("src.githosts.base.requests.get", return_value=_response([{"tag_name": "v1-beta"}])),
            pytest.raises(DownloadError, match="No stable GitLab releases"),
        ):
            GitlabHost("https://gitlab.com/group/patches", _config()).release()

    def test_explicit_tag_bypasses_channel_filter(self) -> None:
        """An explicitly selected prerelease still uses the tagged release endpoint."""
        host = GitlabHost("https://gitlab.com/group/patches/-/releases/v1-preview", _config())
        with patch("src.githosts.base.requests.get", return_value=_response({"tag_name": "v1-preview"})) as get:
            self.assertEqual("v1-preview", host.release().tag)
        self.assertEqual(
            "https://gitlab.com/api/v4/projects/group%2Fpatches/releases/v1-preview",
            get.call_args.args[0],
        )

    def test_marker_boundaries(self) -> None:
        """Ordinary names containing marker substrings are not classified as prereleases."""
        for name in ("device", "previous", "previewer", "snapshotter", "v1beta"):
            with patch("src.githosts.base.requests.get", return_value=_response([{"tag_name": name}])):
                self.assertEqual(name, GitlabHost("https://gitlab.com/group/patches", _config()).release().tag)


class ResourceDownloadTests(TestCase):
    """Verify resource URLs resolve through their host before downloading."""

    def test_pinned_asset_bypasses_release_lookup(self: Self) -> None:
        """A known host does not reinterpret an explicit asset URL as a repo."""
        url = "https://github.com/o/r/releases/download/v1/tools.jar?example=1"
        with (
            patch("src.githosts.base.requests.get") as api,
            patch("src.downloader.download.Downloader.direct_download") as download,
        ):
            tag, file_name = APP.download(url, _config(), ".*jar")
        api.assert_not_called()
        self.assertEqual("latest", tag)
        self.assertTrue(file_name.endswith(".jar"))
        download.assert_called_once_with(url, file_name)

    def test_app_download_resolves_the_release_asset(self: Self) -> None:
        """A git host resource downloads the asset its release names and records the changelog."""
        release = MagicMock(tag="v5.0.0")
        release.asset.return_value = "https://codeberg.org/o/cli/releases/download/v5.0.0/cli.jar"
        host = MagicMock()
        host.release.return_value = release
        with (
            patch("src.app.host_for", return_value=host),
            patch("src.app.update_changelog") as update_changelog,
            patch("src.downloader.download.Downloader.direct_download") as direct_download,
        ):
            tag, file_name = APP.download("https://codeberg.org/o/cli", _config(), ".*jar")

        self.assertEqual("v5.0.0", tag)
        self.assertTrue(file_name.endswith(".jar"))
        update_changelog.assert_called_once_with("https://codeberg.org/o/cli", release)
        direct_download.assert_called_once_with(release.asset.return_value, file_name)


class InlineHostConfigTests(TestCase):
    """Inline YAML settings share host routing and exact-authority authentication."""

    def test_yaml_and_json(self) -> None:
        """Both flow YAML and JSON accept optional kind/token settings."""
        yaml = '{git.example.com: {kind: forgejo, token: "synthetic-token"}, codeberg.org: {}}'
        hosts = parse_hosts(yaml)
        self.assertEqual(HostKind.FORGEJO, hosts["git.example.com"].kind)
        self.assertEqual(SecretStr("synthetic-token"), hosts["git.example.com"].token)
        self.assertIsNone(hosts["codeberg.org"].kind)
        self.assertEqual(
            hosts,
            parse_hosts(
                json.dumps(
                    {
                        "git.example.com": {"kind": "forgejo", "token": "synthetic-token"},
                        "codeberg.org": {},
                    },
                ),
            ),
        )

    def test_token_only_inherits_kind(self) -> None:
        """A token-only entry retains the built-in host kind without leaking to other hosts."""
        config = _config()
        config.git_hosts = parse_hosts('{codeberg.org: {token: "synthetic-token"}}')
        self.assertIsInstance(host_for("https://codeberg.org/o/r", config), CodebergHost)
        self.assertEqual({"Authorization": "Bearer synthetic-token"}, auth_headers("https://codeberg.org/o/r", config))
        self.assertEqual({}, auth_headers("https://other.example.com/o/r", config))

    def test_invalid_settings_do_not_expose_tokens(self) -> None:
        """Invalid settings and parser errors omit secret-bearing input from the message."""
        for raw in (
            '{"*": {token: "synthetic-secret"}}',
            '{git.example.com: {kind: 42, token: "synthetic-secret"}}',
            '{git.example.com: {unexpected: "synthetic-secret"}}',
            '{git.example.com: {token: "synthetic-secret"}',
            '["synthetic-secret"]',
        ):
            with pytest.raises((ValueError, TypeError)) as error:
                parse_hosts(raw)
            self.assertNotIn("synthetic-secret", str(error.value))

    def test_env_configuration(self) -> None:
        """BuilderConfig reads YAML from the actual env interface."""
        from environs import Env  # noqa: PLC0415

        from src.config import BuilderConfig  # noqa: PLC0415

        env = {
            "GITHUB_PAT": "synthetic-github-pat",
            "GITLAB_PAT": "synthetic-gitlab-pat",
            "GIT_HOSTS": '{git.example.com: {kind: gitlab, token: "synthetic-token"}, github.com: {token: ""}}',
        }
        with patch.dict("os.environ", env):
            config = BuilderConfig(Env())
        for token in (config.github_pat, config.gitlab_pat, config.git_hosts["git.example.com"].token):
            self.assertIsInstance(token, SecretStr)
            self.assertEqual("**********", str(token))
            self.assertNotIn("synthetic", repr(token))
        self.assertEqual({}, auth_headers("https://github.com/o/r", config))
        github_headers = auth_headers("https://api.github.com/x", config)
        self.assertEqual({"Authorization": "Bearer synthetic-github-pat"}, github_headers)
        self.assertEqual({"PRIVATE-TOKEN": "synthetic-gitlab-pat"}, auth_headers("https://gitlab.com/api/v4/x", config))
        self.assertEqual({"PRIVATE-TOKEN": "synthetic-token"}, auth_headers("https://git.example.com/api/v4/x", config))

    def test_multiline_dotenv(self) -> None:
        """Quoted multiline dotenv YAML reaches the same parser intact."""
        from io import StringIO  # noqa: PLC0415

        from dotenv import dotenv_values  # noqa: PLC0415

        values = dotenv_values(stream=StringIO(dedent("""\
            GIT_HOSTS='
            git.example.com:
              kind: forgejo
              token: synthetic-token
            codeberg.org:
              token: synthetic-codeberg-token
            '
            """)))
        hosts = parse_hosts(values["GIT_HOSTS"] or "")
        self.assertEqual(HostKind.FORGEJO, hosts["git.example.com"].kind)
        self.assertEqual(SecretStr("synthetic-token"), hosts["git.example.com"].token)
        self.assertEqual(SecretStr("synthetic-codeberg-token"), hosts["codeberg.org"].token)

    def test_token_env_preserves_secret_characters(self) -> None:
        """Secret contents cannot change the YAML mapping and stay out of repr."""
        value = 'synthetic: "quoted"\n  other.example.com: {kind: gitlab}'
        with patch.dict("os.environ", {"GIT_EXAMPLE_COM_PAT": value}):
            hosts = parse_hosts("{git.example.com: {kind: forgejo, token_env: GIT_EXAMPLE_COM_PAT}}")
        self.assertEqual(["git.example.com"], list(hosts))
        self.assertEqual(SecretStr(value), hosts["git.example.com"].token)
        self.assertNotIn(value, repr(hosts))

    def test_token_env_rejects_missing_empty_and_conflicts(self) -> None:
        """Missing secret references and ambiguous credentials fail without exposing secrets."""
        with (
            patch.dict("os.environ", {}, clear=True),
            pytest.raises(ValueError, match="GIT_EXAMPLE_COM_PAT is missing or empty"),
        ):
            parse_hosts("{git.example.com: {token_env: GIT_EXAMPLE_COM_PAT}}")
        with (
            patch.dict("os.environ", {"GIT_EXAMPLE_COM_PAT": ""}),
            pytest.raises(ValueError, match="is missing or empty"),
        ):
            parse_hosts("{git.example.com: {token_env: GIT_EXAMPLE_COM_PAT}}")
        with pytest.raises(ValueError, match="both token and token_env"):
            parse_hosts("{git.example.com: {token: synthetic-secret, token_env: GIT_EXAMPLE_COM_PAT}}")

    def test_token_env_uses_scoped_authentication(self) -> None:
        """Resolved secrets reach only the exact configured authority."""
        config = _config()
        with patch.dict("os.environ", {"GIT_EXAMPLE_COM_PAT": "synthetic-secret"}):
            config.git_hosts = parse_hosts("{git.example.com: {kind: gitlab, token_env: GIT_EXAMPLE_COM_PAT}}")
        self.assertEqual(
            {"PRIVATE-TOKEN": "synthetic-secret"},
            auth_headers("https://git.example.com/api/v4/x", config),
        )
        self.assertEqual({}, auth_headers("https://other.example.com/file", config))
