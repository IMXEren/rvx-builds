"""Check patching resource updates."""

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from threading import Lock
from typing import TYPE_CHECKING

from environs import Env
from loguru import logger

from main import get_app
from src.config import BuilderConfig
from src.exceptions import PatchingFailedError
from src.manager.github import GitHubManager
from src.metadata import SourceMetadata
from src.signals import OperationCancelledError
from src.utils import (
    default_build,
    format_changelog,
    patch_changelog_entries,
    patches_dl_list_key,
    patches_versions_key,
    pbundles_norm_hashes_key,
)

if TYPE_CHECKING:
    from src.app import ResourceCache


class BuildReason(Enum):
    """Reasons why a build might be triggered."""

    FRESH_BUILD = "Fresh build (no previous record)"
    VERSION_UPDATE = "Version update"
    SOURCE_CHANGE = "Patch source changed"
    BUNDLE_COUNT_CHANGE = "Number of patch bundles changed"


@dataclass
class AppBuildInfo:
    """Information about why an app needs to be rebuilt."""

    app_name: str
    reason: BuildReason
    old_versions: list[str] = field(default_factory=list)
    new_versions: list[str] = field(default_factory=list)
    old_sources: list[str] = field(default_factory=list)
    new_sources: list[str] = field(default_factory=list)
    releases: set[SourceMetadata] = field(default_factory=set)

    def get_summary(self) -> str:
        """Get a human-readable summary of the build reason."""
        if self.reason == BuildReason.FRESH_BUILD:
            versions = ", ".join(self.new_versions) if self.new_versions else "N/A"
            return f"[FRESH] No previous build -> {versions}"

        if self.reason == BuildReason.VERSION_UPDATE:
            changes = []
            for old, new in zip(self.old_versions, self.new_versions, strict=False):
                if old != new:
                    changes.append(f"{old} -> {new}")
            return f"[UPDATE] {', '.join(changes)}"

        if self.reason == BuildReason.SOURCE_CHANGE:
            return "[SOURCE] Patch source URL changed"

        if self.reason == BuildReason.BUNDLE_COUNT_CHANGE:
            return f"[BUNDLES] {len(self.old_versions)} -> {len(self.new_versions)} patch bundles"

        return f"[UNKNOWN] {self.reason.value}"


@dataclass
class PatchBundleSnapshot:
    """Snapshot of patch bundle metadata for build-reason detection."""

    versions: list[str]
    sources: list[str]
    norm_hashes: list[str] | None = None


def _is_fresh_build(old_versions: list[str], old_sources: list[str]) -> bool:
    """Check if this is a fresh build with no previous record."""
    no_versions = not old_versions or all(v in ("0", "", None) for v in old_versions)
    no_sources = not old_sources or all(s in ("0", "", None) for s in old_sources)
    return no_versions or no_sources


def _normalized_hashes_match(
    old_hashes: list[str] | None,
    new_hashes: list[str] | None,
) -> bool:
    """Return True if both hash lists are non-empty and element-wise equal."""
    return bool(old_hashes and new_hashes and old_hashes == new_hashes)


def _detect_build_reason(
    old: PatchBundleSnapshot,
    new: PatchBundleSnapshot,
) -> BuildReason | None:
    """Detect the reason why a build should be triggered."""
    # Check for fresh build first
    if _is_fresh_build(old.versions, old.sources):
        return BuildReason.FRESH_BUILD

    # Check for bundle count change
    if len(old.versions) != len(new.versions) or len(old.sources) != len(new.sources):
        return BuildReason.BUNDLE_COUNT_CHANGE

    # Check for version or source changes
    for old_ver, old_src, new_ver, new_src in zip(
        old.versions,
        old.sources,
        new.versions,
        new.sources,
        strict=True,
    ):
        if old_src != new_src:
            if _normalized_hashes_match(old.norm_hashes, new.norm_hashes):
                continue
            return BuildReason.SOURCE_CHANGE
        if old_ver != new_ver:
            if _normalized_hashes_match(old.norm_hashes, new.norm_hashes):
                continue
            return BuildReason.VERSION_UPDATE

    return None


