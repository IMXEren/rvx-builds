"""Tests for final APK signing."""

# ruff: noqa: PT009

import os
from base64 import b64encode
from pathlib import Path
from subprocess import CalledProcessError
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import pytest
from environs import Env

from src.apks.signing import InlineKeystore, SigningKey, sign_apk, signing_key_from_env
from src.exceptions import PatchingFailedError
from src.patchers import patcher_for
from src.structs.secret import SecretStr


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

    def test_app_source_overrides_global_source_regardless_of_type(self) -> None:
        """An explicit app file overrides an inline global key, and vice versa."""
        root = Path("apks")
        with patch.dict(
            os.environ,
            {"GLOBAL_KEYSTORE_BASE64": "ZGF0YQ==", "DEMO_KEYSTORE_FILE_NAME": "demo.p12"},
            clear=True,
        ):
            self.assertEqual(root / "demo.p12", signing_key_from_env(Env(), "demo", root).source)
            self.assertTrue(signing_key_from_env(Env(), "other", root).inline)
        with patch.dict(
            os.environ,
            {"GLOBAL_KEYSTORE_FILE_NAME": "global.p12", "DEMO_KEYSTORE_BASE64": "ZGF0YQ=="},
            clear=True,
        ):
            self.assertTrue(signing_key_from_env(Env(), "demo", root).inline)
            self.assertEqual(root / "global.p12", signing_key_from_env(Env(), "other", root).source)

    def test_conflicting_sources_fail_without_printing_values(self) -> None:
        """Require a single source per scope."""
        env = {"GLOBAL_KEYSTORE_BASE64": "ZGF0YQ==", "GLOBAL_KEYSTORE_FILE_NAME": "private.p12"}
        with (
            patch.dict(os.environ, env, clear=True),
            pytest.raises(PatchingFailedError, match="Set only one") as error,
        ):
            signing_key_from_env(Env(), "demo", Path("apks"))
        self.assertNotIn("ZGF0YQ==", str(error.value))
        self.assertNotIn("private.p12", str(error.value))

    def test_inline_key_is_materialized_only_during_signing(self) -> None:
        """Keep bytes and passwords off the command line and clean up the key on failure."""
        material = b"synthetic_keystore"
        encoded = b64encode(material).decode()
        variables = {"GLOBAL_KEYSTORE_BASE64": encoded, "GLOBAL_KEYSTORE_PASSWORD": "test password"}
        with TemporaryDirectory() as directory, patch.dict(os.environ, variables):
            root = Path(directory)
            source, output = root / "input.apk", root / "output.apk"
            key = signing_key_from_env(Env(), "demo", root)
            stored: list[Path] = []

            def fail(args: list[str], *, env: dict[str, str], **_kwargs: object) -> None:
                path = Path(args[args.index("--ks") + 1])
                stored.append(path)
                self.assertEqual(material, path.read_bytes())
                self.assertNotIn(encoded, repr(key))
                self.assertNotIn("test password", repr(args))
                self.assertNotIn("GLOBAL_KEYSTORE_BASE64", env)
                self.assertNotIn("GLOBAL_KEYSTORE_PASSWORD", env)
                self.assertEqual("test password", env["RVX_SIGN_STORE_PASSWORD"])
                self.assertEqual("test password", env["RVX_SIGN_KEY_PASSWORD"])
                raise CalledProcessError(1, args)

            with (
                patch("src.apks.signing._apksigner_jar", return_value=root / "apksigner.jar"),
                patch("src.apks.signing.subprocess.run", side_effect=fail),
                pytest.raises(PatchingFailedError, match="Failed to sign"),
            ):
                sign_apk(source, output, key)
            self.assertFalse(stored[0].exists())
            self.assertFalse(output.exists())

    def test_invalid_base64_reports_only_setting_name(self) -> None:
        """A malformed secret never reaches the signer or the error message."""
        source = InlineKeystore(SecretStr("!test-private!"), "DEMO_KEYSTORE_BASE64")
        with (
            patch("src.apks.signing.subprocess.run") as run,
            pytest.raises(PatchingFailedError, match="DEMO_KEYSTORE_BASE64") as error,
        ):
            sign_apk(Path("input.apk"), Path("output.apk"), SigningKey(source))
        self.assertNotIn("!test-private!", str(error.value))
        run.assert_not_called()

    def test_java_backends_stage_output_for_inline_signing(self) -> None:
        """Morphe stages unsigned output while ReVanced uses a disposable signing key."""
        for profile, flag in (("morphe-cli", "--unsigned"), ("revanced-cli", "--keystore")):
            with self.subTest(profile=profile), TemporaryDirectory() as directory:
                root = Path(directory)
                source, output = root / "input.apk", root / "output.apk"
                backend = patcher_for(profile)

                def sign(intermediate: Path, target: Path) -> None:
                    target.write_bytes(b"final:" + intermediate.read_bytes())

                with backend.patch_output(source, output, root / "editor.jar", sign, builder_signing=True) as target:
                    self.assertNotEqual(output, target)
                    args = backend.intermediate_signing_args(target)
                    self.assertEqual(flag, args[0])
                    if profile == "revanced-cli":
                        self.assertEqual(target.parent, Path(args[1]).parent)
                    target.write_bytes(b"patched")
                self.assertEqual(b"final:patched", output.read_bytes())
                self.assertFalse(target.exists())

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
