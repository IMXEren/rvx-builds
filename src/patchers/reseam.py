"""Native Reseam CLI integration."""

import json
import os
import platform
import re
from contextlib import contextmanager
from pathlib import Path
from subprocess import CalledProcessError
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING, Any, ClassVar, Literal, NotRequired, TypedDict, cast
from zipfile import BadZipFile

from loguru import logger

from src.apks.merge import merge_split_apks, normalize_base_manifest
from src.cli_args import LIST_PATCHES_KEYS, PATCH_KEYS, POSITIONAL_ARG, append_cli_argument
from src.exceptions import PatchesJsonLoadError, PatchingFailedError
from src.patchers.process import run_command_and_capture_output
from src.structs.patches import CompatiblePackage, OptionInfo, PatchListing
lazy from src.structs.patches import LoadedOptionValue, OptionEnvResolver

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

SPLIT_SUFFIXES = frozenset({".apkm", ".apks", ".xapk"})
APKEDITOR_XML_LINK_ERROR = b"Resource id string item is already linked"


class _Package(TypedDict):
    package: str
    versions: list[str]


class _Compatibility(TypedDict):
    kind: Literal["packages", "universal"]
    packages: NotRequired[list[_Package]]


class _Option(TypedDict):
    key: str
    title: str
    description: str
    required: bool
    option_type: str


class _Patch(TypedDict):
    bundle: str
    id: str
    name: str
    hidden: bool
    description: str
    enabled_by_default: bool
    compatibility: _Compatibility
    options: list[_Option]


class _Bundle(TypedDict):
    name: str
    public_key: str | None
    problem: str | None


class _Listing(TypedDict):
    bundles: list[_Bundle]
    patches: list[_Patch]


def cli_asset_filter() -> str:
    """Select the published binary for the builder, not the target Android ABI."""
    system = platform.system()
    machine = platform.machine().lower()
    if machine not in {"x86_64", "amd64"} or system not in {"Linux", "Windows"}:
        msg = f"Reseam CLI supports x64 Linux and Windows builders only (got {system} {machine})."
        raise PatchingFailedError(msg)
    binary = "reseam-windows-x64.exe" if system == "Windows" else "reseam-linux-x64"
    return rf"(?:^|/){re.escape(binary)}$"


def executable(path: Path) -> str:
    """Make a downloaded Linux binary executable and return its absolute path."""
    if os.name != "nt" and not os.access(path, os.X_OK):
        path.chmod(path.stat().st_mode | 0o100)
    return str(path.resolve())


def _option(option: _Option) -> OptionInfo:
    return OptionInfo(
        key=option["key"],
        name=option["title"],
        description=option["description"],
        required=option["required"],
        default="",
        possible_values=[],
        type=option["option_type"],
    )


def _patch(item: _Patch) -> dict[Any, Any]:
    # Reseam matches a version name OR a code. Codes are not paired with names or ABIs.
    packages = [
        CompatiblePackage(name=package["package"], versions=package["versions"] or None)
        for package in item["compatibility"].get("packages", [])
    ]
    return {
        "name": item["name"],
        "cli_ref": f"{item['bundle']}/{item['id']}",
        "description": item["description"],
        "compatiblePackages": packages or None,
        "use": item["enabled_by_default"],
        "options": [_option(option) for option in item["options"]],
    }


def list_patches(cli: Path, bundle: Path, flags: dict[str, list[str]]) -> PatchListing:
    """Read verified metadata without executing bundle code."""
    args = [executable(cli)]
    for key in ("CMD", "INDEX", "PACKAGES", "UNIVERSAL", "VERSIONS", "OPTIONS", "DESCRIPTIONS", "FILTER_PACKAGE_NAME"):
        append_cli_argument(args, flags[key])
    append_cli_argument(args, flags["PATCHES"], [str(bundle)])
    append_cli_argument(args, flags["PATCHES_POST"])
    try:
        listing = cast("_Listing", json.loads(run_command_and_capture_output(args)))
        (inspected,) = listing["bundles"]
        signer = inspected["public_key"]
        if inspected["problem"] or not signer or re.fullmatch(r"[0-9a-fA-F]{64}", signer) is None:
            msg = f"Cannot use Reseam bundle {bundle.name}: {inspected['problem'] or 'no valid signer'}"
            raise PatchesJsonLoadError(msg)
        return PatchListing([_patch(item) for item in listing["patches"] if not item["hidden"]], signer)
    except (TypeError, ValueError, KeyError) as exc:
        msg = f"Invalid Reseam metadata for {bundle.name}"
        raise PatchesJsonLoadError(msg) from exc


