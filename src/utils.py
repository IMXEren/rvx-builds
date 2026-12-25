"""Utilities."""

import html
import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from http import HTTPStatus
from pathlib import Path
from typing import TYPE_CHECKING, Any, TypeGuard
from urllib.parse import quote
from zoneinfo import ZoneInfo

import curl_cffi
from browserforge.headers import Browser, HeaderGenerator
from curl_cffi import Response as CurlResponse
from curl_cffi import Session
from curl_cffi.requests.exceptions import RequestException as CurlRequestException
from loguru import logger
from requests import Response
from tenacity import Retrying, retry_if_result, stop_after_attempt, wait_exponential
lazy from environs import Env

from src.prowl.client import ProwlResponse, fetch_via_prowl, to_cookie_jar
from src.signals import get_process_cancel_token

if TYPE_CHECKING:
    from src.app import APP
    from src.config import BuilderConfig
    from src.githosts import Release


from src.downloader.sources import APK_MIRROR_APK_CHECK
from src.exceptions import ScrapingError
from src.metadata import SourceMetadata

type ResponseType = Response | CurlResponse | ProwlResponse
default_build = [
    "youtube",
    "youtube_music",
]
possible_archs = ["arm64-v8a", "armeabi-v7a", "x86_64", "x86"]
minimum_java_major_version = 21
# Use a syntactically valid desktop Chrome identity because APKMirror and artifact hosts may reject impossible browsers.
request_header = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko)"
    " Chrome/96.0.4664.93 Safari/537.36",
    "Authorization": "Basic YXBpLWFwa3VwZGF0ZXI6cm01cmNmcnVVakt5MDRzTXB5TVBKWFc4",
    "Content-Type": "application/json",
}
# Prefer ReVanced's API-hosted patch bundle because it exposes the `.rvp` file directly without relying on
# release pages whose asset metadata may be unavailable or may only contain source archives.
default_patches = "https://api.revanced.app/v5/patches.rvp"
changelog_file = "changelog.md"
changelog_json_file = "changelog.json"
request_timeout = 60
request_attempts = 3
browser_attempts = 2

session = Session(impersonate="chrome146")
_browsers = [Browser("chrome", min_version=142, max_version=147)]
_headers = HeaderGenerator(browser=_browsers, os="linux", device="desktop").generate()
_headers.pop("Accept-Encoding", None)
request_header.update(_headers)
session.headers.update(_headers)

updates_file = "updates.json"
update_fetch_attempts = 3
updates_file_url = "https://raw.githubusercontent.com/{github_repository}/{branch_name}/{updates_file}"
changelogs: dict[tuple[str, str], SourceMetadata] = {}
time_zone = "Asia/Kolkata"
app_version_key = "app_version"
patches_versions_key = "patches_versions"
cli_version_key = "cli_version"
implement_method = "Please implement the method"
status_code_200 = 200
resource_folder = "apks"
branch_name = "changelogs"
app_dump_key = "app_dump"
patches_dl_list_key = "patches_dl_list"
pbundles_norm_hashes_key = "pbundles_norm_hashes"
# bundle file name -> hash
pbundles_norm_hashes: dict[str, str] = {}


def update_session_data(user_agent: str | None = None, cookies: list[dict[str, Any]] | None = None) -> None:
    """Apply browser identity and cookies to the direct request session."""
    if user_agent:
        _headers.update({"User-Agent": user_agent})
    _headers.pop("Accept-Encoding", None)
    request_header.update(_headers)
    session.headers.update(_headers)
    if cookies:
        session.cookies.update(to_cookie_jar(cookies))


def update_changelog(source: str, release: Release) -> None:
    """Record the release actually resolved for the configured source."""
    changelogs[source.strip(), release.tag] = SourceMetadata.from_release(release)


