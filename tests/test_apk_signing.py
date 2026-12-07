"""Tests for final APK signing."""

# ruff: noqa: PT009

from pathlib import Path
from subprocess import CalledProcessError
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import pytest

from src.apks.signing import SigningKey, sign_apk
from src.exceptions import PatchingFailedError


class SigningTests(TestCase):
    """A patcher's intermediate signature must not reach the final APK."""

    def test_publishes_the_signed_apk(self) -> None:
        """Only the final signed output is published."""
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source, output = root / "patched.apk", root / "output.apk"
            source.write_bytes(b"patched")

            def sign(args: list[str], **_kwargs: object) -> None:
                Path(args[-2]).write_bytes(b"signed:" + Path(args[-1]).read_bytes())

            with (
                patch("src.apks.signing._signer", return_value=(["sign"], {})),
                patch("src.apks.signing.subprocess.run", side_effect=sign) as run,
            ):
                sign_apk(source, output, SigningKey(root / "test.p12"))

            self.assertEqual(1, run.call_count)
            self.assertEqual(b"signed:patched", output.read_bytes())

    def test_failed_signing_does_not_publish_output(self) -> None:
        """An intermediate APK must not be published if final signing fails."""
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source, output = root / "patched.apk", root / "output.apk"
            source.touch()
            with (
                patch("src.apks.signing._signer", return_value=(["sign"], {})),
                patch("src.apks.signing.subprocess.run", side_effect=CalledProcessError(1, ["sign"])),
                pytest.raises(PatchingFailedError, match=r"Failed to sign output\.apk"),
            ):
                sign_apk(source, output, SigningKey(root / "test.p12"))
            self.assertFalse(output.exists())
