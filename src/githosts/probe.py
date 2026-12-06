"""Anonymous API detection for configured repository URLs on unknown hosts."""

import json
import time
from dataclasses import dataclass, field
from http import HTTPStatus
from math import inf
from threading import Lock

import requests
from loguru import logger
from requests.auth import AuthBase
from urllib3.exceptions import HTTPError

from src.githosts.base import HostKind
from src.githosts.rate_limit import rate_limit_delay

PROBE_TIMEOUT = (2, 3)
TRANSIENT_DELAY = 30
MAX_PROBE_BYTES = 16_384
PROBES = (
    (HostKind.FORGEJO, "/api/forgejo/v1/version", (("version", str),)),
    (HostKind.GITEA, "/api/v1/settings/api", (("default_paging_num", int), ("max_response_items", int))),
    (HostKind.GITLAB, "/api/v4/version", (("version", str), ("revision", str))),
    (HostKind.GITHUB, "/api/v3/meta", (("installed_version", str),)),
)


@dataclass(slots=True)
class _ProbeState:
    gate: Lock = field(default_factory=Lock)
    kind: HostKind | None = None
    recheck_at: float = 0


_states: dict[str, _ProbeState] = {}
_lock = Lock()


def detected_kind(origin: str) -> HostKind | None:
    """Read a detected kind without making a network request."""
    with _lock:
        state = _states.get(origin)
        return state.kind if state else None


def probe_kind(origin: str) -> HostKind | None:
    """Share a detection result or transient cooldown across workers."""
    with _lock:
        if origin not in _states:
            _states[origin] = _ProbeState()
        state = _states[origin]
    with state.gate:
        if time.monotonic() >= state.recheck_at:
            kind, retry_after = _identify(origin)
            with _lock:
                state.kind = kind
                state.recheck_at = inf if retry_after is None else time.monotonic() + retry_after
            if kind is not None:
                logger.debug("Detected {} release API at {}", kind.value, origin)
    return state.kind


class _AnonymousAuth(AuthBase):
    """Suppress .netrc auth without disabling proxy and CA settings."""

    def __call__(self, request: requests.PreparedRequest) -> requests.PreparedRequest:
        return request


def _identify(origin: str) -> tuple[HostKind | None, float | None]:
    retry_after: float | None = None
    with requests.Session() as session:
        session.auth = _AnonymousAuth()
        session.headers.update({"Accept": "application/json", "User-Agent": "rvx-builds/1.0"})
        try:
            for kind, path, fields in PROBES:
                with session.get(
                    origin + path,
                    allow_redirects=False,
                    timeout=PROBE_TIMEOUT,
                    stream=True,
                ) as response:
                    if response.status_code == HTTPStatus.TOO_MANY_REQUESTS:
                        return None, max(1, rate_limit_delay(response, 0) or 0)
                    if response.status_code >= HTTPStatus.INTERNAL_SERVER_ERROR:
                        retry_after = TRANSIENT_DELAY
                        continue
                    if detected := _match(kind, fields, response):
                        return detected, None
        except (requests.RequestException, HTTPError) as exc:
            logger.debug("Git host probe at {} failed: {}", origin, type(exc).__name__)
            retry_after = TRANSIENT_DELAY
    return None, retry_after


def _match(kind: HostKind, fields: tuple[tuple[str, type], ...], response: requests.Response) -> HostKind | None:
    if "X-GitLab-Meta" in response.headers:
        return HostKind.GITLAB
    if "X-GitHub-Enterprise-Version" in response.headers:
        return HostKind.GITHUB
    if response.status_code != HTTPStatus.OK or "json" not in response.headers.get("Content-Type", "").lower():
        return None
    body = response.raw.read(MAX_PROBE_BYTES + 1, decode_content=True)
    if len(body) > MAX_PROBE_BYTES:
        return None
    try:
        payload = json.loads(body)
    except ValueError:
        return None
    if isinstance(payload, dict) and all(type(payload.get(key)) is expected for key, expected in fields):
        return kind
    return None
