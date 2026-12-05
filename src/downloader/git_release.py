"""Git host release downloader."""

from typing import Any, Self

from loguru import logger

from src.downloader.download import Downloader
from src.exceptions import DownloadError
from src.githosts import host_for
from src.utils import update_changelog
lazy from src.app import APP


class GitRelease(Downloader):
    """Downloads an app's APK from the latest release of its git host repository."""

    def latest_version(self: Self, app: APP, **kwargs: Any) -> tuple[str, str]:
        """Download the first APK asset of the release the app source selects."""
        if self.config.dry_run:
            logger.debug(f"Skipping download of {app.app_name}. File already exists or dry running.")
            return app.app_name, f"local://{app.app_name}"
        host = host_for(app.download_source, self.config)
        if host is None:
            msg = f"{app.download_source} is not a git host repository"
            raise DownloadError(msg, url=app.download_source)
        release = host.release()
        update_changelog(release)
        download_url = release.asset(".*apk")
        self._download(download_url, file_name=app.app_name)
        return app.app_name, download_url