def _print_build_summary(build_infos: list[AppBuildInfo]) -> None:
    """Print a formatted summary of all apps that need rebuilding."""
    if not build_infos:
        logger.info("No apps need to be repatched.")
        return

    # Group by reason
    by_reason: dict[BuildReason, list[AppBuildInfo]] = {}
    for info in build_infos:
        by_reason.setdefault(info.reason, []).append(info)

    logger.info("=" * 60)
    logger.info("BUILD SUMMARY")
    logger.info("=" * 60)

    for reason in BuildReason:
        if reason not in by_reason:
            continue
        apps = by_reason[reason]
        logger.info(f"\n{reason.value} ({len(apps)} apps):")
        logger.info("-" * 40)
        for info in apps:
            logger.info(f"  {info.app_name}: {info.get_summary()}")

    logger.info("\n" + "=" * 60)
    logger.info(f"TOTAL: {len(build_infos)} apps need to be repatched")
    logger.info("=" * 60)


def check_if_build_is_required() -> bool:
    """Read resource version and determine which apps need rebuilding."""
    env = Env()
    env.read_env()
    config = BuilderConfig(env)
    app_names: list[str] = env.list("PATCH_APPS", default_build)
    failed_apps: list[str] = []
    build_infos: list[AppBuildInfo] = []
    resource_cache: ResourceCache = {}
    resource_lock = Lock()
    github_manager = GitHubManager(env)

    for app_name in app_names:
        logger.info(f"Checking {app_name}")
        app_obj = get_app(config, app_name)
        old_patches_versions = github_manager.get_last_version(app_obj, patches_versions_key)
        old_patches_sources = github_manager.get_last_version_source(app_obj, patches_dl_list_key)

        # Backward compatibility for string version/source
        if isinstance(old_patches_versions, str):
            old_patches_versions = [old_patches_versions]
        if isinstance(old_patches_sources, str):
            old_patches_sources = [old_patches_sources]

        try:
            app_obj.download_patch_resources(config, resource_cache, resource_lock, {}, Lock())
        except OperationCancelledError:
            raise
        except Exception as e:  # noqa: BLE001 - one unreachable source must not hold back the other apps
            logger.warning("Skipping {} until the next check: {}", app_name, e)
            failed_apps.append(app_name)
            continue

        # Compute normalized hashes for suppressing metadata-only rebuilds
        old_norm_hashes = github_manager.get_last_version_source(app_obj, pbundles_norm_hashes_key)
        if old_norm_hashes == "0" or isinstance(old_norm_hashes, str):
            old_norm_hashes = []

        new_patches_versions = app_obj.get_patch_bundles_versions()
        new_patches_sources = app_obj.patches_dl_list
        new_norm_hashes = app_obj.compute_pb_norm_hashes()

        # Detect why build is needed
        old_snapshot = PatchBundleSnapshot(
            versions=old_patches_versions,
            sources=old_patches_sources,
            norm_hashes=old_norm_hashes or None,
        )
        new_snapshot = PatchBundleSnapshot(
            versions=new_patches_versions,
            sources=new_patches_sources,
            norm_hashes=new_norm_hashes,
        )
        reason = _detect_build_reason(old_snapshot, new_snapshot)

        if reason:
            build_info = AppBuildInfo(
                app_name=app_name,
                reason=reason,
                old_versions=old_patches_versions,
                new_versions=new_patches_versions,
                old_sources=old_patches_sources,
                new_sources=new_patches_sources,
                releases=patch_changelog_entries(app_obj.for_dump()),
            )
            build_infos.append(build_info)
            logger.debug(f"{app_name} needs rebuild: {reason.value}")

    if failed_apps and len(failed_apps) == len(app_names):
        msg = f"Failed to check {len(failed_apps)} app(s): {', '.join(failed_apps)}"
        raise PatchingFailedError(msg)

    # Print detailed summary
    _print_build_summary(build_infos)

    if build_infos:
        print(f"PATCH_APPS={','.join(info.app_name for info in build_infos)}")  # noqa: T201
        write_patch_updates_changelog(build_infos)
        return True
    return False


def write_patch_updates_changelog(apps: list[AppBuildInfo]) -> None:
    """Write notes from the patch releases that were actually downloaded."""
    metadata_set = {release for app in apps for release in app.releases}

    changelog_doc = ""
    changelog_doc_file = "patch-updates.md"
    sorted_metadata_list = SourceMetadata.sort_by_latest_release(metadata_set)
    if sorted_metadata_list:
        logger.info(f"Writing patch updates changelog to {changelog_doc_file}.")
    for app_data in sorted_metadata_list:
        changelog_doc += format_changelog(app_data)
    with Path(changelog_doc_file).open("w", encoding="utf_8") as file1:
        file1.write(changelog_doc)


if __name__ == "__main__":
    check_if_build_is_required()
