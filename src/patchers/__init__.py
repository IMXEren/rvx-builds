"""Integrations for supported patching tools."""

from copy import deepcopy
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Final
from urllib.parse import urlsplit

from loguru import logger

from src.cli_args import LIST_PATCHES_KEYS, PATCH_KEYS, parse_arg_overrides
from src.exceptions import DownloadError, PatchingFailedError
from src.patchers.morphe import MorphePatcher
from src.patchers.reseam import ReseamPatcher
from src.patchers.revanced import ReVancedPatcher

DEFAULT_CLI_PROFILE: Final[str] = "revanced-cli"
MORPHE_PROFILE: Final[str] = "morphe-cli"
RESEAM_PROFILE: Final[str] = "reseam-cli"

type Patcher = ReVancedPatcher | MorphePatcher | ReseamPatcher

_PATCHERS: dict[str, Patcher] = {
    DEFAULT_CLI_PROFILE: ReVancedPatcher(),
    MORPHE_PROFILE: MorphePatcher(),
    RESEAM_PROFILE: ReseamPatcher(),
}

_BUNDLE_PROFILES = {suffix: profile for profile, backend in _PATCHERS.items() for suffix in backend.bundle_formats}


def bundle_profile(file_name: str) -> str | None:
    """Identify the backend from a patch bundle filename."""
    return _BUNDLE_PROFILES.get(PurePosixPath(file_name).suffix.lower())


@dataclass(frozen=True, slots=True)
class BundleAssetFilter:
    """Select a supported release asset, preferring current formats within one backend."""

    profile: str = ""

    def select(self, assets: tuple[tuple[str, str], ...], release_url: str) -> tuple[str, str]:
        """Return the asset URL and bundle suffix, which may be absent from the URL itself."""
        matches: dict[str, dict[str, str]] = {}
        for name, url in assets:
            suffix = PurePosixPath(name).suffix.lower()
            if suffix not in _BUNDLE_PROFILES:
                suffix = PurePosixPath(urlsplit(url).path).suffix.lower()
            profile = _BUNDLE_PROFILES.get(suffix)
            if profile and (not self.profile or profile == self.profile):
                matches.setdefault(profile, {}).setdefault(suffix, url)
        if not matches:
            msg = f"No {self.profile or 'supported'} patch bundle asset found."
            raise DownloadError(msg, url=release_url)
        if len(matches) > 1:
            backends = ", ".join(sorted(matches))
            msg = f"Release has patch bundles for {backends}. Set CLI_ARGSF or use an exact asset URL."
            raise DownloadError(msg, url=release_url)
        profile, urls = next(iter(matches.items()))
        return next((urls[suffix], suffix) for suffix in patcher_for(profile).bundle_formats if suffix in urls)


def configured_cli_profile(value: str) -> str:
    """Normalize and validate an explicit profile before it can filter assets."""
    name = value.strip().lower()
    if name and name not in _PATCHERS:
        msg = f"Unknown CLI_ARGSF profile {name!r}. Use one of: {', '.join(_PATCHERS)}."
        raise PatchingFailedError(msg)
    return name


def patcher_for(profile: str) -> Patcher:
    """Return the backend for the selected argument profile."""
    return _PATCHERS.get(profile, _PATCHERS[DEFAULT_CLI_PROFILE])


def resolve_cli_profile(profile_name: str | None) -> dict[str, dict[str, list[str]]]:
    """Copy the selected backend's defaults for app-specific overrides."""
    name = (profile_name or DEFAULT_CLI_PROFILE).strip().lower()
    if name not in _PATCHERS:
        logger.warning("Unknown CLI argument profile `{}`. Falling back to `{}`.", name, DEFAULT_CLI_PROFILE)
    patcher = patcher_for(name)
    return {"list_patches": deepcopy(patcher.list_args), "patch": deepcopy(patcher.patch_args)}


def merge_cli_arg_maps(
    profile_name: str | None,
    global_overrides: tuple[str | None, str | None],
    app_overrides: tuple[str | None, str | None] = (None, None),
) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """Global overrides apply first and app overrides take precedence."""
    maps = resolve_cli_profile(profile_name)
    lists, patches = maps["list_patches"], maps["patch"]
    for list_override, patch_override in (global_overrides, app_overrides):
        lists.update(parse_arg_overrides(list_override, LIST_PATCHES_KEYS))
        patches.update(parse_arg_overrides(patch_override, PATCH_KEYS))
    return lists, patches
