"""Git host release downloader."""

import re
from typing import Any, Self
lazy from collections.abc import Collection

from loguru import logger

from src.apks.variant_sorter import Arch, VariantSorter
from src.downloader.download import Downloader
from src.exceptions import DownloadError
from src.githosts import host_for
from src.utils import update_changelog
lazy from src.app import APP
lazy from src.githosts import Release

# Excludes checksums and signatures such as `app.apk.sha256`.
_APK_ASSET = re.compile(r"\.(?:apk[ms]?|xapk)(?:$|\?)", re.IGNORECASE)
_ASSET_ABIS = (
    (Arch.ARM64_V8A, r"arm64(?:[-_]v8a)?|aarch64"),
    (Arch.ARMEABI_V7A, r"arm(?:eabi)?[-_]?v7a?"),
    (Arch.X86_64, r"x86[-_]64|x64"),
    (Arch.X86, r"x86(?![-_]64)"),
    (Arch.UNIVERSAL, r"universal|noarch"),
)


def _asset_archs(label: str) -> set[Arch]:
    """Return the ABIs an asset name mentions."""
    return {
        arch
        for arch, pattern in _ASSET_ABIS
        if re.search(rf"(?<![a-z0-9])(?:{pattern})(?![a-z0-9])", label, re.IGNORECASE)
    }


def _apk_url(release: Release, target_abis: Collection[str]) -> str:
    """Return the first APK asset, or the one covering the most requested ABIs by its name."""
    assets = [(name, url) for name, url in release.assets if _APK_ASSET.search(name) or _APK_ASSET.search(url)]
    if not assets:
        return release.asset(".*apk")
    if not target_abis:
        return assets[0][1]

    ranked: list[tuple[tuple[int, bool], str]] = []
    for name, url in assets:
        archs = _asset_archs(f"{name} {url.rsplit('/', 1)[-1]}")
        # Unlabelled assets stay eligible because their ABIs are checked after download.
        if archs and not VariantSorter.supports(archs, target_abis):
            continue
        universal = Arch.UNIVERSAL in archs
        covered = len(target_abis) if universal else len(archs.intersection(target_abis))
        ranked.append(((covered, not universal), url))
    if not ranked:
        msg = f"No APK of {release.key} {release.tag} matches requested ABIs {', '.join(target_abis)}"
        raise DownloadError(msg, url=release.html_url)
    return max(ranked, key=lambda candidate: candidate[0])[1]


class GitRelease(Downloader):
    """Downloads an app's APK from the latest release of its git host repository."""

    def latest_version(self: Self, app: APP, **kwargs: Any) -> tuple[str, str]:
        """Download the release APK that fits the requested ABIs."""
        if self.config.dry_run:
            logger.debug(f"Skipping download of {app.app_name}. File already exists or dry running.")
            return app.app_name, f"local://{app.app_name}"
        source = app.download_source.strip()
        host = host_for(source, self.config)
        release = host.release() if host else None
        download_url = _apk_url(release, app.target_abis or ()) if release else source
        file_name = self._download_apk(download_url, f"{app.app_name}.apk")
        if release is not None:
            update_changelog(source, release)
        return file_name, download_url
