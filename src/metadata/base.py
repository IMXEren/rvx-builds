"""Release metadata of patching resources."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Self
lazy from collections.abc import Iterable

lazy from src.githosts import HostKind, Release


@dataclass(unsafe_hash=True)
class SourceMetadata:
    """Release metadata of a resource from any git host."""

    name: str
    """Repository path, like ``owner/repo`` or ``group/subgroup/project``."""
    tag: str
    """Release tag name."""
    body: str
    """Release description / changelog body."""
    html_url: str
    """Public URL of the release."""
    published_at: datetime
    """When the release was published."""
    source_type: HostKind
    """Which git host kind this metadata came from."""

    @classmethod
    def from_release(cls, release: Release) -> Self:
        """Create metadata from a git host release."""
        published_at = datetime.fromisoformat(release.published_at).astimezone(UTC)
        return cls(release.repo, release.tag, release.body, release.html_url, published_at, release.kind)

    def get_release_date(self) -> str:
        """Return the release date formatted as ``"Month DD, YYYY, HH:MM:SS UTC"``."""
        return self.published_at.strftime("%B %d, %Y, %H:%M:%S UTC")

    def to_dict(self) -> dict[str, object]:
        """Serialize metadata to a JSON-safe dictionary."""
        return {
            "name": self.name,
            "tag": self.tag,
            "body": self.body,
            "html_url": self.html_url,
            "published_at": self.published_at.isoformat(),
            "source_type": self.source_type.value,
        }

    @staticmethod
    def sort_by_latest_release(items: Iterable[SourceMetadata]) -> list[SourceMetadata]:
        """Sort metadata items by release date, latest first."""
        return sorted(items, key=lambda m: m.published_at, reverse=True)
