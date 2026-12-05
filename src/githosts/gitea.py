"""Gitea release API."""

from typing import Self

from src.githosts.base import HostKind
from src.githosts.shared import GithubReleaseHost


class GiteaHost(GithubReleaseHost):
    """Gitea's GitHub-shaped releases under `/api/v1`."""

    kind = HostKind.GITEA
    page_size_param = "limit"
    page_size = 50

    def _api_root(self: Self) -> str:
        """Return the API root."""
        return f"{self.origin}/api/v1"
