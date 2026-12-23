"""Class to represent apk to be patched."""

import hashlib
import pathlib
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Lock
from typing import TYPE_CHECKING, Any, NamedTuple, Self
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from loguru import logger

from src._bundle_selector import parse_patch_selection
from src.apks.artifacts import ApkDownloadCache, ApkDownloadKey, CachedApk, TargetVersionCode, file_id
from src.apks.signing import signing_key_from_env
from src.apks.version_selector import LATEST_APK_VERSION, normalize_apk_version
from src.downloader.sources import APKEEP, apk_sources
from src.exceptions import BuilderError, DownloadError, PatchingFailedError
from src.githosts import host_for
from src.jars.normalize import normalize_jar_hash
from src.patchers import (
    DEFAULT_CLI_PROFILE,
    BundleAssetFilter,
    bundle_profile,
    configured_cli_profile,
    merge_cli_arg_maps,
    patcher_for,
)
from src.structs.secret import SecretStr
from src.utils import pbundles_norm_hashes, possible_archs, slugify, time_zone, update_changelog
lazy from src.config import BuilderConfig

if TYPE_CHECKING:
    from src.apks.version_sorter import VersionCodes


type ResourceKey = tuple[str, str | BundleAssetFilter]
type ResourceCache = dict[ResourceKey, tuple[str, str]]


class _DownloadLockState(NamedTuple):
    """Shared state for release asset download deduplication."""

    resource_cache: ResourceCache
    resource_lock: Lock
    resource_dl_locks: dict[ResourceKey, Lock]
    resource_dl_locks_lock: Lock


