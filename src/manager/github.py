"""Github Manager."""

import json
from pathlib import Path
from typing import Any, Self, cast

lazy from environs import Env

from src.manager.release_manager import ReleaseManager
from src.utils import app_dump_key, branch_name, fetch_updates, updates_file, updates_file_url
lazy from src.app import APP


class GitHubManager(ReleaseManager):
    """Release manager with GitHub."""

    def __init__(self: Self, env: Env) -> None:
        self.update_file_url = updates_file_url.format(
            github_repository=env.str("GITHUB_REPOSITORY"),
            branch_name=branch_name,
            updates_file=updates_file,
        )
        self.is_dry_run = env.bool("DRY_RUN", False)
        self._updates: dict[str, Any] | None = None

    def _load_updates(self: Self) -> dict[str, Any]:
        if self._updates is None:
            if self.is_dry_run:
                with Path(updates_file).open() as source:
                    self._updates = json.load(source)
            else:
                self._updates = fetch_updates(self.update_file_url)
        return cast("dict[str, Any]", self._updates)

    def get_last_version(self: Self, app: APP, resource_name: str) -> str | list[str]:
        """Get last patched version."""
        data = self._load_updates()
        if app.app_name in data and (resource := data[app.app_name].get(resource_name)):
            if isinstance(resource, list):
                return resource
            return str(resource)
        return "0"

    def get_last_version_source(self: Self, app: APP, resource_name: str) -> str | list[str]:
        """Get last patched version."""
        data = self._load_updates()
        if app.app_name in data and (resource := data[app.app_name][app_dump_key].get(resource_name)):
            if isinstance(resource, list):
                return resource
            return str(resource)
        return "0"
