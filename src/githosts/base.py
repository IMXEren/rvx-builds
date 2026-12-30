"""Git host kinds, release model and token scoping."""

import json
import os
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import StrEnum
from functools import cache, partial
from http import HTTPStatus
from pathlib import Path
from typing import Any, ClassVar, Final, Protocol, Self, cast
from urllib.parse import urljoin, urlsplit
lazy from collections.abc import Iterator, Mapping

from curl_cffi import requests
from loguru import logger
from requests.utils import parse_header_links
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from src.exceptions import DownloadError, ScrapingError
from src.githosts.rate_limit import request_with_rate_limit
from src.structs.secret import SecretStr
lazy from src.githosts.probe import detected_kind

API_TIMEOUT = 60
IMPERSONATE: Final = "chrome"
MAX_REDIRECTS = 5
REDIRECT_STATUSES = {301, 302, 303, 307, 308}
FILE_SUFFIXES = (".apk", ".apkm", ".apks", ".xapk", ".jar", ".rvp", ".mpp", ".reseam", ".exe", ".zip")


def _origin(url: str) -> tuple[str, str | None, int | None]:
    parts = urlsplit(url)
    if parts.username is not None:
        msg = "Origin URL must not include user information"
        raise ValueError(msg)
    port = parts.port
    if port is None:
        port = {"https": 443, "http": 80}.get(parts.scheme)
    return parts.scheme, parts.hostname, port


def same_origin(first: str, second: str) -> bool:
    """Compare HTTP origins using their effective ports."""
    try:
        return _origin(first) == _origin(second)
    except ValueError:
        return False


class HostKind(StrEnum):
    """Release APIs a git host can speak."""

    GITHUB = "github"
    GITLAB = "gitlab"
    GITEA = "gitea"
    # Forgejo forked Gitea and Codeberg runs Forgejo. Both speak Gitea's API today but get their own kind
    # so a later divergence only needs a new host class.
    FORGEJO = "forgejo"
    CODEBERG = "codeberg"


PROD_HOSTS = {
    "github.com": HostKind.GITHUB,
    "gitlab.com": HostKind.GITLAB,
    "gitea.com": HostKind.GITEA,
    "codeberg.org": HostKind.CODEBERG,
}

ORG_HOSTS = {
    "git.reseam.app": HostKind.FORGEJO,
}

DEFAULT_HOSTS = PROD_HOSTS | ORG_HOSTS


@dataclass(frozen=True, slots=True)
class HostConfig:
    """Explicit settings for one authority."""

    kind: HostKind | None = None
    token: SecretStr | None = field(default=None, repr=False)


class HostSettings(Protocol):
    """The builder configuration fields used by the release client."""

    @property
    def github_pat(self) -> SecretStr | None:
        """Default GitHub credential."""
        ...

    @property
    def gitlab_pat(self) -> SecretStr | None:
        """Default GitLab credential."""
        ...

    @property
    def git_hosts(self) -> Mapping[str, HostConfig]:
        """Host overrides by authority."""
        ...


def parse_hosts(raw: str) -> dict[str, HostConfig]:
    """Parse inline YAML without exposing token values in validation errors."""
    try:
        data = YAML(typ="safe").load(raw)
    except YAMLError:
        msg = "GIT_HOSTS must be a YAML mapping of authorities to kind/token settings"
        raise ValueError(msg) from None
    if data is None:
        return {}
    if not isinstance(data, dict):
        msg = "GIT_HOSTS must be a YAML mapping"
        raise TypeError(msg)
    hosts: dict[str, HostConfig] = {}
    for name, settings in data.items():
        if not isinstance(name, str) or not isinstance(settings, dict):
            msg = "GIT_HOSTS entries must map authority strings to kind/token settings"
            raise TypeError(msg)
        authority = name.strip().lower()
        parsed = urlsplit(f"https://{authority}")
        if not authority or parsed.netloc != authority or parsed.username or parsed.password or "*" in authority:
            msg = "GIT_HOSTS keys must be exact authorities without credentials or wildcards"
            raise ValueError(msg)
        hosts[authority] = _host_settings(settings)
    return hosts


def _host_settings(settings: dict[str, Any]) -> HostConfig:
    """Validate one host's optional settings."""
    if settings.keys() - {"kind", "token", "token_env"}:
        msg = "GIT_HOSTS settings only accept kind, token and token_env"
        raise ValueError(msg)
    kind = settings.get("kind")
    token = _host_token(settings)
    if kind is not None and not isinstance(kind, str):
        msg = "GIT_HOSTS kind must be a string"
        raise TypeError(msg)
    if kind is not None:
        if kind.lower() not in HostKind:
            msg = f"GIT_HOSTS kind must be one of {', '.join(HostKind)}"
            raise ValueError(msg)
        kind = HostKind(kind.lower())
    return HostConfig(kind=kind, token=token)


def _host_token(settings: dict[str, Any]) -> SecretStr | None:
    """Resolve secret references only after parsing YAML."""
    if "token" in settings and "token_env" in settings:
        msg = "GIT_HOSTS cannot specify both token and token_env"
        raise ValueError(msg)
    token = settings.get("token")
    variable = settings.get("token_env")
    if "token_env" in settings:
        if not isinstance(variable, str) or not variable or not variable.isidentifier():
            msg = "GIT_HOSTS token_env must name an environment variable"
            raise ValueError(msg)
        token = os.environ.get(variable)
        if not token:
            msg = f"GIT_HOSTS token_env variable {variable} is missing or empty"
            raise ValueError(msg)
    if token is not None and not isinstance(token, str):
        msg = "GIT_HOSTS token must be a string"
        raise TypeError(msg)
    return SecretStr(token) if token is not None else None