class APP(object):
    """Patched APK."""

    def __init__(self: Self, app_name: str, package_name: str, config: BuilderConfig) -> None:
        """Initialize APP.

        Args:
        ----
            app_name (str): Name of the app.
            config (BuilderConfig): Configuration object.
        """
        self.app_name = app_name
        # Keep the requested selector separate from the concrete version discovered by a download source.
        self.app_version = normalize_apk_version(config.env.str(f"{app_name}_VERSION".upper(), None))
        self.resolved_version: str | None = None
        # Capture whether the env explicitly set a version, BEFORE patches selects a recommended default.
        self._env_version_set: bool = self.app_version is not None
        self.experiment = False
        self.cli_dl = config.env.str(f"{app_name}_CLI_DL".upper(), config.global_cli_dl)

        # Support multiple patch bundles via comma-separated URLs
        patches_dl_raw = config.env.str(f"{app_name}_PATCHES_DL".upper(), config.global_patches_dl)
        self.patches_dl_list = [url.strip() for url in patches_dl_raw.split(",") if url.strip()]
        # Keep backward compatibility
        self.patches_dl = patches_dl_raw

        key = app_name.upper()
        selection = config.env.str(f"{key}_PATCH_SELECTION", None)
        legacy_include = config.env.str(f"{key}_INCLUDE_PATCH", None)
        legacy_exclude = config.env.str(f"{key}_EXCLUDE_PATCH", None)
        legacy = legacy_include is not None or legacy_exclude is not None
        if legacy:
            logger.warning(f"{key}_INCLUDE_PATCH and {key}_EXCLUDE_PATCH are deprecated. Use {key}_PATCH_SELECTION.")
        if selection is None:
            includes = [f"+{name.strip()}" for name in (legacy_include or "").split(",") if name.strip()]
            excludes = [f"-{name.strip()}" for name in (legacy_exclude or "").split(",") if name.strip()]
            selection = ",".join(["APP" if legacy else "DEFAULT", *includes, *excludes])
        self.patch_selection = selection
        self.selection_base, self.selection_overrides = parse_patch_selection(selection)
        self.resource: dict[str, dict[str, str]] = {}
        self.patch_bundles: list[dict[str, str]] = []  # Store multiple patch bundles
        self.no_of_patches: int = 0
        self.signing_key = signing_key_from_env(config.env, app_name, config.temp_folder)
        self.target_abis: list[str] | None = config.env.list(f"{key}_ARCHS_TO_BUILD", config.global_archs_to_build)
        self.archs_to_build = possible_archs if self.target_abis is None else self.target_abis
        self.options_file = config.env.str(f"{app_name}_OPTIONS_FILE".upper(), config.global_options_file)
        self.options_raw = SecretStr(config.env.str(f"{app_name}_OPTIONS_RAW".upper(), ""))
        self.download_file_name = ""
        self.download_dl = config.env.str(f"{app_name}_DL".upper(), "")
        self.download_source = config.env.str(f"{app_name}_DL_SOURCE".upper(), "")
        self.package_name = package_name
        self.old_key = config.env.bool(f"{app_name}_OLD_KEY".upper(), config.global_old_key)
        self.patches: list[dict[Any, Any]] = []
        self.compatible_versions: set[str] = set()
        self.compatible_version_codes: VersionCodes = {}
        self.normalize_patch_names = config.env.bool(
            f"{app_name}_NORMALIZE_PATCH_NAMES".upper(),
            config.global_normalize_patch_names,
        )
        self.cli_argsf = config.env.str(f"{key}_CLI_ARGSF", "")
        self._cli_profile_override = configured_cli_profile(self.cli_argsf.strip() or config.global_cli_argsf)
        # This optional app-level override customizes list-patches argument mapping.
        self.cli_lpargs = config.env.str(f"{app_name}_CLI_LPARGS".upper(), "")
        # This optional app-level override customizes patch command argument mapping.
        self.cli_pargs = config.env.str(f"{app_name}_CLI_PARGS".upper(), "")
        self._configure_cli(config, self._cli_profile_override or DEFAULT_CLI_PROFILE)
        # Obtainium metadata reuses the computed output name, so cache the value with an explicit string type.
        self._cached_output_file_name: str = ""
        self.build_revision = 0

        self.apkeep_device_name = config.env.str(f"{app_name}_APKEEP_DEVICE_NAME".upper(), config.apkeep_device_name)
        self.apkeep_device_file = config.env.str(f"{app_name}_APKEEP_DEVICE_FILE".upper(), config.apkeep_device_file)

    def download_apk_for_patching(
        self: Self,
        config: BuilderConfig,
        download_cache: ApkDownloadCache,
    ) -> None:
        """Download apk to be patched, skipping if already downloaded (matching source and version)."""
        from src.downloader.download import Downloader  # noqa: PLC0415
        from src.downloader.factory import DownloaderFactory  # noqa: PLC0415

        requested = self.app_version or LATEST_APK_VERSION
        direct = bool(self.download_dl)
        if not direct and self.app_name in config.existing_downloaded_apks:
            self.download_file_name, self.download_dl = Downloader(config).download(requested, self)
            return

        candidates: tuple[str, ...] = ()
        if not direct:
            if not self.download_source:
                source = apk_sources.get(self.app_name.lower())
                self.download_source = (
                    source.format(self.package_name) if source else DownloaderFactory.discover_source(self.package_name)
                )
            if not self.download_source:
                msg = f"No mirror has {self.package_name} for {self.app_name}. Please provide download source in env."
                raise DownloadError(msg)
            if not self._env_version_set and self.compatible_versions:
                from src.patches import Patches  # noqa: PLC0415

                candidates = tuple(Patches.get_compatible_versions(self))

        if config.disable_caching or config.dry_run:
            self._fetch_apk(config, requested, direct=direct, candidates=candidates)
            return

        key = self.get_download_cache_key(config, candidates=candidates, direct=direct)
        cached = download_cache.entries.get(key)
        if cached is None:
            with download_cache.lock_for(key):
                cached = download_cache.entries.get(key)
                if cached is None:
                    self._fetch_apk(config, requested, direct=direct, candidates=candidates)
                    download_cache.entries[key] = CachedApk(
                        self.download_file_name,
                        self.download_dl,
                        self.get_effective_version(),
                    )
                    return
        logger.info(f"Reusing cached APK for {self.app_name} ({self.app_version})")
        self.download_file_name, self.download_dl = cached.file_name, cached.url
        self.resolved_version = cached.version

    def _fetch_apk(self, config: BuilderConfig, requested: str, *, direct: bool, candidates: tuple[str, ...]) -> None:
        from src.apks.version_fallback import VersionFallback  # noqa: PLC0415
        from src.downloader.download import Downloader  # noqa: PLC0415
        from src.downloader.factory import DownloaderFactory  # noqa: PLC0415

        if direct:
            self.download_file_name = Downloader(config).download_direct_apk(self)
            return
        downloader = DownloaderFactory.create_downloader(config=config, apk_source=self.download_source)
        if candidates:
            self.download_file_name, self.download_dl = VersionFallback.run(self, downloader, list(candidates))
        else:
            self.download_file_name, self.download_dl = downloader.download(requested, self)

    def get_effective_version(self: Self) -> str:
        """Return the downloaded version, falling back to the requested selector when it cannot be discovered."""
        return getattr(self, "resolved_version", None) or self.app_version or LATEST_APK_VERSION

    def get_download_cache_key(
        self,
        config: BuilderConfig,
        *,
        candidates: tuple[str, ...] = (),
        direct: bool = False,
    ) -> ApkDownloadKey:
        """Key prepared downloads by source, variant selection and preparation policy."""
        source = self.download_dl if direct else self.download_source
        google_play = not direct and source in {APKEEP, f"{APKEEP}:google-play"}
        profile = (self.apkeep_device_name or "") if google_play else ""
        properties = (self.apkeep_device_file or "") if google_play else ""
        property_file = pathlib.Path(properties) if properties else None
        versions = candidates or (self.app_version or LATEST_APK_VERSION,)
        codes = frozenset(
            TargetVersionCode(version, abi, code)
            for version, by_abi in self.compatible_version_codes.items()
            if LATEST_APK_VERSION in versions or version in versions
            for abi, version_codes in by_abi.items()
            for code in version_codes
        )
        spec = config.device_spec if config.repack_split_apks else None
        return ApkDownloadKey(
            source=source,
            package=self.package_name,
            versions=versions,
            archs=tuple(self.archs_to_build),
            target_abis=tuple(self.target_abis) if self.target_abis is not None else None,
            version_codes=codes,
            split_inputs=patcher_for(self.effective_cli_argsf).split_inputs,
            device_spec_id=file_id(spec) if spec is not None and spec.is_file() else None,
            direct=direct,
            device_profile=profile,
            device_properties=file_id(property_file) if property_file and property_file.is_file() else properties,
        )

    def get_cli_temporary_files_path(self: Self, config: BuilderConfig) -> str:
        """Return this app's isolated CLI temp path for tools that support caller-selected temp dirs."""
        # Including patch source and app name prevents parallel patch families from sharing purge-sensitive work dirs.
        temp_leaf = slugify(f"{self._get_patch_source_label()}-{self.app_name}") or slugify(self.app_name)
        return str(config.temp_folder.joinpath(config.cli_temp_folder_name, temp_leaf))

    def _get_patch_source_label(self: Self) -> str:
        """Return a stable human-readable patch source label for temp directory names."""
        if not self.patches_dl_list:
            # Apps without patch bundles still need deterministic temp names when custom profiles use temp flags.
            return str(self.effective_cli_argsf)

        parsed_url = urlsplit(self.patches_dl_list[0])
        path_parts = [part for part in parsed_url.path.split("/") if part]
        if parsed_url.netloc == "github.com" and len(path_parts) > 1:
            # GitHub patch sources are best identified by owner and repository rather than release path details.
            return f"{path_parts[0]}-{path_parts[1]}"
        if parsed_url.netloc and path_parts:
            # Non-GitHub sources keep the host plus leaf artifact so API bundles remain distinguishable.
            return f"{parsed_url.netloc}-{path_parts[-1]}"
        return str(self.effective_cli_argsf)

    def _build_identity(self: Self) -> str:
        """Build a stable identity string for fingerprinting the build configuration.

        Captures CLI, ordered patch bundles, patch selection, options,
        architectures, and CLI argument config so any input change produces
        a different output filename and Obtainium detects an update.

        Returns
        -------
        str
            A ``|``-delimited identity string for hashing.
        """
        parts: list[str] = []

        # App version
        parts.append(f"app_version:{self.get_effective_version()}")

        # CLI
        resource = getattr(self, "resource", {}) or {}
        if "cli" in resource:
            cli = resource["cli"]
            parts.append(f"cli:{cli['file_name']}@{cli['version']}")

        # Patch bundles
        parts.append(
            "|".join(self.compute_pb_norm_hashes()),
        )

        # Patch selection
        parts.append(f"selection:{getattr(self, 'patch_selection', 'DEFAULT')}")

        # Patch options
        options_raw: SecretStr | None = getattr(self, "options_raw", None)
        options_file: str = getattr(self, "options_file", "") or ""
        if options_raw is not None and (value := options_raw.get_secret_value()):
            parts.append(f"options:{value}")
        if options_file:
            parts.append(f"options_file:{options_file}")

        # Architectures
        patcher = patcher_for(getattr(self, "effective_cli_argsf", ""))
        archs = (
            getattr(self, "target_abis", None) if patcher.ordered_abis else sorted(getattr(self, "archs_to_build", []))
        )
        if archs:
            parts.append(f"archs:{','.join(archs)}")

        # CLI argument family
        parts.append(f"cli_argsf:{getattr(self, 'effective_cli_argsf', '') or ''}")

        # CLI argument maps (custom overrides)
        cli_lp_args: str = getattr(self, "cli_lp_args", "") or ""
        cli_p_args: str = getattr(self, "cli_p_args", "") or ""
        if cli_lp_args:
            parts.append(f"cli_lp_args:{cli_lp_args}")
        if cli_p_args:
            parts.append(f"cli_p_args:{cli_p_args}")

        return "|".join(parts)

    def get_build_hash(self: Self) -> str:
        """Return the stable fingerprint of the inputs used for this build."""
        if not getattr(self, "build_hash", None):
            self.build_hash = hashlib.sha256(self._build_identity().encode()).hexdigest()[:12]
        return self.build_hash

    def get_output_file_name(self: Self) -> str:
        """The function returns a string representing the output file name.

        Returns
        -------
            a string that represents the output file name for an APK file.
        """
        if self._cached_output_file_name:
            return self._cached_output_file_name

        build_hash = self.get_build_hash()
        # The visible version segment remains useful for humans, but includes every bundle version now.
        patch_bundle_versions = "-".join(bundle["version"] for bundle in self.patch_bundles) or "unknown"
        current_date = datetime.now(ZoneInfo(time_zone))
        formatted_date = current_date.strftime("%Y%b%d.%I%M%p").upper()
        self._cached_output_file_name = (
            f"Re{self.app_name}-Version{slugify(self.get_effective_version())}"
            f"-PatchVersion{slugify(patch_bundle_versions)}"
            f"-BuildRevision{getattr(self, 'build_revision', 0)}-BuildHash{build_hash}-{formatted_date}-output.apk"
        )
        return self._cached_output_file_name

    def get_patch_bundles_versions(self: Self) -> list[str]:
        """Get versions of all patch bundles."""
        return [bundle["version"] for bundle in self.patch_bundles]

    def compute_pb_norm_hashes(self: Self, *, sort: bool = False) -> list[str]:
        """Compute normalized SHA256 hashes for each patch bundle.

        Reads cached hashes from pbundles_norm_hashes first (populated during
        build-reason detection). Falls back to normalize_jar_hash() for
        bundles not found in cache.

        Returns hashes aligned to self.patch_bundles iteration order (NOT sorted).
        """
        hashes: list[str] = []
        bundles = self.patch_bundles
        if sort:
            bundles = sorted(self.patch_bundles, key=lambda b: b.get("file_name", ""))
        for bundle in bundles:
            file_name: str = bundle["file_name"]
            # Check cache first
            if file_name in pbundles_norm_hashes:
                hashes.append(pbundles_norm_hashes[file_name])
                continue

            # Fall back to file-based computation
            file_path = pathlib.Path(file_name)
            if not file_path.exists():
                fallback = pathlib.Path("apks") / file_name
                if fallback.exists():
                    file_path = fallback
            try:
                digest = normalize_jar_hash(file_path)
            except FileNotFoundError:
                logger.warning(f"File not found for {file_name}. Skipping hash computation of this patch bundle.")
                digest = ""
            except zipfile.BadZipFile:
                logger.warning(f"Invalid ZIP file for {file_name}. Skipping hash computation of this patch bundle.")
                digest = ""
            pbundles_norm_hashes[file_name] = digest
            hashes.append(digest)

        return hashes

    def for_dump(self: Self) -> dict[str, Any]:
        """Return update metadata without inline patch option values."""
        return {key: value for key, value in vars(self).items() if key != "options_raw"}

    @staticmethod
    def download(
        url: str,
        config: BuilderConfig,
        assets_filter: str | BundleAssetFilter,
        file_name: str = "",
    ) -> tuple[str, str]:
        """The `download` function downloads a file from a given URL & filters the assets based on a given filter.

        Parameters
        ----------
        url : str
            The `url` parameter is a string that represents the URL of the resource you want to download.
            It can be a git host repository URL, a direct download URL, or a local file URL.
        config : BuilderConfig
            The `config` parameter is an instance of the `BuilderConfig` class. It is used to provide
            configuration settings for the download process.
        assets_filter : str | BundleAssetFilter
            A regex or patch-bundle filter used for release assets.
            file_name : str
            The `file_name` parameter is a string that represents the name of the file that will be
            downloaded. If no value is provided for `file_name`, the function will generate a filename based
            on the URL of the file being downloaded.

        Returns
        -------
            tuple of strings, which is the tag,file name of the downloaded file.
        """
        from src.downloader.download import Downloader  # noqa: PLC0415

        source = url.strip()
        if source.startswith("local://"):
            return "latest", source.split("/")[-1]
        host = host_for(source, config)
        release = host.release() if host else None
        if release and isinstance(assets_filter, BundleAssetFilter):
            url, extension = assets_filter.select(release.assets, release.html_url)
        else:
            url = release.asset(assets_filter) if release and isinstance(assets_filter, str) else source
            extension = pathlib.Path(urlsplit(url).path).suffix
        if not file_name:
            file_name = APP.generate_filename(url) + extension
        Downloader(config).direct_download(url, file_name)
        if release is not None:
            update_changelog(source, release)
        return release.tag if release else "latest", file_name

    def _configure_cli(self: Self, config: BuilderConfig, profile: str) -> None:
        self.effective_cli_argsf = profile
        self.cli_lp_args, self.cli_p_args = merge_cli_arg_maps(
            profile,
            (config.global_cli_lpargs, config.global_cli_pargs),
            (self.cli_lpargs, self.cli_pargs),
        )

    def _resolve_cli_profile(self: Self, config: BuilderConfig) -> None:
        profiles = {bundle_profile(bundle["file_name"]) for bundle in self.patch_bundles} - {None}
        if len(profiles) > 1:
            msg = f"{self.app_name} mixes patch bundles for different backends. Configure bundles for one backend."
            raise PatchingFailedError(msg)
        profile = next(iter(profiles), None)
        if not profile or profile == self.effective_cli_argsf:
            return
        if self._cli_profile_override:
            msg = f"{self.app_name} selected {self.effective_cli_argsf}, but its patch bundle requires {profile}."
            raise PatchingFailedError(msg)
        self._configure_cli(config, profile)

    def _handle_cached_resource(self: Self, resource_name: str, tag: str, file_name: str) -> None:
        """Handle cached resource and update appropriate data structures."""
        if resource_name.startswith("patches"):
            self.patch_bundles.append(
                {
                    "name": resource_name,
                    "file_name": file_name,
                    "version": tag,
                },
            )
            # Keep backward compatibility for single bundle
            if resource_name == "patches" or len(self.patches_dl_list) == 1:
                self.resource["patches"] = {
                    "file_name": file_name,
                    "version": tag,
                }
        else:
            self.resource[resource_name] = {
                "file_name": file_name,
                "version": tag,
            }

    def _download_resource(
        self: Self,
        key: ResourceKey,
        config: BuilderConfig,
        locks: _DownloadLockState,
    ) -> tuple[str, str]:
        url, asset_filter = key
        if config.disable_caching:
            return self.download(url, config, asset_filter)
        with locks.resource_lock:
            if cached := locks.resource_cache.get(key):
                return cached
        with locks.resource_dl_locks_lock:
            request_lock = locks.resource_dl_locks.setdefault(key, Lock())
        with request_lock:
            with locks.resource_lock:
                if cached := locks.resource_cache.get(key):
                    return cached
            resource = self.download(url, config, asset_filter)
            with locks.resource_lock:
                locks.resource_cache[key] = resource
            return resource

    def download_patch_resources(
        self: Self,
        config: BuilderConfig,
        resource_cache: ResourceCache,
        resource_lock: Lock,
        resource_dl_locks: dict[ResourceKey, Lock],
        resource_dl_locks_lock: Lock,
    ) -> None:
        """Download resources concurrently and keep bundle order."""
        logger.info("Downloading resources for patching.")
        locks = _DownloadLockState(resource_cache, resource_lock, resource_dl_locks, resource_dl_locks_lock)
        bundle_filter = BundleAssetFilter(self._cli_profile_override)
        with ThreadPoolExecutor(config.max_resource_workers) as executor:
            bundles = [
                executor.submit(self._download_resource, (url, bundle_filter), config, locks)
                for url in self.patches_dl_list
            ]
            cli = executor.submit(self._download_cli, config, locks) if self._cli_profile_override else None
            bundle_positions: dict[pathlib.Path, int] = {}
            for index, future in enumerate(bundles, start=1):
                name = "patches" if len(bundles) == 1 else f"patches_{index}"
                try:
                    tag, file_name = future.result()
                except BuilderError as exc:
                    msg = f"Failed to download {name}: {exc}"
                    raise PatchingFailedError(msg) from exc
                path = (config.temp_folder / file_name).resolve()
                if (first := bundle_positions.setdefault(path, index)) != index:
                    msg = f"Patch bundles {first} and {index} resolve to the same file: {file_name}."
                    raise PatchingFailedError(msg)
                self._handle_cached_resource(name, tag, file_name)

            self._resolve_cli_profile(config)
            tag, file_name = cli.result() if cli else self._download_cli(config, locks)
            self._handle_cached_resource("cli", tag, file_name)

    def _download_cli(self: Self, config: BuilderConfig, locks: _DownloadLockState) -> tuple[str, str]:
        backend = patcher_for(self.effective_cli_argsf)
        self.cli_dl = self.cli_dl.strip() or backend.default_cli
        try:
            return self._download_resource((self.cli_dl, backend.cli_asset_filter()), config, locks)
        except BuilderError as exc:
            msg = f"Failed to download {self.effective_cli_argsf}: {exc}"
            raise PatchingFailedError(msg) from exc

    @staticmethod
    def generate_filename(url: str) -> str:
        """The function `generate_filename` takes URL as input and returns a hashed version of the URL as the filename.

        Parameters
        ----------
        url : str
            The `url` parameter is a string that represents a URL.

        Returns
        -------
            the encoded URL as a string.
        """
        encoded_url: str = hashlib.sha256(url.encode()).hexdigest()
        return encoded_url
