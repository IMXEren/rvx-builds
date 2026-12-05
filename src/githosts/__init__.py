"""Git hosts whose repository URLs resolve to release assets through the host's API."""

from src.githosts.base import (
    DEFAULT_HOSTS,
    ORG_HOSTS,
    PROD_HOSTS,
    GitHost,
    HostKind,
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
lazy from src.config import RevancedConfig

HOSTS: dict[HostKind, type[GitHost]] = {
    HostKind.GITHUB: GithubHost,
    HostKind.GITLAB: GitlabHost,
    HostKind.GITEA: GiteaHost,
    HostKind.FORGEJO: ForgejoHost,
    HostKind.CODEBERG: CodebergHost,
}


def host_for(url: str, config: RevancedConfig) -> GitHost | None:
    """Return the git host a URL points at, or None when it is not a git host."""
    kind = host_kind(url, config)
    return HOSTS[kind](url.strip(), config) if kind else None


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
