"""Forgejo release API."""

from src.githosts.base import HostKind
from src.githosts.gitea import GiteaHost


class ForgejoHost(GiteaHost):
    """Forgejo, which still serves Gitea's release API."""

    kind = HostKind.FORGEJO
