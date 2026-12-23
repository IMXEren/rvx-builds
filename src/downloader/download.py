"""Downloader Class."""

import os
import zipfile
from contextlib import closing
from dataclasses import dataclass
from enum import Enum, auto
from hashlib import sha256
from http import HTTPStatus
from pathlib import Path
from queue import PriorityQueue
from shutil import copyfile
from tempfile import TemporaryDirectory
from time import perf_counter
from typing import Any, Self
from urllib.parse import urljoin, urlsplit
from uuid import uuid4
lazy from collections.abc import Callable

from loguru import logger
from tqdm import tqdm
lazy from curl_cffi import Response, Session

from src.apks.abi import read_apk_abis
from src.apks.artifacts import CopySpec, MergeSpec, Preparation, PreparedApkKey, RepackSpec, cache_id, file_id
from src.apks.merge import merge_split_apks
from src.apks.repack import SplitFilters, get_apk_version, get_filters, repack_apks
from src.apks.version_selector import LATEST_APK_VERSION, normalize_apk_version
from src.exceptions import DownloadError, VersionNotFoundError
from src.githosts import auth_headers
from src.githosts.base import MAX_REDIRECTS, REDIRECT_STATUSES, same_origin
from src.patchers import patcher_for
from src.signals import get_process_cancel_token
from src.utils import handle_request_response, implement_method, request_timeout, session
lazy from src.app import APP
lazy from src.config import BuilderConfig

# Extensions that are always treated as split APK bundles and repacked when a device spec is available.
SPLIT_APK_EXTENSIONS = (".apkm", ".apks", ".xapk", ".zip")
_PREPARED_APKS = "prepared-apks"
_RAW_APKS = "raw-apks"


class _DownloadIdentity(Enum):
    RESOURCE = auto()
    VALIDATED_APK = auto()
    CONTENT_APK = auto()


