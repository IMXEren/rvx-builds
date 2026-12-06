"""GitHub and GitHub Enterprise release APIs."""

from typing import Self

from src.githosts.base import HostKind
from src.githosts.shared import GithubReleaseHost


class GithubHost(GithubReleaseHost):
    """GitHub and GitHub Enterprise."""

    kind = HostKind.GITHUB

    def _api_root(self: Self) -> str:
        """GitHub Enterprise serves its REST API under `/api/v3`."""
        return "https://api.github.com" if self.authority == "github.com" else f"{self.origin}/api/v3"
