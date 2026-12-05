"""GitHub and GitHub Enterprise release APIs."""

from src.githosts.base import HostKind
from src.githosts.shared import GithubReleaseHost


class GithubHost(GithubReleaseHost):
    """GitHub and GitHub Enterprise."""

    kind = HostKind.GITHUB
