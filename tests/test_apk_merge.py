"""Tests for split APK merge compatibility."""

# ruff: noqa: PT009

from io import BytesIO
from pathlib import Path
from subprocess import CalledProcessError
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import call, patch
from zipfile import ZipFile

import pytest

from src.apks.merge import normalize_base_manifest
from src.exceptions import PatchingFailedError
from src.patchers.reseam import APKEDITOR_XML_LINK_ERROR, ReseamPatcher


class ApkMergeTests(TestCase):
    """Scope the normalization workaround to APKEditor's manifest error."""

    def test_normalizes_only_the_base_manifest(self) -> None:
        """Other entries reach APKEditor unchanged."""
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source, output = root / "patched.apks", root / "normalized.apks"
            base = BytesIO()
            with ZipFile(base, "w") as apk:
                apk.writestr("AndroidManifest.xml", b"sparse")
                apk.writestr("resources.arsc", b"resources")
                apk.writestr("classes.dex", b"dex")
            with ZipFile(source, "w") as splits:
                splits.writestr("split_config.en.apk", b"language")
                splits.writestr("base.apk", base.getvalue())
                splits.writestr("split_config.x86_64.apk", b"abi")

            with patch("src.apks.merge._normalize_manifest", return_value=b"normalized") as normalize:
                normalize_base_manifest(source, output)

            normalize.assert_called_once_with(b"sparse", root)
            with ZipFile(output) as splits, ZipFile(BytesIO(splits.read("base.apk"))) as apk:
                self.assertEqual(b"language", splits.read("split_config.en.apk"))
                self.assertEqual(b"abi", splits.read("split_config.x86_64.apk"))
                self.assertEqual(b"normalized", apk.read("AndroidManifest.xml"))
                self.assertEqual(b"resources", apk.read("resources.arsc"))
                self.assertEqual(b"dex", apk.read("classes.dex"))

    def test_retries_only_for_the_xml_linking_failure(self) -> None:
        """Unrelated APKEditor errors are not retried or hidden."""
        editor, source, output = Path("APKEditor.jar"), Path("patched.apks"), Path("patched.apk")
        normalized = Path("normalized.apks")
        with (
            patch("src.patchers.reseam.merge_split_apks") as merge,
            patch("src.patchers.reseam.normalize_base_manifest") as normalize,
        ):
            merge.side_effect = [CalledProcessError(1, [], stderr=APKEDITOR_XML_LINK_ERROR), None]
            ReseamPatcher.merge_output(editor, source, output)
            normalize.assert_called_once_with(source, normalized)
            self.assertEqual([call(editor, source, output), call(editor, normalized, output)], merge.call_args_list)

            merge.reset_mock(side_effect=True)
            normalize.reset_mock()
            merge.side_effect = CalledProcessError(1, [], stderr=b"no base APK found")
            with pytest.raises(PatchingFailedError, match="no base APK found"):
                ReseamPatcher.merge_output(editor, source, output)
            merge.assert_called_once()
            normalize.assert_not_called()