@cache
def registry_hosts() -> dict[str, str]:
    """Load the reviewed host registry once per process."""
    return cast("dict[str, str]", json.loads(Path(__file__).with_name("registry.json").read_text(encoding="utf-8")))


def host_kind(url: str, config: HostSettings) -> HostKind | None:
    """Look up a release API kind without probing or sending credentials."""
    parts = urlsplit(url.strip())
    if parts.scheme not in {"http", "https"}:
        return None
    authority = parts.netloc.lower()
    settings = config.git_hosts.get(authority)
    if kind := (settings.kind if settings else None) or DEFAULT_HOSTS.get(authority):
        return kind
    kind_name = registry_hosts().get(authority)
    if kind_name is not None:
        return HostKind(kind_name) if kind_name in HostKind else None
    return detected_kind(f"{parts.scheme}://{authority}")


def auth_headers(url: str, config: HostSettings) -> dict[str, str]:
    """Return the token header for a URL, sending each token only to the authority it is configured for."""
    parts = urlsplit(url)
    if parts.scheme != "https":
        return {}
    authority = parts.netloc.lower()
    default_tokens = {
        "github.com": config.github_pat,
        "api.github.com": config.github_pat,
        "gitlab.com": config.gitlab_pat,
    }
    settings = config.git_hosts.get(authority)
    token = settings.token if settings and settings.token is not None else default_tokens.get(authority)
    if token is None or not (raw := token.get_secret_value()):
        return {}
    if host_kind(url, config) is HostKind.GITLAB:
        return {"PRIVATE-TOKEN": raw}
    return {"Authorization": f"Bearer {raw}"}


@dataclass(frozen=True, slots=True)
class Release:
    """A repository release in one shape for every host."""

    kind: HostKind
    authority: str
    # Repository path, like `owner/repo` or `group/subgroup/project`.
    repo: str
    tag: str
    body: str
    html_url: str
    published_at: str
    # Asset names and download URLs.
    assets: tuple[tuple[str, str], ...]

    @property
    def key(self: Self) -> str:
        """Return the changelog key, which names the host for repositories outside github.com."""
        return self.repo if self.authority == "github.com" else f"{self.authority}/{self.repo}"

    def asset(self: Self, assets_filter: str) -> str:
        """Return the download URL of the first asset whose URL or name matches the filter."""
        try:
            pattern = re.compile(assets_filter)
        except re.error as e:
            msg = f"Invalid regex {assets_filter} pattern provided."
            raise DownloadError(msg) from e
        for name, url in self.assets:
            if pattern.search(url) or pattern.search(name):
                logger.debug(f"Found {name} to be downloaded from {url}")
                return url
        msg = f"No asset of {self.key} {self.tag} matches {assets_filter}"
        raise DownloadError(msg, url=self.html_url)


class GitHost(ABC):
    """A repository URL on a git host, resolved through the host's release API."""

    kind: ClassVar[HostKind]

    def __init__(self: Self, url: str, config: HostSettings) -> None:
        parts = urlsplit(url)
        self.url = url
        self.config = config
        self.authority = parts.netloc.lower()
        self.origin = f"{parts.scheme}://{parts.netloc}"
        self.segments = [segment for segment in parts.path.split("/") if segment]

    @abstractmethod
    def release(self: Self) -> Release:
        """Return the release the URL selects."""

    @abstractmethod
    def is_release_source(self: Self) -> bool:
        """Whether this URL selects a repository release rather than a file."""

    @staticmethod
    def _same_api_origin(api_url: str, link: str) -> str:
        target = urljoin(api_url, link)
        if not same_origin(api_url, target):
            msg = "Release API link leaves the API origin"
            raise DownloadError(msg, url=api_url)
        return target

    def _pages(self: Self, first_url: str) -> Iterator[Any]:
        url: str | None = first_url
        seen: set[str] = set()
        while url is not None:
            if url in seen:
                msg = "Repeated release API page"
                raise DownloadError(msg, url=url)
            seen.add(url)
            response = self._get(url)
            yield response.json()
            links = parse_header_links(response.headers.get("Link") or "")
            link = next((item["url"] for item in links if item.get("rel") == "next"), None)
            current = response.url if isinstance(response.url, str) else url
            url = self._same_api_origin(current, link) if link else None

    def _get(self: Self, api_url: str) -> requests.Response:
        """Follow only redirects within the release API origin."""
        headers = {"Accept": "application/json", **auth_headers(api_url, self.config)}
        url = api_url
        for _ in range(MAX_REDIRECTS + 1):
            response = request_with_rate_limit(
                url,
                partial(
                    requests.get,
                    url,
                    headers=headers,
                    timeout=API_TIMEOUT,
                    allow_redirects=False,
                    impersonate=IMPERSONATE,
                ),
            )
            if response.status_code == HTTPStatus.OK:
                return response
            link = response.headers.get("Location") if response.status_code in REDIRECT_STATUSES else None
            if not link:
                msg = f"Unable to fetch release metadata. Reason: {response.text}"
                raise ScrapingError(msg, url=url, response=response)
            response.close()
            url = self._same_api_origin(api_url, urljoin(url, link))
        msg = "Too many release API redirects"
        raise DownloadError(msg, url=api_url)

    def _json(self: Self, api_url: str) -> Any:
        """Return the JSON body of a release API URL."""
        return self._get(api_url).json()
