"""Git hosts whose repository URLs resolve to release assets through the host's API."""

from urllib.parse import urlsplit

from src.githosts.base import (
    DEFAULT_HOSTS,
    FILE_SUFFIXES,
    ORG_HOSTS,
    PROD_HOSTS,
    GitHost,
    HostKind,
    HostSettings,
    Release,
    auth_headers,
    host_kind,
    parse_hosts,
    registry_hosts,
)
from src.githosts.codeberg import CodebergHost
from src.githosts.forgejo import ForgejoHost
from src.githosts.gitea import GiteaHost
from src.githosts.github import GithubHost
from src.githosts.gitlab import GitlabHost
from src.githosts.probe import probe_kind

HOSTS: dict[HostKind, type[GitHost]] = {
    HostKind.GITHUB: GithubHost,
    HostKind.GITLAB: GitlabHost,
    HostKind.GITEA: GiteaHost,
    HostKind.FORGEJO: ForgejoHost,
    HostKind.CODEBERG: CodebergHost,
}


def _probe_repository(url: str, config: HostSettings) -> HostKind | None:
    parts = urlsplit(url)
    authority = parts.netloc.lower()
    if (
        parts.scheme not in {"https", "http"}
        or not authority
        or parts.username is not None
        or parts.query
        or authority in registry_hosts()
        or parts.path.rstrip("/").lower().endswith(FILE_SUFFIXES)
    ):
        return None
    if not (GithubHost(url, config).is_release_source() or GitlabHost(url, config).is_release_source()):
        return None
    return probe_kind(f"{parts.scheme}://{authority}")


def host_for(url: str, config: HostSettings) -> GitHost | None:
    """Resolve a repository URL, probing only if the host is unknown."""
    url = url.strip()
    kind = host_kind(url, config) or _probe_repository(url, config)
    if kind is None:
        return None
    host = HOSTS[kind](url, config)
    return host if host.is_release_source() else None


__all__ = [
    "DEFAULT_HOSTS",
    "HOSTS",
    "ORG_HOSTS",
    "PROD_HOSTS",
    "CodebergHost",
    "ForgejoHost",
    "GitHost",
    "GiteaHost",
    "GithubHost",
    "GitlabHost",
    "HostKind",
    "Release",
    "auth_headers",
    "host_for",
    "host_kind",
    "parse_hosts",
]