@dataclass(frozen=True, slots=True)
class _DownloadTarget:
    path: Path
    identity: _DownloadIdentity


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

    def _download(self, url: str, file_name: str) -> None:
        target = _DownloadTarget(self.config.temp_folder / file_name, _DownloadIdentity.RESOURCE)
        self._stream_download(url, file_name, lambda _response: target)

    def _download_apk(self, url: str, file_name: str, *, referer: str | None = None) -> str:
        """Download an APK or split archive into its own raw artifact slot."""
        output = self._stream_download(
            url,
            file_name,
            lambda response: self._apk_download_target(url, file_name, response),
            referer=referer,
        )
        return output.relative_to(self.config.temp_folder).as_posix()

    def _stream_download(
        self,
        url: str,
        file_name: str,
        target_for: Callable[[Response], _DownloadTarget],
        *,
        referer: str | None = None,
    ) -> Path:
        if not url:
            msg = "No url provided to download"
            raise DownloadError(msg)
        if self.config.dry_run:
            logger.debug(f"Skipping download of {file_name} from {url}. Dry run is enabled.")
            return self.config.temp_folder / file_name

        with closing(self._open_download(url, session, referer)) as response:
            handle_request_response(response, url)
            target = target_for(response)
            apk = target.identity is not _DownloadIdentity.RESOURCE
            if apk and response.status_code == HTTPStatus.PARTIAL_CONTENT:
                msg = f"Unexpected partial APK response for {file_name}"
                raise DownloadError(msg, url=url)
            expected_size = int(response.headers.get("content-length", 0))
            if apk and response.headers.get("content-encoding", "identity").lower() != "identity":
                expected_size = 0
            if self._reuse_download(target, expected_size):
                logger.debug(f"Reusing {file_name} from {url}")
                return target.path
            return self._publish_download(response, target, url, file_name, expected_size)

    def _reuse_download(self, target: _DownloadTarget, expected_size: int) -> bool:
        if self.config.disable_caching or target.identity is _DownloadIdentity.CONTENT_APK:
            return False
        return self._existing_download_is_complete(self._existing_file_size(target.path), expected_size)

    def _publish_download(
        self,
        response: Response,
        target: _DownloadTarget,
        url: str,
        file_name: str,
        expected_size: int,
    ) -> Path:
        logger.info(f"Trying to download {file_name} from {url}")
        self._QUEUE_LENGTH += 1
        start = perf_counter()
        digest = sha256() if target.identity is _DownloadIdentity.CONTENT_APK else None
        path = target.path
        partial = path.with_name(f".{path.name}.{uuid4().hex}.part")
        progress = tqdm(
            desc=file_name,
            total=expected_size,
            unit="iB",
            unit_scale=True,
            unit_divisor=1024,
            colour="green",
        )
        try:
            with progress as bar, partial.open("wb") as stream:
                for chunk in response.iter_content(self._CHUNK_SIZE):
                    get_process_cancel_token().raise_if_cancelled()
                    if digest is not None:
                        digest.update(chunk)
                    bar.update(stream.write(chunk))
            if target.identity is not _DownloadIdentity.RESOURCE and not self._existing_download_is_complete(
                partial.stat().st_size,
                expected_size,
            ):
                msg = f"Incomplete APK download for {file_name}"
                raise DownloadError(msg, url=url)
            if target.identity is not _DownloadIdentity.RESOURCE and self._apk_content_suffix(partial) is None:
                msg = f"Response for {file_name} is not an APK or split archive"
                raise DownloadError(msg, url=url)
            if digest is not None:
                path = path.parent / digest.hexdigest() / path.name
                path.parent.mkdir(exist_ok=True)
            partial.replace(path)
        finally:
            partial.unlink(missing_ok=True)
        self._QUEUE.put((perf_counter() - start, file_name))
        logger.debug(f"Downloaded {file_name}")
        return path

    def _apk_download_target(self, url: str, file_name: str, response: Response) -> _DownloadTarget:
        etag = response.headers.get("etag", "")
        root = self.config.temp_folder / _RAW_APKS
        if etag.startswith('"') and etag.endswith('"'):
            directory = root / cache_id(url, str(response.url), etag)
            identity = _DownloadIdentity.VALIDATED_APK
        else:
            directory = root / "content"
            identity = _DownloadIdentity.CONTENT_APK
        directory.mkdir(parents=True, exist_ok=True)
        return _DownloadTarget(directory / Path(file_name).name, identity)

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
                if any(name.lower().endswith(".apk") for name in names):
                    return ".apks"
        except zipfile.BadZipFile:
            pass
        return None

    def _repack_if_needed(self: Self, file_name: str, suffix: str, target_abis: list[str] | None = None) -> str:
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
        filters = get_filters(self.config.device_spec)
        if target_abis:
            filters = SplitFilters(frozenset(abi.replace("-", "_") for abi in target_abis), filters.dpis)
        return self._prepare_cached(file_name, RepackSpec(filters, suffix), f"{file_path.name}-repack{suffix}")

    def _prepare_cached(self: Self, file_name: str, operation: Preparation, output_name: str) -> str:
        root = self.config.temp_folder
        source = root / file_name
        key = PreparedApkKey(file_id(source), operation)
        output = Path(_PREPARED_APKS) / key.cache_id() / output_name
        target = root / output
        if not self.config.disable_caching and self._existing_file_size(target):
            logger.debug(f"Reusing prepared APK {output_name}")
            return output.as_posix()
        target.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=target.parent) as temporary:
            staged = Path(temporary) / output_name
            match operation:
                case RepackSpec(filters, _):
                    if not repack_apks(source, staged, filters):
                        return file_name
                case CopySpec():
                    copyfile(source, staged)
                case MergeSpec():
                    merge_split_apks(root / self.config.apk_editor, source, staged)
            if not self._existing_file_size(staged):
                msg = f"APK preparation produced no data for {output_name}"
                raise DownloadError(msg)
            staged.replace(target)
        return output.as_posix()

    def _copy_with_suffix(self: Self, file_name: str, suffix: str) -> str:
        return self._prepare_cached(file_name, CopySpec(suffix), Path(file_name).name + suffix)

    def convert_to_apk(self: Self, file_name: str) -> str:
        """Merge split APKs without modifying the download or local input."""
        file_path = self.config.temp_folder / file_name
        if file_path.suffix.lower() == ".apk" and self._looks_like_patchable_apk(file_path):
            return file_name

        editor = self.config.temp_folder / self.config.apk_editor
        if not editor.is_file():
            msg = f"APKEditor not found: {editor}"
            raise DownloadError(msg)
        return self._prepare_cached(file_name, MergeSpec(file_id(editor)), f"{file_path.name}-merged.apk")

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
        if suffix in ("", ".apk", *SPLIT_APK_EXTENSIONS) and path.is_file():
            detected = self._apk_content_suffix(path)
            if detected == ".apk":
                return file_name if suffix == detected else self._copy_with_suffix(file_name, detected)
            if detected and suffix in {"", ".apk", ".zip"}:
                suffix = detected

        file_name = self._repack_if_needed(file_name, suffix, app.target_abis)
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
        file_name = self._download_apk(app.download_dl, f"{app.app_name}{extension}")
        requested = normalize_apk_version(app.app_version) or LATEST_APK_VERSION
        app.resolved_version = None
        if self.config.dry_run:
            app.resolved_version = requested
            return file_name
        self._validate_download(file_name, app, requested)
        return self._prepare_patch_input(file_name, app)

    @staticmethod
    def _has_concrete_version(version: str | None) -> bool:
        """Return whether a version is more specific than the latest-release selector."""
        return normalize_apk_version(version) not in (None, LATEST_APK_VERSION)

    def _validate_download(self: Self, file_name: str, app: APP, requested: str) -> None:
        """Reject confirmed ABI or manifest version mismatches before preparation."""
        path = self.config.temp_folder / file_name
        if app.target_abis:
            abis = read_apk_abis(path, include_splits=True)
            if abis and abis.isdisjoint(app.target_abis):
                msg = f"Downloaded {app.app_name} has ABIs {sorted(abis)} but requires one of {app.target_abis}"
                raise VersionNotFoundError(msg)
        actual = get_apk_version(path)
        if actual is not None:
            if self._has_concrete_version(requested) and actual != requested:
                msg = f"Downloaded {app.app_name} version {actual}, but {requested} was requested."
                raise VersionNotFoundError(msg)
            app.resolved_version = actual
            logger.info(f"Resolved {actual} for {app.app_name} from the APK manifest.")
        elif not self._has_concrete_version(app.resolved_version):
            app.resolved_version = requested

    def download(self: Self, version: str, app: APP, **kwargs: Any) -> tuple[str, str]:
        """Public function to download apk to patch.

        :param version: version to download
        :param app: App to download
        """
        requested_version = normalize_apk_version(version) or LATEST_APK_VERSION
        # Each call is a fresh resolution attempt (including each VersionFallback candidate).
        app.resolved_version = None
        if self.config.dry_run:
            app.resolved_version = requested_version
            return "", ""
        local = app.app_name in self.config.existing_downloaded_apks
        if local:
            file_name = self._local_apk_name(app)
            app_dl = f"local://{file_name}"
        elif requested_version != LATEST_APK_VERSION:
            file_name, app_dl = self.specific_version(app, requested_version)
        else:
            file_name, app_dl = self.latest_version(app, **kwargs)

        self._validate_download(file_name, app, requested_version)
        return self._prepare_patch_input(file_name, app, local=local), app_dl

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
