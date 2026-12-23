"""Read native ABIs from APK entries, including APKs inside split archives."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING
from zipfile import BadZipFile, ZipFile

if TYPE_CHECKING:
    from pathlib import Path

# Match Android's native library naming for non-debuggable APKs.
_NATIVE_LIBRARY = re.compile(r"lib/([^/]+)/lib[A-Za-z0-9+,.=_-]*\.so")


def _native_abis(apk: ZipFile) -> set[str]:
    return {match[1] for item in apk.infolist() if (match := _NATIVE_LIBRARY.fullmatch(item.filename))}


def read_apk_abis(path: Path, *, include_splits: bool = False) -> set[str] | None:
    """Return native ABIs, empty for a noarch APK, or None if the format is unreadable."""
    try:
        with ZipFile(path) as archive:
            if not include_splits or "AndroidManifest.xml" in archive.namelist():
                return _native_abis(archive)
            splits = [item for item in archive.infolist() if item.filename.lower().endswith(".apk")]
            if splits:
                abis: set[str] = set()
                for split in splits:
                    with archive.open(split) as entry, ZipFile(entry) as apk:
                        abis.update(_native_abis(apk))
                return abis
    except (OSError, BadZipFile, NotImplementedError):
        return None
    return None
