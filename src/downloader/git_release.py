"""Git host release downloader."""

from typing import Any, Self

from loguru import logger

from src.downloader.download import Downloader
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
        source = app.download_source.strip()
        host = host_for(source, self.config)
        release = host.release() if host else None
        download_url = release.asset(".*apk") if release else source
        file_name = self._download_apk(download_url, f"{app.app_name}.apk")
        if release is not None:
            update_changelog(source, release)
        return file_name, download_url