def patch_changelog_entries(app_dump: dict[str, Any]) -> set[SourceMetadata]:
    """Find the notes for each downloaded patch bundle, including cached ones."""
    sources: list[str] = app_dump.get("patches_dl_list", [])
    versions = {bundle["name"]: bundle["version"] for bundle in app_dump.get("patch_bundles", [])}
    entries: set[SourceMetadata] = set()
    for index, source in enumerate(sources, start=1):
        name = "patches" if len(sources) == 1 else f"patches_{index}"
        if entry := changelogs.get((source.strip(), versions.get(name, ""))):
            entries.add(entry)
    return entries


def format_changelog(metadata: SourceMetadata, heading_level: str = "#") -> str:
    """The `format_changelog` returns formatted changelog string.

    Parameters
    ----------
    metadata : SourceMetadata
        Represents the release metadata with sufficient info.
    heading_level : str
        The Markdown heading level (default ``"#"``). Use ``"##"`` for
        sub-sections in per-app changelogs.

    Returns
    -------
        a formatted changelog as str
    """
    content = (
        f"{heading_level} {metadata.name}\n\n"
        f"***Release Version: [{metadata.tag}]({metadata.html_url})***  \n"
        f"***Release Date: {metadata.get_release_date()}***  \n"
        f"<details>\n<summary><b><i>Changelog:</i></b></summary>\n\n{metadata.body}</details>\n\n"
    )
    return f"{content}"


def write_changelog_to_file(updates_info: dict[str, Any]) -> None:
    """The function `write_changelog_to_file` writes a given changelog json to a file."""
    changelog_doc = ""
    records = {entry.html_url: entry for entry in changelogs.values()}
    metadata_list = SourceMetadata.sort_by_latest_release(records.values())
    for data in metadata_list:
        changelog_doc += format_changelog(data)
    with Path(changelog_file).open("w", encoding="utf_8") as file1:
        file1.write(changelog_doc)

    def encoder_default(obj: Any) -> Any:
        if isinstance(obj, datetime):
            return obj.isoformat()
        if isinstance(obj, SourceMetadata):
            return obj.to_dict()
        if hasattr(obj, "__dict__"):
            return obj.__dict__
        msg = f"Object of type {type(obj).__name__} is not JSON serializable"
        raise TypeError(msg)

    Path(changelog_json_file).write_text(json.dumps(records, default=encoder_default, indent=4) + "\n")
    Path(updates_file).write_text(json.dumps(updates_info, indent=4, default=str) + "\n")


def get_parent_repo() -> str:
    """The `get_parent_repo()` function returns the URL of the parent repository.

    Returns
    -------
        the URL of the parent repository, which is "https://github.com/nikhilbadyal/docker-py-revanced".
    """
    project_url = "https://github.com/nikhilbadyal/docker-py-revanced"
    return f"[Docker-py-revanced]({project_url})"


def _browser_retry(url: str) -> ProwlResponse | None:
    response = fetch_via_prowl(url, timeout=request_timeout)
    if response:
        update_session_data(response.user_agent, response.cookies)
    return response


def make_request(
    url: str,
    headers: dict[str, str] | None = None,
    *,
    ok_statuses: frozenset[int] = frozenset({200, 404}),
    retriable_statuses: frozenset[int] = frozenset({403, *range(500, 600)}),
) -> ResponseType:
    """Retry transient direct failures, then retry through the browser.

    A blocked (403) direct request goes straight to Prowl. Other retriable
    statuses and connection errors get bounded exponential-backoff retries.
    Non-retriable responses return without invoking the browser.
    """
    token = get_process_cancel_token()

    def _direct() -> ResponseType | None:
        token.raise_if_cancelled()
        try:
            return session.get(url, headers=headers, allow_redirects=True, timeout=request_timeout)
        except CurlRequestException as error:
            logger.warning(f"Direct request to {url} failed: {error}")
            return None

    def _is_terminal(response: ResponseType | None) -> TypeGuard[ResponseType]:
        return response is not None and (
            response.status_code in ok_statuses or response.status_code not in retriable_statuses
        )

    def _wait(delay: float) -> None:
        token.wait(delay)
        token.raise_if_cancelled()

    def _browser() -> ProwlResponse | None:
        token.raise_if_cancelled()
        return _browser_retry(url)

    direct_retrying = Retrying(
        retry=retry_if_result(
            lambda response: (
                not _is_terminal(response) and (response is None or response.status_code != HTTPStatus.FORBIDDEN)
            ),
        ),
        stop=stop_after_attempt(request_attempts),
        wait=wait_exponential(multiplier=1, min=1, max=4),
        sleep=_wait,
        retry_error_callback=lambda state: state.outcome.result() if state.outcome is not None else None,
    )
    browser_retrying = Retrying(
        retry=retry_if_result(lambda response: not _is_terminal(response)),
        stop=stop_after_attempt(browser_attempts),
        wait=wait_exponential(multiplier=1, min=1, max=4),
        sleep=_wait,
        retry_error_callback=lambda state: state.outcome.result() if state.outcome is not None else None,
    )

    update_session_data()
    response: ResponseType | None = direct_retrying(_direct)
    if _is_terminal(response):
        return response

    response = browser_retrying(_browser)
    if _is_terminal(response):
        return response

    response = _direct()
    if response is None:
        msg = f"Unable to reach {url} after direct and browser retries"
        raise ScrapingError(msg, url=url)
    return response