class ReseamPatcher:
    """Run the native Reseam executable and read its signed bundle metadata."""

    split_inputs: ClassVar[frozenset[str]] = SPLIT_SUFFIXES
    bundle_formats: ClassVar[tuple[str, ...]] = (".reseam",)
    default_cli = "https://github.com/Reseam/reseam/releases/latest"
    force_unlisted: ClassVar[bool] = False
    accepts_partial_output: ClassVar[bool] = False
    ordered_abis: ClassVar[bool] = True
    list_args: ClassVar[dict[str, list[str]]] = {key: [] for key in sorted(LIST_PATCHES_KEYS)} | {
        "CMD": ["bundle", "list", "--json"],
        "PATCHES": [POSITIONAL_ARG],
    }
    patch_args: ClassVar[dict[str, list[str]]] = {key: [] for key in sorted(PATCH_KEYS)} | {
        "APK": [POSITIONAL_ARG],
        "CMD": ["patch", "--preset", "none"],
        "CONTINUE_ON_ERROR": ["--leave-out-failed"],
        "DISABLED": ["--disable"],
        "ENABLED": ["--enable"],
        "FORCE": ["--ignore-versions"],
        "OPTIONS": ["--option"],
        "OUTPUT": ["--output"],
        "PATCHES": ["--bundle"],
    }
    cli_asset_filter = staticmethod(cli_asset_filter)
    list_patches = staticmethod(list_patches)
    index_offsets = None
    indexed_option_keys = None

    @staticmethod
    def selection_key(_name: str, _bundle: str | None) -> None:
        """Qualified Reseam references do not collide by display name."""

    option_key = selection_key

    @staticmethod
    def architecture_args(archs: list[str] | None, _available: list[str], _flags: dict[str, list[str]]) -> list[str]:
        """Pass the target device's ABI preference order."""
        return [part for arch in archs or () for part in ("--abi", arch)]

    @staticmethod
    def keystore_args(_path: Path, _flags: dict[str, list[str]], *, old_key: bool) -> list[str]:
        """Keep the app's key out of the Reseam command."""
        del old_key
        return []

    @staticmethod
    def intermediate_signing_args(_output: Path) -> list[str]:
        """Use Reseam's implicit intermediate signing key."""
        return []

    @classmethod
    @contextmanager
    def patch_output(
        cls,
        source: Path,
        output: Path,
        editor: Path,
        sign: Callable[[Path, Path], None],
        *,
        builder_signing: bool = False,
    ) -> Iterator[Path]:
        """Keep Reseam's intermediates private and publish a single signed APK."""
        del builder_signing
        output.unlink(missing_ok=True)
        with TemporaryDirectory(prefix="patch-", dir=output.parent) as directory:
            work = Path(directory)
            apk = work / "patched.apk"
            if source.suffix.lower() in cls.split_inputs:
                splits = work / "patched.apks"
                yield splits
                cls.merge_output(editor, splits, apk)
            else:
                yield apk
            sign(apk, output)

    @staticmethod
    def merge_output(editor: Path, source: Path, output: Path) -> None:
        """Merge patched splits, normalizing a sparse manifest if APKEditor rejects it."""
        try:
            try:
                merge_split_apks(editor, source, output)
            except CalledProcessError as exc:
                if APKEDITOR_XML_LINK_ERROR not in (exc.stderr or b""):
                    raise
                logger.debug("Normalizing the Reseam base manifest before retrying APKEditor.")
                normalized = source.with_name("normalized.apks")
                normalize_base_manifest(source, normalized)
                merge_split_apks(editor, normalized, output)
        except (CalledProcessError, OSError, BadZipFile, KeyError) as exc:
            detail = (exc.stderr or exc.stdout) if isinstance(exc, CalledProcessError) else None
            reason = detail.decode(errors="replace").strip() if detail else str(exc)
            msg = f"Could not merge the patched splits: {reason}"
            raise PatchingFailedError(msg) from exc

    @staticmethod
    def bundle_signer_args(keys: list[str]) -> list[str]:
        """Accept signers from the configured bundles."""
        if not keys:
            msg = "No signed Reseam bundles were inspected."
            raise PatchingFailedError(msg)
        return [part for key in keys for part in ("--trust", key)]

    @staticmethod
    def option_values(
        reference: str,
        key: str,
        value: LoadedOptionValue,
        resolve_env: OptionEnvResolver,
    ) -> list[str]:
        """Encode one flag per option value in the supplied order."""
        values = (value or [""]) if isinstance(value, list) else [value]
        arguments = []
        for literal in values:
            item = literal
            if isinstance(item, str):
                is_reference, raw = resolve_env(item)
                if is_reference:
                    item = raw.get_secret_value() if raw is not None else None
            if item is not None:
                arguments.append(f"{reference}.{key}={str(item).lower() if isinstance(item, bool) else item}")
        return arguments

    @staticmethod
    def launcher(path: Path) -> list[str]:
        """Run the native CLI directly."""
        return [executable(path)]
