"""Tests for the native Reseam patcher."""

# ruff: noqa: PT009

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import pytest
from environs import Env

from src.app import APP
from src.config import BuilderConfig
from src.exceptions import PatchesJsonLoadError, PatchingFailedError
from src.parser import Parser
from src.patchers import RESEAM_PROFILE, patcher_for, resolve_cli_profile
from src.patchers.java import JavaPatcher
from src.patchers.reseam import cli_asset_filter, list_patches
from src.patches import Patches
from src.utils import possible_archs

KEY = "a" * 64


def _listing(signer: str | None = KEY, *, problem: str | None = None) -> str:
    common = {
        "bundle": "demo",
        "hidden": False,
        "description": "",
        "enabled_by_default": True,
        "options": [],
    }
    return json.dumps(
        {
            "bundles": [{"name": "demo", "public_key": signer, "trusted": False, "problem": problem}],
            "patches": [
                common
                | {
                    "id": "app.demo.patch",
                    "name": "Demo patch",
                    "compatibility": {"kind": "packages", "packages": [{"package": "app.demo", "versions": ["1.2"]}]},
                    "options": [
                        {
                            "key": "active",
                            "title": "Active",
                            "description": "",
                            "option_type": "bool",
                            "required": False,
                        },
                        {"key": "items", "title": "Items", "description": "", "option_type": "list", "required": False},
                        {"key": "label", "title": "Label", "description": "", "option_type": "str", "required": False},
                    ],
                },
                common | {"id": "internal", "name": "Internal", "hidden": True, "compatibility": {"kind": "universal"}},
            ],
        },
    )


