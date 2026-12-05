"""Git host kinds, release model and token scoping."""

import json
import os
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import StrEnum
from functools import cache
from pathlib import Path
from typing import Any, ClassVar, Self, cast
from urllib.parse import urlsplit

import requests
from loguru import logger
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from src.exceptions import DownloadError
from src.githosts.rate_limit import request_with_rate_limit
lazy from src.config import BuilderConfig
lazy from src.utils import handle_request_response, request_timeout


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
    token: str | None = field(default=None, repr=False)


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


def _host_token(settings: dict[str, Any]) -> str | None:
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
    return token


@cache
def registry_hosts() -> dict[str, str]:
    """Load the reviewed host registry once per process."""
    return cast("dict[str, str]", json.loads(Path(__file__).with_name("registry.json").read_text(encoding="utf-8")))


def host_kind(url: str, config: BuilderConfig) -> HostKind | None:
    """Return the release API kind of the host a URL points at, or None when it is not a git host."""
    parts = urlsplit(url.strip())
    if parts.scheme not in {"http", "https"}:
        return None
    authority = parts.netloc.lower()
    settings = config.git_hosts.get(authority)
    if kind := (settings.kind if settings else None) or DEFAULT_HOSTS.get(authority):
        return kind
    kind_name = registry_hosts().get(authority)
    return HostKind(kind_name) if kind_name is not None and kind_name in HostKind else None


def auth_headers(url: str, config: BuilderConfig) -> dict[str, str]:
    """Return the token header for a URL, sending each token only to the authority it is configured for."""
    authority = urlsplit(url).netloc.lower()
    default_tokens = {
        "github.com": config.github_pat,
        "api.github.com": config.github_pat,
        "gitlab.com": config.gitlab_pat,
    }
    settings = config.git_hosts.get(authority)
    token = settings.token if settings and settings.token is not None else default_tokens.get(authority)
    if not token:
        return {}
    if host_kind(url, config) is HostKind.GITLAB:
        return {"PRIVATE-TOKEN": token}
    return {"Authorization": f"Bearer {token}"}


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

    def __init__(self: Self, url: str, config: BuilderConfig) -> None:
        parts = urlsplit(url)
        self.url = url
        self.config = config
        self.authority = parts.netloc.lower()
        self.origin = f"{parts.scheme}://{parts.netloc}"
        self.segments = [segment for segment in parts.path.split("/") if segment]

    @abstractmethod
    def release(self: Self) -> Release:
        """Return the release the URL selects."""

    def _get(self: Self, api_url: str) -> requests.Response:
        """Request a release API URL with the host's token."""
        headers = {"Accept": "application/json", **auth_headers(api_url, self.config)}
        response = request_with_rate_limit(
            api_url,
            lambda: requests.get(api_url, headers=headers, timeout=request_timeout),
        )
        handle_request_response(response, api_url)
        return response

    def _json(self: Self, api_url: str) -> Any:
        """Return the JSON body of a release API URL."""
        return self._get(api_url).json()
