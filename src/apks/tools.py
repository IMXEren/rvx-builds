"""Locate Android SDK build tools for local builds."""

import os
from pathlib import Path


def find_sdk_tool(relative_path: str) -> Path | None:
    """Resolve a tool from the newest installed SDK build-tools version."""
    sdk = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
    if not sdk:
        return None
    build_tools = Path(sdk) / "build-tools"
    return max(
        build_tools.glob(f"*/{relative_path}"),
        key=lambda tool: tuple(int(n) for n in tool.relative_to(build_tools).parts[0].split(".") if n.isdecimal()),
        default=None,
    )
