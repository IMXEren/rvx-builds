"""Regression tests for CLI argument profile behavior."""

# CLI profile flags are release-sensitive, so tests pin the intended defaults for each known family.
# ruff: noqa: PT009

from pathlib import Path
from typing import TYPE_CHECKING, Self
from unittest import TestCase
from unittest.mock import patch

from src.cli_args import append_cli_argument
from src.patchers import merge_cli_arg_maps, patcher_for
from src.patchers.java import JavaPatcher

if TYPE_CHECKING:
    from src.structs.patches import LoadedOptionValue


class CliArgProfileTests(TestCase):
    """Verify profile defaults that affect patch command safety."""

    def test_morphe_profile_enables_continue_on_error(self: Self) -> None:
        """Morphe supports continuing after one patch fails while temp isolation remains patch-only."""
        list_patch_args, patch_args = merge_cli_arg_maps("morphe-cli", ("", ""))

        self.assertEqual(["--continue-on-error"], patch_args["CONTINUE_ON_ERROR"])
        self.assertNotIn("TEMPORARY_FILES_PATH", list_patch_args)
        self.assertEqual(["-t"], patch_args["TEMPORARY_FILES_PATH"])

    def test_revanced_cli_profile_does_not_emit_morphe_only_flag(self: Self) -> None:
        """The ReVanced profile should avoid Morphe-only flags while keeping ReVanced-supported temp isolation."""
        _, patch_args = merge_cli_arg_maps("revanced-cli", ("", ""))

        self.assertEqual([], patch_args["CONTINUE_ON_ERROR"])
        self.assertEqual(["-t"], patch_args["TEMPORARY_FILES_PATH"])

    def test_continue_on_error_can_be_overridden_for_custom_profiles(self: Self) -> None:
        """Operators can opt other CLI builds into the flag without changing built-in profile defaults.

        This test verifies that override injection continues to function properly on the updated
        standard 'revanced-cli' profile.
        """
        _, patch_args = merge_cli_arg_maps(
            "revanced-cli",
            ("", "CONTINUE_ON_ERROR=--continue-on-error"),
        )

        self.assertEqual(["--continue-on-error"], patch_args["CONTINUE_ON_ERROR"])

    def test_java_listing_boolean_defaults_and_overrides(self: Self) -> None:
        """Omit default-on toggles and explicitly enable the extra metadata we need."""
        for profile, prefix in (("revanced-cli", "--"), ("morphe-cli", "--with-")):
            with self.subTest(profile=profile):
                defaults, _ = merge_cli_arg_maps(profile, ("", ""))
                for key in ("DESCRIPTIONS", "INDEX", "UNIVERSAL"):
                    self.assertEqual([], defaults[key])
                for key in ("OPTIONS", "PACKAGES", "VERSIONS"):
                    self.assertEqual([f"{prefix}{key.lower()}=true"], defaults[key])
                overrides, _ = merge_cli_arg_maps(profile, ("INDEX=--index=false", ""))
                self.assertEqual(["--index=false"], overrides["INDEX"])

    def test_java_builder_listings_ignore_package_filters(self: Self) -> None:
        """A filter must not hide candidates that can still run during patching."""
        for profile, universal in (("revanced-cli", "--universal-patches"), ("morphe-cli", "-u")):
            with self.subTest(profile=profile):
                backend = patcher_for(profile)
                flags = backend.list_args | {
                    "FILTER_PACKAGE_NAME": ["--filter-package-name=app.demo"],
                    "UNIVERSAL": [universal],
                }
                with patch("src.patchers.java_listing.run_command_and_capture_output", return_value="") as run:
                    backend.list_patches(Path("cli.jar"), Path("patches"), flags)
                self.assertNotIn(flags["FILTER_PACKAGE_NAME"][0], run.call_args.args[0])
                self.assertIn(universal, run.call_args.args[0])

    def test_java_option_values_keep_zero_and_false_without_changing_empty_values(self: Self) -> None:
        """A bare key means null to the CLI, not zero or false."""
        cases: list[tuple[LoadedOptionValue, str]] = [
            (False, "value=false"),
            (0, "value=0"),
            (0.0, "value=0.0"),
            (None, "value"),
            ("", "value"),
            ([], "value"),
            (True, "value=true"),
            (7, "value=7"),
            ("text", 'value="text"'),
        ]
        for value, expected in cases:
            with self.subTest(value=value):
                self.assertEqual([expected], JavaPatcher.option_values("Demo", "value", value, lambda _: (False, None)))

    def test_empty_template_disables_dynamic_values(self: Self) -> None:
        """Disabled profile keys must not leak dynamic values into commands as positional arguments."""
        args: list[str] = []

        append_cli_argument(args, [], ["apks/patch-source-temporary-files/example"])

        self.assertEqual([], args)
