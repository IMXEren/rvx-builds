"""Tests for bundle-aware patch selection and [selector:]patch_name matching.

Selectors support:
  - ``2:patch_name`` matches only bundle N (1-indexed)
  - ``1-3:patch_name`` matches bundles N through M
  - ``^1-3:patch_name`` matches bundles outside the selector
  - ``*:patch_name`` matches all bundles
  - ``patch_name`` (bare) matches all bundles

Core matching logic lives in :mod:`src._bundle_selector`.
"""

# ruff: noqa: SLF001, D102, S101

import os
from copy import deepcopy
from pathlib import Path
from typing import Self
from unittest import TestCase
from unittest.mock import MagicMock, patch

import pytest
from environs import Env

from src._bundle_selector import PatchBase, entry_matches, parse_patch_selection, selector_matches
from src.exceptions import PatchingFailedError
from src.parser import Parser
from src.patchers import patcher_for
from src.patches import Patches
from src.structs.patches import LoadedPatchOption, OptionInfo, PatchInfo

BUNDLE_2_IDX = 2


def _make_patch(name: str, bundle_file: str | None = None, *, enabled: bool = False) -> PatchInfo:
    return PatchInfo(
        name=name,
        description="test patch",
        app="com.test.app",
        version="1.0.0",
        options=[],
        bundle_file=bundle_file,
        enabled=enabled,
    )


def _option(key: str, *, name: str = "", kind: str = "int") -> OptionInfo:
    return OptionInfo(
        key=key,
        name=name or key,
        description="",
        required=False,
        default="",
        possible_values=[],
        type=kind,
    )


def _make_parser() -> Parser:
    parser = Parser(MagicMock(), MagicMock(ci_test=False))
    parser._enable_arg = ["-e"]
    parser._disable_arg = ["-d"]
    parser._options_arg = ["-O"]
    return parser


# ---------------------------------------------------------------------------
# selector_matches() without Parser
# ---------------------------------------------------------------------------


class SelectorMatchesTests(TestCase):
    """Tests for :func:`src._bundle_selector.selector_matches`."""

    def test_asterisk_matches_any(self: Self) -> None:
        assert selector_matches("*", 1)
        assert selector_matches("*", 5)

    def test_single_index(self: Self) -> None:
        assert selector_matches("2", 2)
        assert not selector_matches("2", 1)
        assert not selector_matches("2", 3)

    def test_range(self: Self) -> None:
        assert selector_matches("1-3", 1)
        assert selector_matches("1-3", 2)
        assert selector_matches("1-3", 3)
        assert not selector_matches("1-3", 4)
        assert not selector_matches("1-3", 0)

    def test_negate_single(self: Self) -> None:
        assert selector_matches("^2", 1)
        assert not selector_matches("^2", 2)
        assert selector_matches("^2", 3)

    def test_negate_range(self: Self) -> None:
        assert selector_matches("^1-3", 4)
        assert selector_matches("^1-3", 5)
        assert not selector_matches("^1-3", 1)
        assert not selector_matches("^1-3", 2)
        assert not selector_matches("^1-3", 3)

    def test_negate_asterisk(self: Self) -> None:
        assert not selector_matches("^*", 1)
        assert not selector_matches("^*", 99)

    def test_invalid_selector(self: Self) -> None:
        assert not selector_matches("abc", 1)
        assert not selector_matches("", 1)
        assert not selector_matches("^-", 1)


# ---------------------------------------------------------------------------
# entry_matches() without Parser
# ---------------------------------------------------------------------------


