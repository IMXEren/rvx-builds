"""Release-check behavior when patch sources are unreachable."""

# ruff: noqa: PT009

import io
import os
from contextlib import redirect_stdout
from unittest import TestCase
from unittest.mock import MagicMock, patch

import pytest

import check_resource_updates
from src.exceptions import PatchingFailedError
from src.signals import OperationCancelledError


def _app(version: str, error: Exception | None = None) -> MagicMock:
    app = MagicMock(patches_dl_list=["bundle"])
    app.download_patch_resources.side_effect = error
    app.get_patch_bundles_versions.return_value = [version]
    app.compute_pb_norm_hashes.return_value = []
    app.for_dump.return_value = {}
    return app


class ReleaseCheckTests(TestCase):
    """One unreachable source must not hold back the other apps."""

    def _check(self, apps: dict[str, MagicMock]) -> tuple[bool, str]:
        manager = MagicMock()
        manager.get_last_version.return_value = ["v1"]
        manager.get_last_version_source.side_effect = lambda _, key: ["bundle"] if key == "patches_dl_list" else "0"
        output = io.StringIO()
        with (
            patch.dict(os.environ, {"PATCH_APPS": ",".join(apps)}),
            patch("check_resource_updates.BuilderConfig"),
            patch("check_resource_updates.GitHubManager", return_value=manager),
            patch("check_resource_updates.get_app", side_effect=lambda _, name: apps[name]),
            patch("check_resource_updates.write_patch_updates_changelog"),
            redirect_stdout(output),
        ):
            required = check_resource_updates.check_if_build_is_required()
        return required, output.getvalue()

    def test_unreachable_source_skips_only_its_app(self) -> None:
        """Apps after the failure are still checked, and the failed one is not built."""
        blocked = _app("v2", PatchingFailedError("Just a moment..."))
        result = self._check({"blocked": blocked, "updated": _app("v2"), "current": _app("v1")})
        self.assertEqual((True, "PATCH_APPS=updated\n"), result)

    def test_failure_without_updates_does_not_request_a_build(self) -> None:
        """A partial failure alone is not a reason to build."""
        result = self._check({"blocked": _app("v2", OSError("offline")), "current": _app("v1")})
        self.assertEqual((False, ""), result)

    def test_every_source_failing_fails_the_check(self) -> None:
        """A check that verified nothing must not look successful."""
        apps = {name: _app("v2", PatchingFailedError("offline")) for name in ("one", "two")}
        with pytest.raises(PatchingFailedError, match=r"Failed to check 2 app\(s\): one, two"):
            self._check(apps)

    def test_cancellation_is_not_a_source_failure(self) -> None:
        """Shutdown stops the check instead of moving on to the next app."""
        after = _app("v2")
        with pytest.raises(OperationCancelledError):
            self._check({"cancelled": _app("v2", OperationCancelledError()), "after": after})
        after.download_patch_resources.assert_not_called()
