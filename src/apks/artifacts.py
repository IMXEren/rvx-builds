"""Identities for raw, prepared, and in-run APK caches."""

from dataclasses import dataclass, field
from hashlib import file_digest, sha256
from threading import Lock
from typing import TYPE_CHECKING
lazy from pathlib import Path

if TYPE_CHECKING:
    from src.apks.repack import SplitFilters
    from src.apks.variant_sorter import Arch


def cache_id(*parts: str) -> str:
    """Hash the individual identity fields without persisting URLs or credentials."""
    digest = sha256()
    for part in parts:
        value = part.encode()
        digest.update(len(value).to_bytes(8, "big"))
        digest.update(value)
    return digest.hexdigest()


def file_id(path: Path) -> str:
    """Identify an artifact by its bytes, independent of its name and timestamps."""
    with path.open("rb") as source:
        return file_digest(source, "sha256").hexdigest()


@dataclass(frozen=True, slots=True)
class TargetVersionCode:
    """One ABI's advertised version code for a version name."""

    version: str
    abi: Arch
    code: int


@dataclass(frozen=True, slots=True)
class ApkDownloadKey:
    """Inputs that can change which APK an in-run request receives."""

    source: str
    package: str
    versions: tuple[str, ...]
    archs: tuple[str, ...]
    version_codes: frozenset[TargetVersionCode]
    split_inputs: frozenset[str]
    device_spec_id: str | None
    target_abis: tuple[str, ...] | None = None
    direct: bool = False
    device_profile: str = ""
    device_properties: str = ""


@dataclass(frozen=True, slots=True)
class CachedApk:
    """Prepared artifact shared by equivalent requests in one run."""

    file_name: str
    url: str
    version: str


@dataclass(slots=True)
class ApkDownloadCache:
    """Allow distinct requests to run concurrently while coalescing equal requests."""

    entries: dict[ApkDownloadKey, CachedApk] = field(default_factory=dict)
    _locks: dict[ApkDownloadKey, Lock] = field(default_factory=dict, init=False)
    _guard: Lock = field(default_factory=Lock, init=False)

    def lock_for(self, key: ApkDownloadKey) -> Lock:
        """Return the lock shared by callers of a single APK request."""
        with self._guard:
            return self._locks.setdefault(key, Lock())


@dataclass(frozen=True, slots=True)
class RepackSpec:
    """Inputs that change the APK entries retained in a repacked archive."""

    filters: SplitFilters
    suffix: str


@dataclass(frozen=True, slots=True)
class MergeSpec:
    """APKEditor identity for a merged APK."""

    editor_id: str


@dataclass(frozen=True, slots=True)
class CopySpec:
    """Target suffix for an archive stored under the wrong file extension."""

    suffix: str


type Preparation = RepackSpec | MergeSpec | CopySpec


@dataclass(frozen=True, slots=True)
class PreparedApkKey:
    """Identity of one transformation of an immutable input."""

    input_id: str
    operation: Preparation

    def cache_id(self) -> str:
        """Name the cached result without depending on dataclass repr."""
        match self.operation:
            case RepackSpec(filters, suffix):
                return cache_id("repack-v1", self.input_id, suffix, *sorted(filters.archs), ":", *sorted(filters.dpis))
            case MergeSpec(editor_id):
                return cache_id("merge-v1", self.input_id, editor_id)
            case CopySpec(suffix):
                return cache_id("copy-v1", self.input_id, suffix)