class EntryMatchesTests(TestCase):
    """Tests for :func:`src._bundle_selector.entry_matches`."""

    def test_legacy_bare_name(self: Self) -> None:
        assert entry_matches("disable-ads", "disable-ads", None)
        assert entry_matches("disable-ads", "disable-ads", 1)
        assert entry_matches("disable-ads", "disable-ads", 2)
        assert not entry_matches("disable-ads", "other-patch", 1)

    def test_single_bundle_exclude(self: Self) -> None:
        assert entry_matches("2:disable-ads", "disable-ads", 2)
        assert not entry_matches("2:disable-ads", "disable-ads", 1)
        assert not entry_matches("2:disable-ads", "disable-ads", 3)

    def test_range_bundle_exclude(self: Self) -> None:
        assert entry_matches("1-3:disable-ads", "disable-ads", 1)
        assert entry_matches("1-3:disable-ads", "disable-ads", 2)
        assert entry_matches("1-3:disable-ads", "disable-ads", 3)
        assert not entry_matches("1-3:disable-ads", "disable-ads", 4)

    def test_negate_bundle_exclude(self: Self) -> None:
        assert not entry_matches("^1-3:disable-ads", "disable-ads", 1)
        assert not entry_matches("^1-3:disable-ads", "disable-ads", 2)
        assert entry_matches("^1-3:disable-ads", "disable-ads", 4)
        assert entry_matches("^1-3:disable-ads", "disable-ads", 5)

    def test_all_bundles_exclude(self: Self) -> None:
        assert entry_matches("*:disable-ads", "disable-ads", 1)
        assert entry_matches("*:disable-ads", "disable-ads", 5)

    def test_patch_name_mismatch(self: Self) -> None:
        assert not entry_matches("2:disable-ads", "other-patch", 2)

    def test_unknown_bundle_index_fallback(self: Self) -> None:
        assert not entry_matches("2:disable-ads", "disable-ads", None)
        assert not entry_matches("1-3:disable-ads", "disable-ads", None)
        assert entry_matches("*:disable-ads", "disable-ads", None)

    def test_malformed_entry(self: Self) -> None:
        assert not entry_matches("::nope", "nope", 1)
        assert not entry_matches("::::", "", 1)


# ---------------------------------------------------------------------------
# Parser integration: selection base, overrides, and bundle scope


