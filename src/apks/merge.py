"""Merge split APKs with APKEditor."""

import os
import subprocess
from copy import copy
from shutil import copyfileobj, which
from typing import TYPE_CHECKING
from zipfile import ZipFile

from src.apks.tools import find_sdk_tool
from src.exceptions import PatchingFailedError

if TYPE_CHECKING:
    from pathlib import Path


def merge_split_apks(editor: Path, source: Path, output: Path) -> None:
    """Run the same merger for downloaded and patched split archives."""
    output.unlink(missing_ok=True)
    subprocess.run(
        ["java", "-jar", str(editor), "m", "-i", str(source), "-o", str(output)],
        capture_output=True,
        check=True,
    )


MANIFEST = "AndroidManifest.xml"
BASE_APK = "base.apk"


def _normalize_manifest(manifest: bytes, work: Path) -> bytes:
    sdk_tool = "aapt2.exe" if os.name == "nt" else "aapt2"
    tool = find_sdk_tool(sdk_tool) or which("aapt2")
    if not tool:
        msg = "Install Android SDK Build Tools to normalize the patched manifest with AAPT2."
        raise PatchingFailedError(msg)
    source, proto, binary = (work / f"manifest-{kind}.apk" for kind in ("original", "proto", "binary"))
    with ZipFile(source, "w") as archive:
        archive.writestr(MANIFEST, manifest)
    for fmt, original, output in (("proto", source, proto), ("binary", proto, binary)):
        subprocess.run(
            [str(tool), "convert", "--output-format", fmt, "-o", str(output), str(original)],
            capture_output=True,
            check=True,
        )
    with ZipFile(binary) as archive:
        return archive.read(MANIFEST)


def normalize_base_manifest(source: Path, output: Path) -> None:
    """Re-encode the base manifest without converting the app's dex or resources."""
    work = output.parent
    base = work / "source-base.apk"
    with ZipFile(source) as splits:
        with splits.open(BASE_APK) as original, base.open("wb") as dest:
            copyfileobj(original, dest)
        with ZipFile(base) as original, ZipFile(output, "w") as rebuilt:
            manifest = _normalize_manifest(original.read(MANIFEST), work)
            for split in splits.infolist():
                with rebuilt.open(copy(split), "w") as target:
                    if split.filename != BASE_APK:
                        with splits.open(split) as component:
                            copyfileobj(component, target)
                        continue
                    with ZipFile(target, "w") as new_base:
                        for item in original.infolist():
                            if item.filename == MANIFEST:
                                new_base.writestr(item, manifest)
                            else:
                                with original.open(item) as contents, new_base.open(item, "w") as dest:
                                    copyfileobj(contents, dest)
