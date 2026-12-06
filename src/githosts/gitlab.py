"""GitLab release API."""

import re
from enum import Enum
from typing import Any, Self
from urllib.parse import quote, unquote
lazy from collections.abc import Iterator

from src.exceptions import DownloadError
from src.githosts.base import FILE_SUFFIXES, GitHost, HostKind, Release

MIN_PROJECT_SEGMENTS = 2  # namespace/project
RELEASE_VALUE_POSITION = 2  # Release path values begin after the `releases/<kind>` prefix.


class ReleaseChannel(Enum):
    """Channel selectors are not tag names."""

    STABLE = "latest"
    PUBLISHED = "latest-prerelease"


LATEST_RELEASE = ReleaseChannel.STABLE
LATEST_PRERELEASE = ReleaseChannel.PUBLISHED
PAGE_SIZE = 100
PRERELEASE_PATTERN = re.compile(
    r"(^|[-._])(dev|alpha|beta|rc|pre|preview|snapshot|nightly)([-._\d]|$)",
    re.IGNORECASE,
)


class GitlabHost(GitHost):
    """GitLab and self-hosted GitLab."""

    kind = HostKind.GITLAB

    def is_release_source(self: Self) -> bool:
        """Separate nested project URLs and release pages from file endpoints."""
        project, tail = self._split_segments()
        if len(project) < MIN_PROJECT_SEGMENTS or project[0] == "api":
            return False
        if tail:
            if tail[:3] == ["releases", "permalink", "latest"]:
                return len(tail) == RELEASE_VALUE_POSITION + 1
            return tail[0] == "releases" and tail[RELEASE_VALUE_POSITION : RELEASE_VALUE_POSITION + 1] != ["downloads"]
        if "-" in self.segments:
            return False
        return not project[-1].lower().endswith(FILE_SUFFIXES)

    def project_and_ref(self: Self) -> tuple[str, str | ReleaseChannel]:
        """Split the URL into the project path and the release reference."""
        project, release_segments = self._split_segments()
        if len(project) < MIN_PROJECT_SEGMENTS:
            msg = f"Invalid GitLab URL format: {self.url}"
            raise DownloadError(msg)
        return "/".join(project), self._release_ref(release_segments)

    def _split_segments(self: Self) -> tuple[list[str], list[str]]:
        """Split project segments from UI (`/-/releases`) or GitHub-like (`/releases`) release segments."""
        if "-" in self.segments:
            marker = self.segments.index("-")
            return self.segments[:marker], self.segments[marker + 1 :]
        if "releases" in self.segments[MIN_PROJECT_SEGMENTS:]:
            marker = self.segments.index("releases", MIN_PROJECT_SEGMENTS)
            return self.segments[:marker], self.segments[marker:]
        return self.segments, []

    @staticmethod
    def _release_ref(release_segments: list[str]) -> str | ReleaseChannel:
        """Map UI release path segments onto the release API reference."""
        if not release_segments or release_segments[0] != "releases" or len(release_segments) == 1:
            return LATEST_RELEASE
        release_ref = release_segments[1]
        if release_ref == "permalink" and release_segments[RELEASE_VALUE_POSITION : RELEASE_VALUE_POSITION + 1] == [
            "latest",
        ]:
            return LATEST_RELEASE
        if release_ref == "latest":
            return LATEST_RELEASE
        if release_ref == LATEST_PRERELEASE.value:
            return LATEST_PRERELEASE
        if release_ref == "tag" and len(release_segments) > RELEASE_VALUE_POSITION:
            return unquote("/".join(release_segments[RELEASE_VALUE_POSITION:]))
        return unquote("/".join(release_segments[1:]))

    def release_api_url(self: Self) -> str:
        """Return the release listing for latest selectors or the tagged release endpoint."""
        project, release_ref = self.project_and_ref()
        base = f"{self.origin}/api/v4/projects/{quote(project, safe='')}/releases"
        if isinstance(release_ref, ReleaseChannel):
            return f"{base}?order_by=released_at&sort=desc&per_page={PAGE_SIZE}"
        return f"{base}/{quote(release_ref, safe='')}"

    def release(self: Self) -> Release:
        """Return the release the URL selects."""
        project, release_ref = self.project_and_ref()
        if isinstance(release_ref, ReleaseChannel):
            data = self._latest_release(include_prereleases=release_ref == LATEST_PRERELEASE)
        else:
            data = self._json(self.release_api_url())
        tag = str(data.get("tag_name", ""))
        links = data.get("_links")
        html_url = links.get("self") if isinstance(links, dict) else ""
        return Release(
            kind=self.kind,
            authority=self.authority,
            repo=project,
            tag=tag,
            body=str(data.get("description") or ""),
            html_url=str(html_url or f"{self.origin}/{project}/-/releases/{tag}"),
            published_at=str(data.get("released_at") or data.get("created_at") or ""),
            assets=tuple(_assets(data)),
        )

    def _latest_release(self: Self, *, include_prereleases: bool) -> dict[str, Any]:
        """Walk GitLab's date-ordered pages until a published channel candidate is found."""
        for page in self._pages(self.release_api_url()):
            for release in page:
                if not release.get("tag_name") or release.get("draft") or release.get("upcoming_release"):
                    continue
                if include_prereleases or not _is_prerelease(release):
                    return dict(release)
        channel = "published" if include_prereleases else "stable"
        msg = f"No {channel} GitLab releases found for {self.url}"
        raise DownloadError(msg, url=self.url)


def _is_prerelease(release: dict[str, Any]) -> bool:
    """Trust the provider's flag before inferring from the tag and title."""
    if "prerelease" in release:
        return bool(release["prerelease"])
    return any(PRERELEASE_PATTERN.search(str(release.get(field) or "")) for field in ("tag_name", "name"))


def _assets(data: dict[str, Any]) -> Iterator[tuple[str, str]]:
    """Yield release links and source archives, which external links may name better than their URL."""
    assets = data.get("assets")
    if not isinstance(assets, dict):
        return
    for link in assets.get("links", []):
        if isinstance(link, dict) and (url := link.get("direct_asset_url") or link.get("url")):
            yield str(link.get("name", "")), str(url)
    for source in assets.get("sources", []):
        if isinstance(source, dict) and source.get("url"):
            yield str(source.get("format", "")), str(source["url"])
