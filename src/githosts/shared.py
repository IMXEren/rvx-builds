"""Shared GitHub-shaped release API used by GitHub, Gitea and Forgejo."""

from typing import Self
from urllib.parse import quote, unquote

from loguru import logger

from src.exceptions import DownloadError
from src.githosts.base import GitHost, Release


class GithubReleaseHost(GitHost):
    """Shared GitHub-shaped release API."""

    page_size_param = "per_page"
    # The API maximum, so skipping drafts costs as few requests as possible.
    page_size = 100

    def _api_root(self: Self) -> str:
        """Return the API root, which GitHub Enterprise serves under `/api/v3`."""
        return "https://api.github.com" if self.authority == "github.com" else f"{self.origin}/api/v3"

    def release(self: Self) -> Release:
        """Return the tagged, latest or latest-including-prerelease release of the repository URL."""
        if len(self.segments) < 2:  # noqa: PLR2004 - owner and repository
            msg = f"Invalid {self.kind} repository URL: {self.url}"
            raise DownloadError(msg)
        repo = f"{self.segments[0]}/{self.segments[1].removesuffix('.git')}"
        repo_api = f"{self._api_root()}/repos/{repo}"
        if self.segments[3:4] == ["latest-prerelease"]:
            logger.info(f"Including pre-releases/beta for {repo} selection.")
            tag: str | None = self._latest_published_tag(repo_api)
        else:
            tag = "/".join(self.segments[4:]) if self.segments[2:4] == ["releases", "tag"] else None
            if tag:
                tag = unquote(tag)
        data = self._json(f"{repo_api}/releases/" + (f"tags/{quote(tag, safe='')}" if tag else "latest"))
        return Release(
            kind=self.kind,
            authority=self.authority,
            repo=repo,
            tag=str(data["tag_name"]),
            body=str(data.get("body") or ""),
            html_url=str(data["html_url"]),
            published_at=str(data["published_at"]),
            assets=tuple((str(a["name"]), str(a["browser_download_url"])) for a in data.get("assets") or []),
        )

    def _latest_published_tag(self: Self, repo_api: str) -> str:
        """Return the newest published tag, pre-releases included.

        The API has no "latest including pre-releases" endpoint, so the listing is walked newest-first.
        """
        first_page = f"{repo_api}/releases?{self.page_size_param}={self.page_size}"
        api_url: str | None = first_page
        while api_url:
            response = self._get(api_url)
            # Drafts have no published tag.
            published = next((release for release in response.json() if not release["draft"]), None)
            if published is not None:
                return str(published["tag_name"])
            api_url = response.links.get("next", {}).get("url")
        msg = f"No published releases found for {repo_api}"
        raise DownloadError(msg, url=first_page)
