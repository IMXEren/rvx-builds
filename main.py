"""Entry point."""

import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Lock
from typing import Any

from environs import Env
from loguru import logger

from src.apks.artifacts import ApkDownloadCache
from src.app import APP, ResourceCache, ResourceKey
from src.config import BuilderConfig
from src.downloader.download import Downloader
from src.exceptions import AppNotFoundError, BuilderError, PatchesJsonLoadError, PatchingFailedError
from src.parser import Parser
from src.patches import Patches
from src.signals import OperationCancelledError, get_coordinator, get_process_cancel_token
from src.utils import (
    check_java,
    delete_old_changelog,
    generate_obtainium_export,
    get_build_revision,
    load_older_updates,
    save_patch_info,
    write_changelog_to_file,
    write_per_app_changelogs,
)

# Shared cache tuple keeps app-processing helpers explicit without repeating the full nested type.
AppCaches = tuple[
    ApkDownloadCache,
    ResourceCache,
    Lock,
    dict[ResourceKey, Lock],
    Lock,
]


def get_app(config: BuilderConfig, app_name: str) -> APP:
    """Get App object."""
    env_package_name = config.env.str(f"{app_name}_PACKAGE_NAME".upper(), None)
    package_name = env_package_name or Patches.get_package_name(app_name)
    return APP(app_name=app_name, package_name=package_name, config=config)


def raise_if_cancelled() -> None:
    """Raise the cancelled exception to let the app processor thread stops."""
    get_process_cancel_token().raise_if_cancelled()


