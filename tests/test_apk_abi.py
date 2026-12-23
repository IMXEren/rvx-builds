"""Regression tests for Android's native library path rules."""

# ruff: noqa: PT009

from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Self
from unittest import TestCase
from zipfile import ZipFile

from src.apks.abi import read_apk_abis


class ApkAbiTests(TestCase):
    """Verify which APK entries count as native libraries."""

    def test_release_apk_counts_only_valid_native_library_paths(self: Self) -> None:
        """Exclude files Android skips when finding a release APK's supported ABIs."""
        with TemporaryDirectory() as directory:
            path = Path(directory) / "example.apk"
            with ZipFile(path, "w") as apk:
                apk.writestr("AndroidManifest.xml", b"")
                apk.writestr("lib/arm64-v8a/libexample_1.0.so", b"")
                apk.writestr("lib/x86/helper.so", b"")
                apk.writestr("lib/x86_64/libhas space.so", b"")
                apk.writestr("lib/armeabi-v7a/extra/libexample.so", b"")
                apk.writestr("assets/lib/riscv64/libexample.so", b"")

            self.assertEqual({"arm64-v8a"}, read_apk_abis(path))