def handle_request_response(response: ResponseType, url: str) -> None:
    """The function handles the response of a GET request and raises an exception if the response code is not 200.

    Parameters
    ----------
    response : ResponseType
        The parameter `response` is of type `ResponseType`, a union of `Response`, `CurlResponse` and
        `ProwlResponse`.
        This object typically contains information about the response received from the server,
        such as the status code, headers, and response body.
    url: str
        The url on which request was made
    """
    response_code = response.status_code
    if response_code != status_code_200:
        msg = f"Unable to downloaded assets. Reason - {response.text}"
        raise ScrapingError(msg, url=url, response=response)


def slugify(string: str) -> str:
    """The `slugify` function converts a string to a slug format.

    Parameters
    ----------
    string : str
        The `string` parameter is a string that you want to convert to a slug format.

    Returns
    -------
        The function `slugify` returns a modified version of the input string in slug format.
    """
    # Convert to lowercase
    modified_string = string.lower()

    # Remove special characters
    modified_string = re.sub(r"[^\w\s-]", ".", modified_string)

    # Replace spaces with dashes
    modified_string = re.sub(r"\s+", ".", modified_string)

    # Collapse separator runs
    modified_string = re.sub(r"-+", ".", modified_string)
    modified_string = re.sub(r"\.+", ".", modified_string)

    # Remove leading and trailing dashes
    return modified_string.strip(".")


def _check_version(output: str) -> None:
    """Check version."""
    # Java version output differs by distribution, so parse the quoted version instead of matching vendor text.
    version_match = re.search(r'version "(?P<major>\d+)(?:\.(?P<minor>\d+))?', output)
    if not version_match:
        raise subprocess.CalledProcessError(-1, "java -version")
    major_version = int(version_match.group("major"))
    # Old Java reports versions as 1.x, so Java 8 appears as 1.8 and needs minor-version normalization.
    if major_version == 1 and version_match.group("minor"):
        major_version = int(version_match.group("minor"))
    if major_version < minimum_java_major_version:
        raise subprocess.CalledProcessError(-1, "java -version")


def check_java() -> None:
    """Check that the installed Java version meets the minimum requirement."""
    try:
        jd = subprocess.check_output(["java", "-version"], stderr=subprocess.STDOUT).decode("utf-8")
        jd = jd[1:-1]
        _check_version(jd)
        logger.debug("Cool!! Java is available")
    except subprocess.CalledProcessError:
        logger.error(f"Java >= {minimum_java_major_version} must be installed")
        sys.exit(-1)


def delete_old_changelog() -> None:
    """The function `delete_old_changelog` deleted old changelog file."""
    Path(changelog_file).unlink(missing_ok=True)


