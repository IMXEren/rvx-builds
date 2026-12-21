"""Common subprocess helpers for patchers."""

import subprocess

from loguru import logger

from src.apks.signing import signing_subprocess_env


def run_command_and_capture_output(command: list[str]) -> str:
    """Run a metadata command and capture stdout separately from diagnostics."""
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            encoding="utf-8",
            check=True,
            env=signing_subprocess_env(),
        )
    except subprocess.CalledProcessError as exc:
        logger.error("{}", exc.stderr)
        raise
    return result.stdout