class ReseamTests(TestCase):
    """Exercise the native backend without changing the Java profiles."""

    def test_java_profiles_have_separate_backends(self) -> None:
        """Morphe and ReVanced share execution but have separate capabilities."""
        revanced = patcher_for("revanced-cli")
        morphe = patcher_for("morphe-cli")
        self.assertIsInstance(revanced, JavaPatcher)
        self.assertIsInstance(morphe, JavaPatcher)
        self.assertIsNot(type(revanced), type(morphe))
        self.assertFalse(revanced.split_inputs)
        self.assertEqual({".apkm"}, morphe.split_inputs)

    def test_cli_asset_matches_builder_platform(self) -> None:
        """An Android ABI does not determine the executable asset."""
        with (
            patch("src.patchers.reseam.platform.system", return_value="Linux"),
            patch("src.patchers.reseam.platform.machine", return_value="x86_64") as machine,
        ):
            self.assertRegex("reseam-linux-x64", cli_asset_filter())
            self.assertNotRegex("reseam-windows-x64.exe", cli_asset_filter())
            machine.return_value = "aarch64"
            with pytest.raises(PatchingFailedError, match="supports x64 Linux and Windows"):
                cli_asset_filter()

    def test_invalid_and_unsigned_bundles_are_rejected_before_patching(self) -> None:
        """A successful metadata command does not imply the bundle was valid and signed."""
        flags = resolve_cli_profile(RESEAM_PROFILE)["list_patches"]
        with (
            patch("src.patchers.reseam.executable", return_value="reseam"),
            patch("src.patchers.reseam.run_command_and_capture_output") as run,
        ):
            for listing, error in (
                (_listing(None), "no valid signer"),
                (_listing(problem="bad signature"), "bad signature"),
            ):
                run.return_value = listing
                with pytest.raises(PatchesJsonLoadError, match=error):
                    list_patches(Path("reseam"), Path("demo.reseam"), flags)
        run.assert_called_with(["reseam", "bundle", "list", "--json", "demo.reseam"])

    def test_selection_and_options_use_bundle_qualified_ids(self) -> None:
        """Selection uses display names but the CLI gets IDs, repeated list values and false booleans."""
        env = {
            "DEMO_CLI_ARGSF": RESEAM_PROFILE,
            "DEMO_KEYSTORE_FILE_NAME": "demo.p12",
            "DEMO_PATCH_SELECTION": "NONE,+demo-patch",
            "DEMO_OPTIONS_RAW": (
                'Demo patch: {active: false, items: [one, "$__DEMO_ITEM__", "$__DEMO_MISSING_ITEM__"], '
                'label: "$__DEMO_LABEL__"}'
            ),
            "DEMO_LABEL": "custom label",
            "DEMO_ITEM": "two words",
            "DEMO_ARCHS_TO_BUILD": "arm64-v8a,armeabi-v7a",
        }
        with TemporaryDirectory() as directory, patch.dict(os.environ, env):
            config = BuilderConfig(Env())
            config.temp_folder = Path(directory)
            (config.temp_folder / "demo.p12").touch()
            app = APP("demo", "app.demo", config)
            app.download_file_name = "demo.apkm"
            app.resource = {"cli": {"file_name": "reseam", "version": "1.4"}}
            app.patch_bundles = [{"file_name": "demo.reseam", "version": "1"}]
            app.build_hash = "synthetic"
            with (
                patch("src.patchers.reseam.executable", return_value="reseam"),
                patch("src.patchers.reseam.run_command_and_capture_output", return_value=_listing()),
            ):
                patcher = Patches(config, app)
                parser = Parser(patcher, config)
                parser.include_exclude_patch(app, patcher.get_app_configs(app), patcher.patches_dict)
                args = parser._build_base_args(app)  # noqa: SLF001
                parser._emit_patches(args, parser.get_all_patches())  # noqa: SLF001
                output = config.temp_folder / app.get_output_file_name()
                parser._add_output_and_keystore_args(args, app, output)  # noqa: SLF001
                parser._add_architecture_args(args, app)  # noqa: SLF001
                app.target_abis = list(reversed(possible_archs))
                full_arch_args: list[str] = []
                parser._add_architecture_args(full_arch_args, app)  # noqa: SLF001
                app.target_abis = None
                default_arch_args: list[str] = []
                parser._add_architecture_args(default_arch_args, app)  # noqa: SLF001
        self.assertEqual({"1.2"}, app.compatible_versions)
        self.assertEqual([], patcher.patches_dict["universal_patch"])
        self.assertEqual(["reseam", "patch", "--preset", "none"], args[:4])
        self.assertEqual("demo/app.demo.patch", args[args.index("--enable") + 1])
        self.assertIn("demo/app.demo.patch.active=false", args)
        self.assertIn("demo/app.demo.patch.items=two words", args)
        self.assertNotIn("demo/app.demo.patch.items=$__DEMO_MISSING_ITEM__", args)
        self.assertIn("demo/app.demo.patch.label=custom label", args)
        self.assertLess(args.index("demo/app.demo.patch.items=one"), args.index("demo/app.demo.patch.items=two words"))
        self.assertEqual(KEY, args[args.index("--trust") + 1])
        self.assertNotIn("--keystore", args)
        self.assertTrue(args[args.index("--output") + 1].endswith("-output.apk"))
        self.assertEqual(["--abi", "arm64-v8a", "--abi", "armeabi-v7a"], args[-4:])
        self.assertEqual(list(reversed(possible_archs)), full_arch_args[1::2])
        self.assertEqual([], default_arch_args)

    def test_split_output_is_merged_before_final_signing(self) -> None:
        """Keep the splits through patching and publish only the signed merged APK."""
        with TemporaryDirectory() as directory, patch.dict(os.environ, {"DEMO_CLI_ARGSF": RESEAM_PROFILE}):
            config = BuilderConfig(Env())
            config.temp_folder = Path(directory)
            app = APP("demo", "app.demo", config)
            app.download_file_name = "demo.apkm"
            parser = Parser(Patches(config, app), config)

            def patch_splits(_app: APP, target: Path) -> None:
                self.assertEqual(".apks", target.suffix)
                target.write_bytes(b"patched splits")

            def merge(editor: Path, source: Path, target: Path) -> None:
                self.assertEqual(config.temp_folder / config.apk_editor, editor)
                self.assertEqual(b"patched splits", source.read_bytes())
                target.write_bytes(b"merged APK")

            def sign(source: Path, output: Path, key: object) -> None:
                self.assertEqual(app.signing_key, key)
                self.assertEqual(b"merged APK", source.read_bytes())
                self.assertEqual(".apk", output.suffix)
                output.write_bytes(b"signed APK")

            with (
                patch.object(parser, "_patch_app", side_effect=patch_splits),
                patch("src.patchers.reseam.merge_split_apks", side_effect=merge),
                patch("src.parser.sign_apk", side_effect=sign),
            ):
                parser.patch_app(app)

            output = config.temp_folder / app.get_output_file_name()
            self.assertEqual(b"signed APK", output.read_bytes())
            self.assertEqual([output], list(config.temp_folder.iterdir()))