def process_single_app(
    app_name: str,
    config: BuilderConfig,
    caches: AppCaches,
    previous: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Process a single app and return its update info."""
    download_cache, resource_cache, resource_lock, resource_dl_locks, resource_dl_locks_lock = caches
    logger.info(f"Trying to build {app_name}")
    try:
        app = get_app(config, app_name)

        # Resource downloads use shared in-run caches unless the operator disables caching in config.
        app.download_patch_resources(
            config,
            resource_cache,
            resource_lock,
            resource_dl_locks,
            resource_dl_locks_lock,
        )

        patcher = Patches(config, app)
        parser = Parser(patcher, config)
        app_all_patches = patcher.get_app_configs(app)

        # APK downloads use shared in-run caches unless the operator disables caching in config.
        app.download_apk_for_patching(config, download_cache)

        parser.include_exclude_patch(app, app_all_patches, patcher.patches_dict)
        app.build_revision = get_build_revision(previous, app.get_effective_version(), app.get_build_hash())
        logger.info("Patching {} version {}", app.app_name, app.get_effective_version())
        app_update_info = save_patch_info(app, {})
        parser.patch_app(app)
    except AppNotFoundError as e:
        logger.info(e)
        raise
    except PatchesJsonLoadError:
        logger.exception("Could not read patch metadata")
        raise
    except (PatchingFailedError, OperationCancelledError):
        raise
    except BuilderError as e:
        logger.exception(f"Failed to build {app_name} because of {e}")
        raise
    else:
        logger.info(f"Successfully completed {app_name}")
        return app_update_info


def _build_caches() -> AppCaches:
    """Create cache containers and locks shared across app workers."""
    # Cache policy is enforced by callers, but the tuple shape stays stable for app-processing helpers.
    return ApkDownloadCache(), {}, Lock(), {}, Lock()


def _record_failed_app(app_name: str, error: Exception, failed_apps: list[str]) -> None:
    """Log and remember a failed app without hiding it from the final build result."""
    if isinstance(error, PatchingFailedError):
        logger.error("Error processing {}: {}", app_name, error)
    else:
        logger.exception("Error processing {}: {}", app_name, error)
    logger.info(f"{app_name} - FAILED")
    # The build continues collecting independent successes before deciding whether anything usable was produced.
    failed_apps.append(app_name)


def _process_apps_sequentially(
    config: BuilderConfig,
    caches: AppCaches,
    updates_info: dict[str, Any],
    failed_apps: list[str],
    successful_apps: set[str],
) -> None:
    """Process apps one-by-one for single-app and CI-test runs."""
    for app_name in config.apps:
        try:
            app_updates = process_single_app(app_name, config, caches, updates_info.get(app_name))
            updates_info.update(app_updates)
            successful_apps.add(app_name)
        except Exception as e:  # noqa: BLE001
            _record_failed_app(app_name, e, failed_apps)


def _process_apps_in_parallel(
    config: BuilderConfig,
    caches: AppCaches,
    updates_info: dict[str, Any],
    failed_apps: list[str],
    successful_apps: set[str],
) -> None:
    """Process apps with worker concurrency while preserving aggregate failure reporting."""
    # Worker count is capped by app count and operator config so a large env file does not overload the runner.
    max_workers = min(len(config.apps), config.max_parallel_apps)
    logger.info(f"Processing {len(config.apps)} apps in parallel with {max_workers} workers")

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        # Submitting everything first lets independent apps finish even if one app fails early.
        future_to_app = {}
        for app_name in config.apps:
            future = executor.submit(process_single_app, app_name, config, caches, updates_info.get(app_name))
            future_to_app[future] = app_name
        total_apps = len(config.apps)

        for completed_count, future in enumerate(as_completed(future_to_app), 1):
            app_name = future_to_app[future]
            try:
                app_updates = future.result()
                updates_info.update(app_updates)
                successful_apps.add(app_name)
                logger.info(f"Progress: {completed_count}/{total_apps} apps completed ({app_name})")
            except OperationCancelledError:
                logger.info(f"Progress: {completed_count}/{total_apps} apps completed ({app_name} - CANCELLED)")
            except Exception as e:  # noqa: BLE001
                logger.info(f"Progress: {completed_count}/{total_apps} apps completed ({app_name} - FAILED)")
                _record_failed_app(app_name, e, failed_apps)


def _raise_if_no_apps_succeeded(failed_apps: list[str], successful_apps: set[str]) -> None:
    """Fail if no requested app completed in this run."""
    if successful_apps:
        if failed_apps:
            msg = f"Failed to build {len(failed_apps)} app(s): {', '.join(sorted(failed_apps))}"
            logger.warning(f"{msg}. Continuing because {len(successful_apps)} app(s) completed successfully.")
        return

    msg = f"Failed to build {len(failed_apps)} app(s): {', '.join(sorted(failed_apps))}"
    raise PatchingFailedError(msg)


def main() -> None:
    """Entry point."""
    env = Env()
    env.read_env()
    config = BuilderConfig(env)
    updates_info = {}
    failed_apps: list[str] = []
    successful_apps: set[str] = set()
    Downloader.extra_downloads(config)
    if not config.dry_run:
        check_java()
        delete_old_changelog()
        updates_info = load_older_updates(env)

    logger.info(f"Will Patch only {len(config.apps)} apps-:\n{config.apps}")

    if config.disable_caching:
        # The cache containers still satisfy helper signatures, but callers skip reading or populating them.
        logger.info("Download and resource caches are disabled for this run.")

    caches = _build_caches()

    try:
        if len(config.apps) == 1 or config.ci_test:
            _process_apps_sequentially(config, caches, updates_info, failed_apps, successful_apps)
        else:
            _process_apps_in_parallel(config, caches, updates_info, failed_apps, successful_apps)
    finally:
        # Always write partial metadata for successful apps before surfacing the aggregate failure.
        write_changelog_to_file(updates_info)
        # Only generate export for apps that were successfully processed, not stale entries from past builds.
        export_info = {k: v for k, v in updates_info.items() if k in successful_apps}
        generate_obtainium_export(export_info, config)
        write_per_app_changelogs(export_info)

    _raise_if_no_apps_succeeded(failed_apps, successful_apps)


if __name__ == "__main__":
    coordinator = get_coordinator()
    coordinator.install()
    try:
        main()
    except KeyboardInterrupt:
        logger.error("Script halted because of keyboard interrupt.")
        sys.exit(1)
    finally:
        if coordinator.guarantees_cleanup:
            coordinator.uninstall()
