"""Git hosts whose repository URLs resolve to release assets through the host's API."""

from src.githosts.base import (
    DEFAULT_HOSTS,
    ORG_HOSTS,
    PROD_HOSTS,
    GitHost,
    HostKind,
    HostSettings,
    Release,
    auth_headers,
    host_kind,
    parse_hosts,
)
from src.githosts.codeberg import CodebergHost
from src.githosts.forgejo import ForgejoHost
from src.githosts.gitea import GiteaHost
from src.githosts.github import GithubHost
from src.githosts.gitlab import GitlabHost

HOSTS: dict[HostKind, type[GitHost]] = {
    HostKind.GITHUB: GithubHost,
    HostKind.GITLAB: GitlabHost,
    HostKind.GITEA: GiteaHost,
    HostKind.FORGEJO: ForgejoHost,
    HostKind.CODEBERG: CodebergHost,
}


def host_for(url: str, config: HostSettings) -> GitHost | None:
    """Resolve a repository URL through a known git host."""
    url = url.strip()
    kind = host_kind(url, config)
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
