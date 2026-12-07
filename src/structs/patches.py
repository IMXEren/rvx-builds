"""Patches types."""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, NotRequired, TypedDict

if TYPE_CHECKING:
    from collections.abc import Callable

    from src.structs.secret import SecretStr


@dataclass(frozen=True, slots=True)
class PatchListing:
    """A bundle's patch metadata and optional signer."""

    patches: list[dict[Any, Any]]
    signer: str | None = None


class OptionInfo(TypedDict):
    """Represents the option fields parsed from the cli output."""

    name: str
    description: str
    required: bool
    key: str
    default: str
    possible_values: list[str]
    type: str  ## Java/Kotlin type


class PatchInfo(TypedDict):
    """Represents the patch fields used when patching."""

    name: str
    description: str
    app: str  ## package name
    version: str  ## preferred version
    options: list[OptionInfo]
    bundle_file: str | None  ## source patch bundle filename
    enabled: NotRequired[bool]  ## CLI default enabled state
    cli_ref: NotRequired[str]
    cli_index: NotRequired[int]


class CompatiblePackage(TypedDict):
    """Represents one compatible package parsed from CLI output."""

    name: str
    versions: list[str] | None
    version_codes: NotRequired[dict[str, dict[str, list[int]]]]  ## version name to arch to version codes


type LoadedOptionValue = str | bool | int | float | list[Any] | None
# The boolean distinguishes a missing env reference from a literal string.
type OptionEnvResolver = Callable[[str], tuple[bool, SecretStr | None]]


class LoadedOption(TypedDict):
    """Represents the fields of a single patch option, which are used to define `options.json`."""

    key: str
    value: LoadedOptionValue


class LoadedPatchOption(TypedDict):
    """Represents the fields which are used to define `options.json`."""

    patchName: str
    options: list[LoadedOption]