def apkmirror_status_check(package_name: str, exclude: list[str] | None = None) -> Any:
    """The `apkmirror_status_check` function checks if an app exists on APKMirror.

    Parameters
    ----------
    package_name : str
        The `package_name` parameter is a string that represents the name of the app package to check on
    APKMirror.
    exclude : list[str] | None
        Release channels such as `alpha` and `beta` that the latest release must not come from.

    Returns
    -------
        the response from the APKMirror API as a JSON object.
    """
    body: dict[str, list[str]] = {"pnames": [package_name]}
    if exclude:
        body["exclude"] = exclude
    response = curl_cffi.post(APK_MIRROR_APK_CHECK, json=body, headers=request_header, timeout=60)
    return response.json()


def contains_any_word(string: str, words: list[str]) -> bool:
    """Checks if a string contains any word."""
    return any(word in string for word in words)


def datetime_to_ms_epoch(dt: datetime) -> int:
    """Returns millis since epoch."""
    microseconds = time.mktime(dt.timetuple()) * 1000000 + dt.microsecond
    return round(microseconds / float(1000))


def fetch_updates(url: str) -> dict[str, Any]:
    """Fetch release metadata, retrying transient HTTP failures."""
    for attempt in range(update_fetch_attempts):
        try:
            with urllib.request.urlopen(url, timeout=15) as source:
                return json.load(source)  # type: ignore[no-any-return]
        except urllib.error.HTTPError as error:
            if error.code not in {502, 503, 504} or attempt == update_fetch_attempts - 1:
                raise
            time.sleep(attempt + 1)
    msg = "Update fetch exhausted without a response"
    raise RuntimeError(msg)


def load_older_updates(env: Env) -> dict[str, Any]:
    """Load previous updates without replacing them on a failed fetch."""
    update_file_url = updates_file_url.format(
        github_repository=env.str("GITHUB_REPOSITORY"),
        branch_name=branch_name,
        updates_file=updates_file,
    )
    try:
        return fetch_updates(update_file_url)
    except urllib.error.HTTPError as error:
        if error.code != HTTPStatus.NOT_FOUND:
            raise
        return {}


def get_build_revision(previous: dict[str, Any] | None, version: str, build_hash: str) -> int:
    """Count distinct builds within the current upstream app version."""
    if not previous or previous.get(app_version_key) != version:
        return 0
    revision = previous.get("build_revision", 0)
    if not isinstance(revision, int) or revision < 0:
        revision = 0
    if previous.get("app_dump", {}).get("build_hash") == build_hash:
        return revision
    return revision + 1


def save_patch_info(app: APP, updates_info: dict[str, Any]) -> dict[str, Any]:
    """Save version info a patching resources used to a file."""
    updates_info[app.app_name] = {
        app_version_key: app.get_effective_version(),
        "build_revision": app.build_revision,
        patches_versions_key: app.get_patch_bundles_versions(),
        cli_version_key: app.resource["cli"]["version"],
        "ms_epoch_since_patched": datetime_to_ms_epoch(datetime.now(ZoneInfo(time_zone))),
        "date_patched": datetime.now(ZoneInfo(time_zone)),
        "app_dump": app.for_dump(),
        "output_file_name": app.get_output_file_name(),
    }
    app_dump = updates_info[app.app_name]["app_dump"]
    app_dump[pbundles_norm_hashes_key] = app.compute_pb_norm_hashes()
    return updates_info


