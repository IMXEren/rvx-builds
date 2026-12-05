"""GitLab release API."""

from typing import Any, Self
from urllib.parse import quote
lazy from collections.abc import Iterator

from loguru import logger

from src.exceptions import DownloadError
from src.githosts.base import GitHost, HostKind, Release

MIN_PROJECT_SEGMENTS = 2  # namespace/project
RELEASE_VALUE_POSITION = 2  # Release path values begin after the `releases/<kind>` prefix.
LATEST_RELEASE = "permalink/latest"
# GitHub-compatible syntax, though GitLab has no prerelease flag.
LATEST_PRERELEASE = "latest-prerelease"


class GitlabHost(GitHost):
    """GitLab and self-hosted GitLab."""

    kind = HostKind.GITLAB

    def project_and_ref(self: Self) -> tuple[str, str]:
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
        if "releases" in self.segments:
            marker = self.segments.index("releases")
            return self.segments[:marker], self.segments[marker:]
        return self.segments, []

    @staticmethod
    def _release_ref(release_segments: list[str]) -> str:
        """Map UI release path segments onto the release API reference."""
        if not release_segments or release_segments[0] != "releases" or len(release_segments) == 1:
            return LATEST_RELEASE
        release_ref = release_segments[1]
        if release_ref == "permalink" and release_segments[RELEASE_VALUE_POSITION : RELEASE_VALUE_POSITION + 1] == [
            "latest",
        ]:
            return LATEST_RELEASE
        if release_ref in {"latest", LATEST_PRERELEASE}:
            if release_ref == LATEST_PRERELEASE:
                logger.info("GitLab releases do not expose a prerelease flag; selecting the latest release by date.")
            return LATEST_RELEASE
        if release_ref == "tag" and len(release_segments) > RELEASE_VALUE_POSITION:
            return "/".join(release_segments[RELEASE_VALUE_POSITION:])
        return "/".join(release_segments[1:])

    def release_api_url(self: Self) -> str:
        """Return the release API URL for the latest or a tagged release."""
        project, release_ref = self.project_and_ref()
        ref = release_ref if release_ref == LATEST_RELEASE else quote(release_ref, safe="")
        return f"{self.origin}/api/v4/projects/{quote(project, safe='')}/releases/{ref}"

    def release(self: Self) -> Release:
        """Return the release the URL selects."""
        project, _ = self.project_and_ref()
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
