"""Configuration values for selecting an app APK version."""

LATEST_APK_VERSION = "latest"


def normalize_apk_version(value: str | None) -> str | None:
    """Treat blank values as unset and normalize only the reserved latest selector."""
    if not value or not (version := value.strip()):
        return None
    return LATEST_APK_VERSION if version.casefold() == LATEST_APK_VERSION else version
