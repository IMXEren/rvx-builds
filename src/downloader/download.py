"""Downloader Class."""

import os
import zipfile
from pathlib import Path
from queue import PriorityQueue
from shutil import copyfile
from time import perf_counter
from typing import Any, Self
from urllib.parse import urljoin, urlsplit
from uuid import uuid4

from loguru import logger
from tqdm import tqdm
lazy from curl_cffi import Response, Session

from src.apks.merge import merge_split_apks
from src.apks.repack import get_apk_version, repack_apks
from src.app import APP
from src.exceptions import DownloadError
from src.githosts import auth_headers
from src.githosts.base import MAX_REDIRECTS, REDIRECT_STATUSES, same_origin
from src.patchers import patcher_for
from src.signals import get_process_cancel_token
from src.utils import handle_request_response, implement_method, request_timeout, session
lazy from src.config import BuilderConfig

# Extensions that are always treated as split APK bundles and repacked when a device spec is available.
SPLIT_APK_EXTENSIONS = (".apkm", ".apks", ".xapk", ".zip")
_PREPARED_APKS = "prepared-apks"
_DIRECT_APKS = "direct-apks"


class Downloader(object):
    """Files downloader."""

    def __init__(self: Self, config: BuilderConfig) -> None:
        self._CHUNK_SIZE = 10485760
        self._QUEUE: PriorityQueue[tuple[float, str]] = PriorityQueue()
        self._QUEUE_LENGTH = 0
        self.config = config
        self.global_archs_priority: Any = None
        self.resolved_version: str | None = None

    @staticmethod
    def _existing_file_size(file_path: Path) -> int | None:
        """Return an existing artifact size when the final cache path is present."""
        # Returning None keeps the caller's branch explicit without overloading zero-byte files as "missing."
        if not file_path.exists():
            return None
        return file_path.stat().st_size

    @staticmethod
    def _existing_download_is_complete(existing_size: int | None, expected_size: int) -> bool:
        """Decide whether an existing artifact can be reused instead of redownloaded."""
        # Zero-byte files are always treated as broken because interrupted downloads commonly leave empty targets.
        if not existing_size:
            return False
        # Some endpoints omit content length, so a non-empty target is the best safe cache signal in that case.
        return not expected_size or existing_size == expected_size

    def _open_download(self: Self, url: str, client: Session, referer: str | None) -> Response:
        headers = {"Referer": referer} if referer else {}
        if urlsplit(url).path.lower().endswith((".rvp", ".mpp")):
            # Patch bundle endpoints can use content negotiation.
            headers["Accept"] = "application/octet-stream"
        credentials = auth_headers(url, self.config)
        if not credentials:
            return client.get(url, stream=True, headers=headers, timeout=request_timeout)
        for _ in range(MAX_REDIRECTS + 1):
            response = client.get(
                url,
                stream=True,
                headers=headers | credentials,
                timeout=request_timeout,
                allow_redirects=False,
            )
            link = response.headers.get("location") if response.status_code in REDIRECT_STATUSES else None
            if not link:
                return response
            response.close()
            target = urljoin(url, link)
            if urlsplit(target).scheme != "https":
                msg = "Authenticated download redirect requires HTTPS"
                raise DownloadError(msg, url=url)
            if not same_origin(url, target):
                credentials = {}
            url = target
        msg = "Too many authenticated download redirects"
        raise DownloadError(msg, url=url)

    def _download(
        self: Self,
        url: str,
        file_name: str,
        http_session: Session | None = None,
        *,
        referer: str | None = None,
    ) -> None:
        """Download a file from url to the configured temp folder.

        Parameters
        ----------
        url : str
            URL to download from.
        file_name : str
            Name of the file to save.
        http_session : Session | None
            Optional HTTP session to use for the request. Defaults to the shared
            plain requests.Session. Pass apkmirror_scraper for APKMirror URLs so
            that Cloudflare challenges are solved transparently.
        referer : str | None
            Download page URL when the source requires a Referer header.
        """
        if not url:
            msg = "No url provided to download"
            raise DownloadError(msg)
        # Resolve the final target once so existence, size checks, and atomic publishing all reference the same path.
        file_path = self.config.temp_folder.joinpath(file_name)
        if self.config.dry_run:
            logger.debug(f"Skipping download of {file_name} from {url}. Dry run is enabled.")
            return

        # Use the caller-supplied session (e.g. cloudscraper for APKMirror) or
        # fall back to the module-level plain requests session.
        effective_session = http_session if http_session is not None else session

        response = self._open_download(url, effective_session, referer)
        try:
            handle_request_response(response, url)
        except Exception:
            response.close()
            raise
        total = int(response.headers.get("content-length", 0))

        if not self.config.disable_caching:
            # An interrupted parallel worker can leave a partial artifact, so size must match before reuse.
            existing_size = self._existing_file_size(file_path)
            if self._existing_download_is_complete(existing_size, total):
                logger.debug(f"Skipping download of {file_name} from {url}. File already exists with expected size.")
                response.close()
                return
            if existing_size is not None:
                logger.warning(
                    f"Re-downloading {file_name} from {url}; "
                    f"existing size {existing_size} differs from expected {total}.",
                )
        elif file_path.exists():
            # DISABLE_CACHING means the caller wants a fresh artifact even when a same-sized file is already present.
            logger.debug(f"Ignoring cached {file_name} because caching is disabled.")

        logger.info(f"Trying to download {file_name} from {url}")
        self._QUEUE_LENGTH += 1
        start = perf_counter()
        bar = tqdm(
            desc=file_name,
            total=total,
            unit="iB",
            unit_scale=True,
            unit_divisor=1024,
            colour="green",
        )
        # Each worker writes to a unique temp file so another thread can never observe a half-written final artifact.
        partial_file_path = file_path.with_name(f".{file_path.name}.{uuid4().hex}.part")
        try:
            with partial_file_path.open("wb") as dl_file, bar:
                for chunk in response.iter_content(self._CHUNK_SIZE):
                    get_process_cancel_token().raise_if_cancelled()
                    size = dl_file.write(chunk)
                    bar.update(size)
            # Atomic replace publishes the completed download only after all bytes are written.
            partial_file_path.replace(file_path)
        except Exception:
            # Failed downloads should not poison the cache path for the next retry.
            partial_file_path.unlink(missing_ok=True)
            raise
        finally:
            # Closing the streamed response releases the connection after body copy or write failure.
            response.close()
        self._QUEUE.put((perf_counter() - start, file_name))
        logger.debug(f"Downloaded {file_name}")

    def extract_download_link(self: Self, page: str, app: str) -> tuple[str, str]:
        """Extract download link from web page."""
        raise NotImplementedError(implement_method)

    def specific_version(self: Self, app: APP, version: str) -> tuple[str, str]:
        """Function to download the specified version of app..

        :param app: Name of the application
        :param version: Version of the application to download
        :return: Version of downloaded apk
        """
        raise NotImplementedError(implement_method)

    def latest_version(self: Self, app: APP, **kwargs: Any) -> tuple[str, str]:
        """Function to download the latest version of app.

        :param app: Name of the application
        :return: Version of downloaded apk
        """
        raise NotImplementedError(implement_method)

    @staticmethod
    def _apk_content_suffix(file_path: Path) -> str | None:
        """Distinguish a standalone APK, a split container and an unrelated ZIP."""
        try:
            with zipfile.ZipFile(file_path) as archive:
                names = archive.namelist()
                if "AndroidManifest.xml" in names:
                    return ".apk"
                if any(name.endswith(".apk") for name in names):
                    return ".apks"
        except zipfile.BadZipFile:
            pass
        return None

    def _repack_if_needed(self: Self, file_name: str, suffix: str) -> str:
        """Always repack split APK bundle extensions when a device spec is available.

        Keep the filtered archive separate from the original, with its detected split suffix.
        """
        if not self.config.repack_split_apks:
            return file_name
        if suffix not in SPLIT_APK_EXTENSIONS or suffix == ".zip":
            return file_name
        if not self.config.device_spec.exists():
            logger.warning(f"device-spec.json file not found at {self.config.device_spec}")
            return file_name

        file_path = self.config.temp_folder / file_name
        if not file_path.exists():
            return file_name
        output = self._prepared_dir(file_name) / f"{file_path.name}-repack{suffix}"
        if repack_apks(file_path, self.config.temp_folder / output, self.config.device_spec):
            return str(output)
        logger.error(f"Failed to repack {file_name}")
        return file_name

    def _prepared_dir(self: Self, file_name: str) -> Path:
        directory = Path(file_name).parent
        if directory.name != _PREPARED_APKS:
            directory /= _PREPARED_APKS
        (self.config.temp_folder / directory).mkdir(parents=True, exist_ok=True)
        return directory

    def _copy_with_suffix(self: Self, file_name: str, suffix: str) -> str:
        output = self._prepared_dir(file_name) / (Path(file_name).name + suffix)
        copyfile(self.config.temp_folder / file_name, self.config.temp_folder / output)
        return str(output)

    def convert_to_apk(self: Self, file_name: str) -> str:
        """Merge split APKs without modifying the download or local input."""
        file_path = self.config.temp_folder / file_name
        if file_path.suffix.lower() == ".apk" and self._looks_like_patchable_apk(file_path):
            return file_name

        output = self._prepared_dir(file_name) / f"{file_path.name}-merged.apk"
        merge_split_apks(self.config.temp_folder / self.config.apk_editor, file_path, self.config.temp_folder / output)
        logger.info(f"Converted {file_name} to apk.")
        return str(output)

    @staticmethod
    def _looks_like_patchable_apk(file_path: Path) -> bool:
        """Distinguish a standalone APK from an archive of APKs."""
        try:
            with zipfile.ZipFile(file_path) as apk_zip:
                names = set(apk_zip.namelist())
        except zipfile.BadZipFile:
            # A non-zip `.apk` cannot be merged as an XAPK archive, so let the patcher report the bad input directly.
            return True
        return "AndroidManifest.xml" in names

    def _prepare_patch_input(self: Self, file_name: str, app: APP, *, local: bool = False) -> str:
        """Repack or merge APK inputs according to the selected patcher's input policy."""
        path = self.config.temp_folder / file_name
        suffix = path.suffix.lower()
        if suffix in {"", ".apk", ".zip"} and path.is_file():
            detected = self._apk_content_suffix(path)
            if detected == ".apk":
                return file_name if suffix == detected else self._copy_with_suffix(file_name, detected)
            suffix = detected or suffix

        file_name = self._repack_if_needed(file_name, suffix)
        if suffix in patcher_for(app.effective_cli_argsf).split_inputs:
            if Path(file_name).suffix.lower() == suffix:
                return file_name
            return self._copy_with_suffix(file_name, suffix)
        if local and suffix in {"", ".apk"}:
            return file_name if suffix else self._copy_with_suffix(file_name, ".apk")
        return self.convert_to_apk(file_name)

    def _local_apk_name(self: Self, app: APP) -> str:
        for suffix in (".apk", *SPLIT_APK_EXTENSIONS, ""):
            file_name = f"{app.app_name}{suffix}"
            if (self.config.temp_folder / file_name).is_file():
                return file_name
        msg = f"Local APK not found: {self.config.temp_folder / f'{app.app_name}.apk'}"
        raise DownloadError(msg)

    def download_direct_apk(self: Self, app: APP) -> str:
        """Download an explicit URL and prepare it just like a source-backed APK."""
        suffix = Path(urlsplit(app.download_dl).path).suffix.lower()
        extension = suffix if suffix in SPLIT_APK_EXTENSIONS else ".apk"
        root = Path(_DIRECT_APKS) / APP.generate_filename(app.download_dl)
        file_name = str(root / f"{app.app_name}{extension}")
        if not self.config.dry_run:
            (self.config.temp_folder / root).mkdir(parents=True, exist_ok=True)
        self.direct_download(app.download_dl, file_name)
        requested = app.app_version or "latest"
        app.resolved_version = requested
        if self.config.dry_run:
            return file_name
        prepared = self._prepare_patch_input(file_name, app)
        self._resolve_version_from_download(prepared, app)
        return prepared

    @staticmethod
    def _has_concrete_version(version: str | None) -> bool:
        """Return whether a version is more specific than the latest-release selector."""
        return bool(version and version.strip().casefold() != "latest")

    def _resolve_version_from_download(self: Self, file_name: str, app: APP) -> None:
        """Use the downloaded manifest as the final source of a concrete version."""
        if self._has_concrete_version(app.resolved_version):
            return

        resolved_version = get_apk_version(self.config.temp_folder / file_name)
        if resolved_version:
            app.resolved_version = resolved_version
            logger.info(f"Resolved {resolved_version} for {app.app_name} from the downloaded APK manifest.")

    def download(self: Self, version: str, app: APP, **kwargs: Any) -> tuple[str, str]:
        """Public function to download apk to patch.

        :param version: version to download
        :param app: App to download
        """
        requested_version = version or "latest"
        # Each call is a fresh resolution attempt (including each VersionFallback candidate).
        app.resolved_version = None
        if self.config.dry_run:
            app.resolved_version = requested_version
            return "", ""
        local = app.app_name in self.config.existing_downloaded_apks
        if local:
            file_name = self._local_apk_name(app)
            app_dl = f"local://{file_name}"
        elif requested_version != "latest":
            file_name, app_dl = self.specific_version(app, requested_version)
        else:
            file_name, app_dl = self.latest_version(app, **kwargs)

        output_file_name = self._prepare_patch_input(file_name, app, local=local)

        # Source pages are preferred, but the resulting APK manifest is the final fallback for unresolved latest URLs.
        self._resolve_version_from_download(output_file_name, app)
        if not self._has_concrete_version(app.resolved_version):
            app.resolved_version = requested_version

        return output_file_name, app_dl

    def direct_download(self: Self, dl: str, file_name: str) -> None:
        """Download from DL."""
        self._download(dl, file_name)

    @staticmethod
    def extra_downloads(config: BuilderConfig) -> None:
        """Download extra files specified in EXTRA_FILES.

        Supports two formats after the `@` separator:
        - Exact name: ``url@filename.ext`` — downloads first asset matching
          the extension, saves as ``filename-output.ext``.
        - Regex: ``url@/pattern/`` — downloads first asset whose name
          matches the regex pattern.

        Parameters
        ----------
        config : BuilderConfig
            The `config` parameter is an instance of the `BuilderConfig` class. It is used to provide
        configuration settings for the download process.
        """
        try:
            for extra in config.extra_download_files:
                url, file_spec = extra.split("@")
                if file_spec.startswith("/") and file_spec.endswith("/"):
                    # Regex mode: the text between `/` delimiters is a regex matched against asset names/URLs.
                    # The save name is auto-derived from the matched download URL by APP.download.
                    pattern = file_spec[1:-1]
                    APP.download(url, config, assets_filter=pattern)
                else:
                    # Exact-match mode (existing behavior): extension-based filter, explicit save name.
                    file_name = file_spec
                    file_name_without_extension, file_extension = os.path.splitext(file_name)
                    new_file_name = f"{file_name_without_extension}-output{file_extension}"
                    APP.download(
                        url,
                        config,
                        assets_filter=f".*{file_extension}",
                        file_name=new_file_name,
                    )
        except ValueError, IndexError:
            logger.info("Unable to download extra file. Provide input in url@name.apk or url@/regex/ format.")