def _write_obtainium_json_config(
    app_data: dict[str, Any],
    app_info: tuple[str, str],
    sources_path: Path,
    repo_info: tuple[str, str],
    config: BuilderConfig,
) -> None:
    """Write an Obtainium JSON app config next to its companion HTML source page."""
    app_name, _html_file_name = app_info
    github_repository, obtainium_github_tag = repo_info

    private_repo = getattr(config, "obtainium_gh_private_export", None)
    if not private_repo:
        return

    json_dir = sources_path / "json"
    json_dir.mkdir(exist_ok=True)

    app_dump = app_data.get("app_dump", {})
    output_file_name = str(app_data.get("output_file_name", ""))
    patched_apk = Path("apks") / output_file_name

    try:
        from pyaxmlparser import APK  # noqa: PLC0415

        from src.apks.silence import silence_pyaxmlparser  # noqa: PLC0415

        with silence_pyaxmlparser():
            _apk = APK(patched_apk)
            app_label = _apk.application or app_name
            package_name = _apk.packagename or app_dump["package_name"]
    except Exception:  # noqa: BLE001  # pyaxmlparser raises generic errors
        app_label = app_name
        package_name = app_dump["package_name"]

    # URL pointing to the index repo - Obtainium filters releases by tag name
    resource_url = f"https://github.com/{private_repo}"
    encoded_app_name = quote(str(app_name), safe="")

    # ChangeLog URL - point to per-app release in index repo when available.
    if private_repo:
        change_log_url = f"https://github.com/{private_repo}/releases/tag/{encoded_app_name}"
    elif obtainium_github_tag == "latest":
        change_log_url = f"https://github.com/{github_repository}/releases/latest"
    else:
        encoded_tag = quote(obtainium_github_tag, safe="")
        change_log_url = f"https://github.com/{github_repository}/releases/tag/{encoded_tag}"

    additional_settings = {
        "includePrereleases": False,
        "verifyLatestTag": False,
        "fallbackToOlderReleases": True,
        "filterReleaseTitlesByRegEx": app_label,
        "filterReleaseNotesByRegEx": "",
        "githubBuildVerificationMode": "off",
        "sortMethodChoice": "date",
        "useLatestAssetDateAsReleaseDate": False,
        "trackOnly": False,
        "onDemandOnly": False,
        "exemptFromBackgroundUpdates": False,
        "skipUpdateNotifications": False,
        "versionStringSource": "assetName",
        "versionExtractionRegEx": r"Version(.*?)-PatchVersion.*-BuildRevision([0-9]+)-BuildHash([0-9a-f]{6})",
        "matchGroupToUse": "$1-$2+$3",
        "versionDetection": "pseudo",
        "apkFilterRegEx": app_name,
        "invertAPKFilter": False,
        "autoApkFilterByArch": True,
        "shizukuPretendToBeGooglePlay": False,
        "allowInsecure": False,
        "refreshBeforeDownload": False,
        "includeZips": False,
        "zippedApkFilterRegEx": "",
        "includeTarballs": False,
        "tarballedApkFilterRegEx": "",
        "enforceGitHubAttestations": False,
        "releaseDateAsVersion": False,
        "releaseTitleAsVersion": False,
        "extractVersionFromAssetName": True,
        "releaseCommitShaAsVersion": False,
        "useVersionCodeAsOSVersion": False,
    }

    app_json = {
        "apps": [
            {
                "id": package_name,
                "name": app_label,
                "url": resource_url,
                "author": "Morphe",
                "preferredApkIndex": 0,
                "additionalSettings": json.dumps(additional_settings),
                "categories": ["RVX-Builds"],
                "changeLog": change_log_url,
                "overrideSource": None,
            },
        ],
    }

    json_file_name = f"{slugify(str(app_name)) or 'app'}.json"
    json_file_path = json_dir / json_file_name
    json_file_path.write_text(json.dumps(app_json, indent=2), encoding="utf_8")
    logger.info(f"Generated Obtainium JSON config for {app_name}: {json_file_path}")


def generate_per_app_changelog(app_data: dict[str, Any]) -> str:
    """Generate a per-app Markdown changelog.

    Uses the module-level ``changelogs`` dict directly. Only matched entries
    are rendered, sorted by release date (latest first).

    Parameters
    ----------
    app_data : dict[str, Any]
        The app data entry from ``updates_info``.

    Returns
    -------
    str
        The formatted Markdown changelog.
    """
    app_dump = app_data.get("app_dump", {})
    app_version = app_data.get("app_version")

    lines: list[str] = [f"**App Version:** {app_version}"]
    if "build_revision" in app_data:
        lines.append(f"**Build Revision:** {app_data['build_revision']}")
    if build_hash := app_dump.get("build_hash"):
        lines.append(f"**Build Hash:** {build_hash}")
    lines.append("")

    matched = patch_changelog_entries(app_dump)
    cli_url = app_dump.get("cli_dl", "").strip()
    cli_version = app_dump.get("resource", {}).get("cli", {}).get("version", "")
    if entry := changelogs.get((cli_url, cli_version)):
        matched.add(entry)
    lines.extend(format_changelog(meta, heading_level="##") for meta in SourceMetadata.sort_by_latest_release(matched))

    return "\n".join(lines)


