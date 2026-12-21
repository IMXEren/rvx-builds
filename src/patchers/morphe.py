"""Morphe backend."""

from typing import TYPE_CHECKING, Any, ClassVar

from src.cli_args import POSITIONAL_ARG
from src.patchers.java import LEGACY_KEYSTORE_ARGS, JavaPatcher

if TYPE_CHECKING:
    from pathlib import Path


class MorphePatcher(JavaPatcher):
    """Morphe CLI accepts APKMirror split archives directly."""

    bundle_formats: ClassVar[tuple[str, ...]] = (".mpp",)
    default_cli = "https://github.com/MorpheApp/morphe-desktop/releases/latest"
    split_inputs = frozenset({".apkm"})
    # Morphe defaults index, descriptions and universal listing on.
    list_args: ClassVar[dict[str, list[str]]] = {
        "CMD": ["list-patches"],
        "DESCRIPTIONS": [],
        "FILTER_PACKAGE_NAME": [],
        "INDEX": [],
        "OPTIONS": ["--with-options=true"],
        "PACKAGES": ["--with-packages=true"],
        "PATCHES": ["--patches"],
        "PATCHES_POST": [],
        "UNIVERSAL": [],
        "VERSIONS": ["--with-versions=true"],
    }
    patch_args: ClassVar[dict[str, list[str]]] = {
        "APK": [POSITIONAL_ARG],
        "CMD": ["patch"],
        "CONTINUE_ON_ERROR": ["--continue-on-error"],
        "DISABLED": ["-d"],
        "DISABLED_INDEX": ["--di"],
        "ENABLED": ["-e"],
        "ENABLED_INDEX": ["--ei"],
        "EXCLUSIVE": ["--exclusive"],
        "EXTRA_FLAGS": [],
        "FORCE": ["--force"],
        "KEYSTORE": ["--keystore"],
        "KEYSTORE_OLD": LEGACY_KEYSTORE_ARGS,
        "OPTIONS": ["-O"],
        "OUTPUT": ["-o"],
        "PATCHES": ["-p"],
        "PATCHES_POST": [],
        "PURGE": [],
        "RIP_LIB": [],
        "STRIPLIBS": ["--striplibs"],
        # Morphe otherwise shares a temp directory across patch runs.
        "TEMPORARY_FILES_PATH": ["-t"],
        "BYTECODE_MODE": [],
    }

    @staticmethod
    def intermediate_signing_args(_output: Path) -> list[str]:
        """Let the builder sign Morphe's unsigned intermediate output."""
        return ["--unsigned"]

    @staticmethod
    def selection_key(name: str, bundle: str | None) -> tuple[str | None, str]:
        """Morphe matches names case-insensitively within each bundle."""
        return bundle, name.lower()

    @staticmethod
    def option_key(name: str, bundle: str | None) -> tuple[str | None, str]:
        """Morphe stores options by exact name within each bundle."""
        return bundle, name

    @classmethod
    def indexed_option_keys(
        cls,
        bundles: dict[str, list[dict[Any, Any]]],
        configured: set[tuple[str | None, str]],
    ) -> set[tuple[str | None, str]]:
        """Use indices when Morphe's first case-insensitive match might be another patch."""
        keys = {cls.selection_key(name, bundle): name for bundle, name in configured}
        indexed = set()
        for bundle, patches in bundles.items():
            for patch in patches:
                name = patch["name"]
                key = cls.selection_key(name, bundle)
                if key in keys and keys[key] != name:
                    indexed.add(key)
        return indexed