class PatchSelectionTests(TestCase):
    """Evaluate patch selection against individual bundle entries."""

    def setUp(self: Self) -> None:
        self.parser = _make_parser()
        self.parser._bundle_index_map = {"bundle1.rvp": 1, "bundle2.rvp": 2}

    def _app(self: Self, selection: str = "DEFAULT", *, normalize: bool = True) -> MagicMock:
        app = MagicMock()
        app.normalize_patch_names = normalize
        app.selection_base, app.selection_overrides = parse_patch_selection(selection)
        return app

    def _selected(self, patch: PatchInfo, app: MagicMock) -> bool:
        return self.parser._selection([patch], app)[0]

    def test_default_uses_maintainer_enabled_state(self: Self) -> None:
        app = self._app()
        assert self._selected(_make_patch("Enabled", "bundle1.rvp", enabled=True), app)
        assert not self._selected(_make_patch("Disabled", "bundle2.rvp"), app)

    def test_all_and_none_override_metadata(self: Self) -> None:
        patch = _make_patch("My Patch", "bundle1.rvp")
        assert self._selected(patch, self._app("ALL"))
        enabled = _make_patch("My Patch", "bundle1.rvp", enabled=True)
        assert not self._selected(enabled, self._app("NONE"))

    def test_scoped_operations_and_last_wins(self: Self) -> None:
        app = self._app("NONE,+my-patch,-2:my-patch,+2:my-patch,-1:my-patch")
        assert not self._selected(_make_patch("My Patch", "bundle1.rvp"), app)
        assert self._selected(_make_patch("My Patch", "bundle2.rvp"), app)

    def test_scope_ranges_and_negation(self: Self) -> None:
        app = self._app("ALL,-^1:my-patch")
        assert self._selected(_make_patch("My Patch", "bundle1.rvp"), app)
        assert not self._selected(_make_patch("My Patch", "bundle2.rvp"), app)

    def test_exact_names_when_normalization_disabled(self: Self) -> None:
        app = self._app("NONE,+My Patch", normalize=False)
        assert self._selected(_make_patch("My Patch"), app)

    def test_default_base_can_be_implicit(self: Self) -> None:
        app = self._app("+my-patch")
        assert self._selected(_make_patch("My Patch"), app)
        assert not self._selected(_make_patch("Other"), app)

    def test_all_base_clauses_parse_as_enum(self: Self) -> None:
        for base in PatchBase:
            with self.subTest(base=base):
                assert parse_patch_selection(base.value)[0] is base

    def test_reject_scoped_base_and_malformed_override(self: Self) -> None:
        for value in ("LEGACY", "ALL,2:DEFAULT", "DEFAULT,", "DEFAULT,+", "DEFAULT,-bad:patch"):
            with self.subTest(value=value), pytest.raises(ValueError, match="Invalid patch selection clause"):
                parse_patch_selection(value)

    def test_app_base_selects_app_patches_only(self: Self) -> None:
        app = self._app("APP,+universal-patch,-2:regular-patch")
        regular = _make_patch("Regular Patch", "bundle1.rvp")
        scoped = _make_patch("Regular Patch", "bundle2.rvp")
        universal = _make_patch("Universal Patch", "bundle1.rvp", enabled=True)
        universal["app"] = "universal"
        other = _make_patch("Other Universal", "bundle1.rvp", enabled=True)
        other["app"] = "universal"

        assert self._selected(regular, app)
        assert not self._selected(scoped, app)
        assert self._selected(universal, app)
        assert not self._selected(other, app)

    def test_universal_patch_uses_same_selection(self: Self) -> None:
        patch = _make_patch("Universal Patch", "bundle1.rvp")
        assert not self._selected(patch, self._app())
        assert self._selected(patch, self._app("ALL"))
        assert self._selected(patch, self._app("NONE,+universal-patch"))

    def test_bare_overrides_prefer_app_and_fall_back_inside_bundle_scope(self) -> None:
        specific = _make_patch("Same Name", "bundle1.rvp")
        universal = _make_patch("Same Name", "bundle2.rvp")
        universal["app"] = "universal"
        for selection, expected in (
            ("NONE,+same-name", [True, False]),
            ("ALL,-same-name", [False, True]),
            ("NONE,+universal:same-name", [False, True]),
            ("NONE,+app:same-name", [True, False]),
            ("NONE,+2:same-name", [False, True]),
            ("NONE,+2:app:same-name", [False, False]),
            ("NONE,+2:universal:same-name,+same-name,-app:same-name", [False, True]),
        ):
            with self.subTest(selection=selection):
                assert self.parser._selection([specific, universal], self._app(selection)) == expected

    def test_java_collisions_use_indices_in_the_same_bundle(self) -> None:
        specific = _make_patch("Same Name", "bundle1.rvp")
        universal = _make_patch("Same Name", "bundle1.rvp")
        universal["app"] = "universal"
        specific["cli_index"] = 0
        universal["cli_index"] = 2
        for profile in ("revanced-cli", "morphe-cli"):
            with self.subTest(profile=profile):
                self.parser._backend = patcher_for(profile)
                self.parser._PATCHES.clear()
                self.parser._process_patches([specific, universal], self._app("APP"), [])
                assert self.parser.get_all_patches() == [["--ei"], "0", ["--di"], "2"]

    def test_revanced_cross_bundle_indices_use_combined_order(self) -> None:
        self.parser.config.temp_folder = Path("apks")
        app = self._app("NONE,+same-name")
        app.patch_bundles = [{"file_name": name} for name in ("bundle1.rvp", "bundle2.rvp")]
        app.resource = {"cli": {"file_name": "cli.jar"}}
        specific = _make_patch("Same Name", "bundle1.rvp")
        universal = _make_patch("Same Name", "bundle2.rvp")
        universal["app"] = "universal"
        specific["cli_index"] = universal["cli_index"] = 0
        versions = ["2.0", "1.0"]
        first = {
            "name": "Same Name",
            "description": "app",
            "cli_index": 0,
            "compatiblePackages": [{"name": specific["app"], "versions": versions}],
            "options": [],
        }
        second = {"name": "Same Name", "description": "universal", "cli_index": 0}
        combined = [deepcopy(first), {**second, "cli_index": 1}]
        selected = Patches.__new__(Patches)._create_patch_dict(first, specific["app"], versions)
        assert selected["version"] == "2.0"
        assert versions == ["2.0", "1.0"]
        self.parser.patcher.listed_bundles = {"bundle1.rvp": [first], "bundle2.rvp": [second]}
        with patch(
            "src.patchers.revanced.convert_command_output_to_json",
            return_value=combined,
        ):
            self.parser._process_patches([specific, universal], app, [])
        assert self.parser.get_all_patches() == [["--ei"], "0", ["--di"], "1"]
        with (
            patch("src.patchers.revanced.convert_command_output_to_json", return_value=[first]),
            pytest.raises(PatchingFailedError, match="combined patch indices"),
        ):
            self.parser._process_patches([specific, universal], app, [])

    def test_revanced_filtered_listing_uses_full_bundle_sizes(self) -> None:
        self.parser.config.temp_folder = Path("apks")
        app = self._app("NONE,+same-name")
        app.patch_bundles = [{"file_name": name} for name in ("app.rvp", "universal.rvp")]
        app.resource = {"cli": {"file_name": "cli.jar"}}
        app.cli_lp_args = {"FILTER_PACKAGE_NAME": ["--filter-package-name=com.example"]}
        full_flags: dict[str, list[str]] = {"FILTER_PACKAGE_NAME": []}
        specific = _make_patch("Same Name", "app.rvp")
        universal = _make_patch("Same Name", "universal.rvp")
        universal["app"] = "universal"
        specific["cli_index"] = universal["cli_index"] = 0
        first = {"name": "Same Name", "description": "app", "cli_index": 0}
        skipped = {"name": "Unrelated", "cli_index": 1}
        second = {"name": "Same Name", "description": "universal", "cli_index": 0}
        self.parser.patcher.listed_bundles = {"app.rvp": [first, skipped], "universal.rvp": [second]}
        combined = [first, skipped, {**second, "cli_index": 2}]
        with patch("src.patchers.revanced.convert_command_output_to_json", return_value=combined) as list_patches:
            self.parser._process_patches([specific, universal], app, [])
        assert self.parser.get_all_patches() == [["--ei"], "0", ["--di"], "2"]
        list_patches.assert_called_once_with(
            str(Path("apks/cli.jar")),
            [str(Path("apks/app.rvp")), str(Path("apks/universal.rvp"))],
            full_flags,
        )
        assert app.cli_lp_args["FILTER_PACKAGE_NAME"]

    def test_java_duplicate_names_receive_the_complete_option_map(self) -> None:
        specific = _make_patch("Same Name", "demo.rvp")
        universal = _make_patch("Same Name", "demo.rvp")
        universal["app"] = "universal"
        specific["options"] = [_option("appValue")]
        universal["options"] = [_option("universalValue")]
        for profile in ("revanced-cli", "morphe-cli"):
            with self.subTest(profile=profile):
                self.parser._backend = patcher_for(profile)
                self.parser._PATCHES.clear()
                self.parser._process_patches(
                    [specific, universal],
                    self._app("ALL"),
                    [
                        {
                            "patchName": "Same Name",
                            "options": [
                                {"key": "appValue", "value": 10},
                                {"key": "universalValue", "value": 20},
                            ],
                        },
                    ],
                )
                selection = [["-e"], "Same Name", ["-O"], "appValue=10", ["-O"], "universalValue=20"]
                assert self.parser.get_all_patches() == selection * 2

    def test_java_duplicate_option_keys_reject_conflicting_values(self) -> None:
        specific = _make_patch("Same Name", "demo.rvp")
        universal = _make_patch("Same Name", "demo.rvp")
        universal["app"] = "universal"
        specific["options"] = [_option("value", name="App value")]
        universal["options"] = [_option("value", name="Universal value")]
        with pytest.raises(PatchingFailedError, match="Conflicting values for option 'value' on patch 'Same Name'"):
            self.parser._process_patches(
                [specific, universal],
                self._app("ALL"),
                [
                    {
                        "patchName": "Same Name",
                        "options": [
                            {"key": "App value", "value": 10},
                            {"key": "Universal value", "value": 20},
                        ],
                    },
                ],
            )

    def test_morphe_case_collisions_use_indexed_options_in_each_bundle(self) -> None:
        first = _make_patch("Same Name", "bundle1.mpp")
        second = _make_patch("Same name", "bundle1.mpp")
        other = _make_patch("Same Name", "bundle2.mpp")
        first["cli_index"] = other["cli_index"] = 0
        second["cli_index"] = 1
        for item in (first, second, other):
            item["options"] = [_option("value")]
        self.parser._backend = patcher_for("morphe-cli")
        self.parser.patcher.listed_bundles = {
            "bundle1.mpp": [dict(first), dict(second)],
            "bundle2.mpp": [dict(other)],
        }
        self.parser._process_patches(
            [first, second, other],
            self._app("ALL"),
            [
                {"patchName": "Same Name", "options": [{"key": "value", "value": 10}]},
                {"patchName": "Same name", "options": [{"key": "value", "value": 20}]},
            ],
        )
        assert self.parser._BUNDLE_PATCHES["bundle1.mpp"] == [
            ["--ei"],
            "1",
            ["-O"],
            "value=20",
            ["--ei"],
            "0",
            ["-O"],
            "value=10",
        ]
        assert self.parser._BUNDLE_PATCHES["bundle2.mpp"] == [["-e"], "Same Name", ["-O"], "value=10"]

    def test_morphe_options_consider_names_excluded_from_app_selection(self) -> None:
        app = self._app("APP")
        selected = _make_patch("Same name", "demo.mpp")
        selected["cli_index"] = 1
        selected["options"] = [_option("value")]
        args: list[LoadedPatchOption] = [{"patchName": "Same name", "options": [{"key": "value", "value": 20}]}]
        self.parser._backend = patcher_for("morphe-cli")
        self.parser.patcher.listed_bundles = {"demo.mpp": [{"name": "Same Name", "cli_index": 0}, dict(selected)]}
        self.parser._process_patches([selected], app, args)
        assert self.parser.get_all_patches() == [["--ei"], "1", ["-O"], "value=20"]

    def test_ci_smoke_selection_keeps_index_and_options(self) -> None:
        self.parser.config.ci_test = True
        app = self._app("APP")
        earlier = _make_patch("Earlier", "bundle1.rvp")
        specific = _make_patch("Same Name", "bundle2.rvp")
        specific["cli_index"] = 0
        universal = _make_patch("Same Name", "bundle2.rvp")
        universal["app"] = "universal"
        universal["cli_index"] = 1
        specific["options"] = [
            {
                "key": "test",
                "name": "Test",
                "description": "",
                "required": False,
                "default": "",
                "possible_values": [],
                "type": "string",
            },
        ]
        for profile in ("revanced-cli", "morphe-cli"):
            with self.subTest(profile=profile):
                self.parser._backend = patcher_for(profile)
                self.parser._BUNDLE_PATCHES.clear()
                self.parser._PATCHES.clear()
                self.parser._process_patches(
                    [earlier, specific, universal],
                    app,
                    [{"patchName": "Same Name", "options": [{"key": "test", "value": "value"}]}],
                )
                assert self.parser._BUNDLE_PATCHES["bundle1.rvp"] == [["-d"], "Earlier"]
                expected = [["--ei"], "0", ["-O"], 'test="value"', ["--di"], "1"]
                assert self.parser._BUNDLE_PATCHES["bundle2.rvp"] == expected

    def test_emits_bundle_specific_flags(self: Self) -> None:
        self.parser._backend = patcher_for("morphe-cli")
        app = self._app("DEFAULT,-2:my-patch")
        first = _make_patch("My Patch", "bundle1.rvp", enabled=True)
        second = _make_patch("My Patch", "bundle2.rvp", enabled=True)
        self.parser._process_patches([first, second], app, [])
        assert self.parser._BUNDLE_PATCHES["bundle1.rvp"] == [["-e"], "My Patch"]
        assert self.parser._BUNDLE_PATCHES["bundle2.rvp"] == [["-d"], "My Patch"]


