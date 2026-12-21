"""ReVanced backend."""

from typing import TYPE_CHECKING, Any, ClassVar

from src.cli_args import POSITIONAL_ARG
from src.exceptions import PatchingFailedError
from src.patchers.java import LEGACY_KEYSTORE_ARGS, JavaPatcher
from src.patchers.java_listing import convert_command_output_to_json

if TYPE_CHECKING:
    from pathlib import Path


class ReVancedPatcher(JavaPatcher):
    """ReVanced CLI."""

    bundle_formats: ClassVar[tuple[str, ...]] = (".rvp", ".jar")
    default_cli = "https://github.com/revanced/revanced-cli/releases/latest"

    # ReVanced defaults these listing fields on. Passing the bare flags turns them off.
    list_args: ClassVar[dict[str, list[str]]] = {
        "CMD": ["list-patches"],
        "DESCRIPTIONS": [],
        "FILTER_PACKAGE_NAME": [],
        "INDEX": [],
        "OPTIONS": ["--options=true"],
        "PACKAGES": ["--packages=true"],
        "PATCHES": ["-p"],
        "PATCHES_POST": ["-b"],
        "UNIVERSAL": [],
        "VERSIONS": ["--versions=true"],
    }
    patch_args: ClassVar[dict[str, list[str]]] = {
        "APK": [POSITIONAL_ARG],
        "CMD": ["patch"],
        "CONTINUE_ON_ERROR": [],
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
        "PATCHES_POST": ["-b"],
        "PURGE": ["--purge"],
        "RIP_LIB": [],
        "STRIPLIBS": [],
        "TEMPORARY_FILES_PATH": ["-t"],
        "BYTECODE_MODE": [],
    }

    @classmethod
    def intermediate_signing_args(cls, output: Path) -> list[str]:
        """Generate a disposable key beside the intermediate output."""
        return cls.keystore_args(output.with_name("temporary.keystore"), cls.patch_args, old_key=False)

    @staticmethod
    def selection_key(name: str, _bundle: str | None) -> tuple[str | None, str]:
        """ReVanced applies name selectors across the combined list."""
        return None, name

    option_key = selection_key
    indexed_option_keys = None

    @classmethod
    def index_offsets(
        cls,
        cli: Path,
        bundles: dict[Path, list[dict[Any, Any]]],
        flags: dict[str, list[str]],
    ) -> dict[str, int]:
        """Verify individual listings map to the combined ReVanced index space."""
        if len(bundles) <= 1:
            return {}
        combined = convert_command_output_to_json(str(cli), [str(path) for path in bundles], cls._listing_args(flags))
        actual = {patch.get("cli_index"): patch for patch in combined}
        offsets: dict[str, int] = {}
        offset = 0
        for bundle, patches in bundles.items():
            offsets[bundle.name] = offset
            for patch in patches:
                index = patch.get("cli_index")
                if not isinstance(index, int) or actual.get(offset + index) != {**patch, "cli_index": offset + index}:
                    msg = "ReVanced combined patch indices do not match the individual bundle listings."
                    raise PatchingFailedError(msg)
            offset += len(patches)
        if offset != len(combined) or offset != len(actual):
            msg = "ReVanced combined patch listing has missing or repeated indices."
            raise PatchingFailedError(msg)
        return offsets
