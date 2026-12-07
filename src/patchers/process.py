"""Common subprocess helpers for patchers."""

import subprocess

from loguru import logger


def run_command_and_capture_output(command: list[str]) -> str:
    """Run a metadata command and capture stdout separately from diagnostics."""
    try:
        result = subprocess.run(command, capture_output=True, encoding="utf-8", check=True)
    except subprocess.CalledProcessError as exc:
        logger.error("{}", exc.stderr)
        raise
    return result.stdout