class OptionFormatTests(TestCase):
    """Option syntax comes from the backend, not the patch reference."""

    def test_java_format_for_a_patch_with_a_cli_reference(self: Self) -> None:
        parser = _make_parser()
        parser.config.env = Env()
        item = _make_patch("Demo")
        item["cli_ref"] = "bundle/demo"
        item["options"] = [
            {
                "name": "Items",
                "key": "items",
                "description": "",
                "required": False,
                "default": "",
                "possible_values": [],
                "type": "list",
            },
        ]
        with patch.dict(os.environ, {"DEMO_OPTION": "42"}):
            options = parser._option_arguments(
                [item],
                [{"patchName": "Demo", "options": [{"key": "Items", "value": ["literal", "$__DEMO_OPTION__", False]}]}],
            )
            parser.include(item, options)
        assert parser.get_all_patches() == [["-e"], "bundle/demo", ["-O"], 'items="["literal",42,false]"']


class GetBundleIndexTests(TestCase):
    """Tests for Parser._get_bundle_index()."""

    def setUp(self: Self) -> None:
        self.parser = _make_parser()
        self.parser._bundle_index_map = {"bundle1.rvp": 1, "bundle2.rvp": 2}

    def test_known_bundle(self: Self) -> None:
        assert self.parser._get_bundle_index(_make_patch("p", "bundle2.rvp")) == BUNDLE_2_IDX

    def test_unknown_bundle(self: Self) -> None:
        assert self.parser._get_bundle_index(_make_patch("p", "unknown.rvp")) is None

    def test_no_bundle_file(self: Self) -> None:
        assert self.parser._get_bundle_index(_make_patch("p")) is None
