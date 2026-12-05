"""Revanced Configurations."""

from pathlib import Path
from typing import Self

lazy from environs import Env

from src.cli_args import DEFAULT_CLI_PROFILE
from src.githosts import parse_hosts
from src.utils import default_build, default_cli, default_patches, possible_archs, resource_folder


class RevancedConfig(object):
    """Revanced Configurations."""

    def __init__(self: Self, env: Env) -> None:
        self.env = env
        self.temp_folder_name = resource_folder
        self.temp_folder = Path(self.temp_folder_name)
        self.ci_test = env.bool("CI_TEST", False)
        self.existing_downloaded_apks = env.list("EXISTING_DOWNLOADED_APKS", [])
        self.github_pat = env.str("GITHUB_PAT", None)
        self.gitlab_pat = env.str("GITLAB_PAT", None)
        self.git_hosts = parse_hosts(env.str("GIT_HOSTS", "{}"))
        self.dry_run = env.bool("DRY_RUN", False)
        self.global_cli_dl = env.str("GLOBAL_CLI_DL", default_cli)
        self.global_patches_dl = env.str("GLOBAL_PATCHES_DL", default_patches)
        self.global_keystore_name = env.str("GLOBAL_KEYSTORE_FILE_NAME", "revanced.keystore")
        self.global_options_file = env.str("GLOBAL_OPTIONS_FILE", "options.yml")
        self.global_archs_to_build = env.list("GLOBAL_ARCHS_TO_BUILD", possible_archs)
        self.extra_download_files: list[str] = env.list("EXTRA_FILES", [])
        self.apk_editor = "apkeditor-output.jar"
        self.extra_download_files.append("https://github.com/REAndroid/APKEditor@apkeditor.jar")
        self.apps = sorted(env.list("PATCH_APPS", default_build))
        self.global_old_key = env.bool("GLOBAL_OLD_KEY", True)
        self.global_normalize_patch_names = env.bool("GLOBAL_NORMALIZE_PATCH_NAMES", True)
        # This profile controls the default CLI flag family (revanced v5/v6/morphe) for all apps.
        self.global_cli_argsf = env.str("GLOBAL_CLI_ARGSF", DEFAULT_CLI_PROFILE)
        # This env allows global overrides for `list-patches` key-value argument map.
        self.global_cli_lpargs = env.str("GLOBAL_CLI_LPARGS", "")
        # This env allows global overrides for `patch` key-value argument map.
        self.global_cli_pargs = env.str("GLOBAL_CLI_PARGS", "")
        # CLI temp paths stay under the mounted artifact folder so parallel patchers keep isolated work directories.
        self.cli_temp_folder_name = env.str("CLI_TEMP_FOLDER_NAME", "patch-source-temporary-files")
        self.max_resource_workers = env.int("MAX_RESOURCE_WORKERS", 3)
        self.max_parallel_apps = env.int("MAX_PARALLEL_APPS", 4)
        self.disable_caching = env.bool("DISABLE_CACHING", False)
        self.obtainium_export = env.bool("OBTAINIUM_EXPORT", False)
        self.obtainium_github_tag = env.str("OBTAINIUM_GITHUB_TAG", "latest")
        self.obtainium_gh_private_export = env.str("OBTAINIUM_GH_PRIVATE_EXPORT", None)
        self.repack_split_apks = env.bool("REPACK_SPLIT_APKS", False)
        self.device_spec = self.temp_folder / "device-spec.json"
        self.apkeep_device_name = env.str("APKEEP_DEVICE_NAME", None)
        self.apkeep_device_file = env.str("APKEEP_DEVICE_FILE", None)
