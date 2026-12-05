"""Codeberg release API."""

from src.githosts.base import HostKind
from src.githosts.forgejo import ForgejoHost


class CodebergHost(ForgejoHost):
    """Codeberg, which runs Forgejo."""

    kind = HostKind.CODEBERG