def write_per_app_changelogs(updates_info: dict[str, Any]) -> None:
    """Write per-app changelog files to the ``obtainium_sources/changelogs/`` directory.

    Parameters
    ----------
    updates_info : dict[str, Any]
        The updates info dict keyed by app name.
    """
    output_dir = Path("obtainium_sources/changelogs")
    output_dir.mkdir(exist_ok=True)

    for app_name, app_data in updates_info.items():
        if "output_file_name" not in app_data:
            continue
        changelog = generate_per_app_changelog(app_data)
        file_path = output_dir / f"{app_name}.md"
        file_path.write_text(changelog, encoding="utf_8")


def generate_obtainium_export(updates_info: dict[str, Any], config: BuilderConfig) -> None:
    """Generate HTML files for Obtainium."""
    if not config.obtainium_export and not config.obtainium_gh_private_export:
        return

    obtainium_sources_path = Path("obtainium_sources")
    obtainium_sources_path.mkdir(exist_ok=True)

    github_repository = config.env.str("GITHUB_REPOSITORY", "")
    obtainium_github_tag = config.obtainium_github_tag

    if not github_repository:
        logger.warning("GITHUB_REPOSITORY not set. Skipping Obtainium export.")
        return

    for app_name, app_data in updates_info.items():
        if "output_file_name" not in app_data:
            continue

        # Release asset names are URL path segments, so encode them without allowing slash traversal.
        output_file_name = str(app_data["output_file_name"])
        encoded_output_file_name = quote(output_file_name, safe="")

        private_repo = getattr(config, "obtainium_gh_private_export", None)
        encoded_app_name = quote(str(app_name), safe="")

        # When index repo is configured, use per-app release URL.
        if private_repo:
            download_url = (
                f"https://github.com/{private_repo}/releases/download/{encoded_app_name}/{encoded_output_file_name}"
            )
        else:
            # Tags are also path segments, and custom tags may contain characters that need encoding.
            encoded_obtainium_github_tag = quote(obtainium_github_tag, safe="")

            # Construct the same public release URL shape GitHub serves for release assets.
            if obtainium_github_tag == "latest":
                # Latest release URLs let the generated HTML survive timestamp-based release tags.
                download_url = (
                    f"https://github.com/{github_repository}/releases/latest/download/{encoded_output_file_name}"
                )
            else:
                # Fixed tag URLs are available for users who keep a stable release tag outside the default workflow.
                download_url = (
                    f"https://github.com/{github_repository}/releases/download/"
                    f"{encoded_obtainium_github_tag}/{encoded_output_file_name}"
                )

        # The HTML source hashes the APK link by default, so this label is informational for users.
        display_version = html.escape(str(app_data.get(app_version_key, "unknown")))
        # App names may come from env configuration, so escape text and slug filenames before writing HTML.
        display_app_name = html.escape(str(app_name))
        html_file_name = f"{slugify(str(app_name)) or 'app'}.html"
        html_content = f"""
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{display_app_name}</title>
</head>
<body>
    <h1>{display_app_name}</h1>
    <p>Latest version: {display_version}</p>
    <a href="{download_url}">Download APK</a>
</body>
</html>
"""
        # Each app gets one HTML source page so users can subscribe to only the apps they patch.
        html_file_path = obtainium_sources_path / html_file_name
        html_file_path.write_text(html_content.strip(), encoding="utf_8")
        logger.info(f"Generated Obtainium export for {app_name}: {html_file_path}")

        # Generate Obtainium JSON config alongside the HTML source.
        _write_obtainium_json_config(
            app_data,
            (app_name, html_file_name),
            obtainium_sources_path,
            (github_repository, obtainium_github_tag),
            config,
        )
