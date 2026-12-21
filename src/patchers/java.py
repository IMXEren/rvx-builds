"""Shared backend for ReVanced and Morphe JARs."""

from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING, Any, ClassVar

from loguru import logger

from src.cli_args import append_cli_argument, is_arg_enabled
from src.patchers.java_listing import convert_command_output_to_json
from src.structs.patches import PatchListing

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from src.structs.patches import LoadedOptionValue, OptionEnvResolver

LEGACY_KEYSTORE_ARGS = [
    "--keystore-entry-alias=alias",
    "--keystore-entry-password=ReVanced",
    "--keystore-password=ReVanced",
]


class JavaPatcher:
    """Run a Java CLI and read its text patch listing."""

    split_inputs: ClassVar[frozenset[str]] = frozenset()
    force_unlisted: ClassVar[bool] = True
    accepts_partial_output: ClassVar[bool] = True
    ordered_abis: ClassVar[bool] = False

    @staticmethod
    def cli_asset_filter() -> str:
        """Match CLI JAR assets."""
        return ".*jar"

    @staticmethod
    def launcher(path: Path) -> list[str]:
        """Run the CLI JAR through Java."""
        return ["java", "-jar", str(path)]

    @staticmethod
    def bundle_signer_args(_keys: list[str]) -> list[str]:
        """No signer flags are needed for Java bundles."""
        return []

    @staticmethod
    def keystore_args(path: Path, flags: dict[str, list[str]], *, old_key: bool) -> list[str]:
        """Pass the app's signing key to the Java CLI."""
        args: list[str] = []
        append_cli_argument(args, flags["KEYSTORE"], [str(path)])
        if old_key:
            append_cli_argument(args, flags["KEYSTORE_OLD"])
        return args

    @staticmethod
    @contextmanager
    def patch_output(
        _source: Path,
        output: Path,
        _editor: Path,
        sign: Callable[[Path, Path], None],
        *,
        builder_signing: bool = False,
    ) -> Iterator[Path]:
        """Keep inline signing material out of the Java CLI."""
        if not builder_signing:
            yield output
            return
        output.unlink(missing_ok=True)
        with TemporaryDirectory(prefix="patch-", dir=output.parent) as directory:
            intermediate = Path(directory) / "patched.apk"
            yield intermediate
            sign(intermediate, output)

    @staticmethod
    def architecture_args(archs: list[str] | None, available: list[str], flags: dict[str, list[str]]) -> list[str]:
        """Apply the Java CLI's supported library filters."""
        if archs is None:
            return []
        excluded = set(available) - set(archs)
        if not excluded:
            return []
        args: list[str] = []
        if is_arg_enabled(flags["STRIPLIBS"]):
            append_cli_argument(args, flags["STRIPLIBS"], [",".join(archs)])
        elif is_arg_enabled(flags["RIP_LIB"]):
            append_cli_argument(args, flags["RIP_LIB"], sorted(excluded))
        return args

    @classmethod
    def _format_option_value(cls, value: LoadedOptionValue, resolve_env: OptionEnvResolver) -> str:
        if isinstance(value, bool):
            return str(value).lower()
        if isinstance(value, (int, float)):
            return str(value)
        if isinstance(value, list):
            items = ",".join(cls._format_option_value(item, resolve_env) for item in value)
            return f'"[{items}]"'
        if value:
            _, raw = resolve_env(value)
            return f'"{value}"' if raw is None else raw.get_secret_value()
        return "null"

    @classmethod
    def option_values(
        cls,
        _reference: str,
        key: str,
        value: LoadedOptionValue,
        resolve_env: OptionEnvResolver,
    ) -> list[str]:
        """Encode an option in the Java CLI's key-value syntax."""
        if value in (None, "", []):
            return [key]
        return [f"{key}={cls._format_option_value(value, resolve_env)}"]

    @classmethod
    def index_offsets(
        cls,
        _cli: Path,
        _bundles: dict[Path, list[dict[Any, Any]]],
        _flags: dict[str, list[str]],
    ) -> dict[str, int]:
        """Bundle-local indices require no offset."""
        return {}

    @staticmethod
    def _listing_args(flags: dict[str, list[str]]) -> dict[str, list[str]]:
        # Filtering can hide patches that the CLI will still run.
        return flags | {"FILTER_PACKAGE_NAME": []} if is_arg_enabled(flags.get("FILTER_PACKAGE_NAME", [])) else flags

    @classmethod
    def list_patches(cls, cli: Path, bundle: Path, flags: dict[str, list[str]]) -> PatchListing:
        """Read the full patch listing for builder selection."""
        listing_args = cls._listing_args(flags)
        if listing_args is not flags:
            logger.warning("Ignoring FILTER_PACKAGE_NAME for build selection. Use PATCH_SELECTION to select patches.")
        return PatchListing(convert_command_output_to_json(str(cli), str(bundle), listing_args))
