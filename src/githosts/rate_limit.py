"""Shared, cancellable cooldowns for git-host release APIs."""

import math
import time
from dataclasses import dataclass
from datetime import UTC
from email.utils import parsedate_to_datetime
from http import HTTPStatus
from threading import Lock
from typing import cast
from urllib.parse import urlsplit
lazy from collections.abc import Callable

from loguru import logger
from tenacity import RetryCallState, Retrying, retry_if_result, stop_after_attempt
lazy from curl_cffi import Response

from src.exceptions import DownloadError
from src.signals import get_process_cancel_token
lazy from src.signals import CancellationToken

MAX_ATTEMPTS = 3
BACKOFF_SECONDS = 60
MAX_WAIT = 180
PROBE_POLL_INTERVAL = 0.1
RATE_LIMIT_MESSAGES = ("api rate limit exceeded", "secondary rate limit")


@dataclass(slots=True)
class _HostState:
    resume_at: float | None = None
    probing: bool = False


_hosts: dict[str, _HostState] = {}
_lock = Lock()


def _state(authority: str) -> _HostState:
    with _lock:
        if authority not in _hosts:
            _hosts[authority] = _HostState()
        return _hosts[authority]


def _retry_after(value: str) -> float | None:
    try:
        seconds = float(value)
    except ValueError:
        try:
            date = parsedate_to_datetime(value)
            if date.tzinfo is None:
                date = date.replace(tzinfo=UTC)
            seconds = date.timestamp() - time.time()
        except ValueError, TypeError, OverflowError:
            return None
    return max(0, seconds) if math.isfinite(seconds) else None


def rate_limit_delay(response: Response, attempt: int) -> float | None:
    """Return the server-directed cooldown, or None for a non-rate-limit response."""
    if response.status_code not in {HTTPStatus.FORBIDDEN, HTTPStatus.TOO_MANY_REQUESTS}:
        return None
    retry_after = _retry_after(response.headers.get("Retry-After", ""))
    exhausted = response.headers.get("X-RateLimit-Remaining", response.headers.get("RateLimit-Remaining")) == "0"
    if response.status_code == HTTPStatus.FORBIDDEN and not (
        exhausted or retry_after is not None or any(marker in response.text.lower() for marker in RATE_LIMIT_MESSAGES)
    ):
        return None
    reset_at = response.headers.get("X-RateLimit-Reset", response.headers.get("RateLimit-Reset", ""))
    reset_delay = None
    if exhausted:
        try:
            seconds = float(reset_at) - time.time()
            if math.isfinite(seconds):
                reset_delay = max(0, seconds)
        except ValueError:
            pass
    delays = [delay for delay in (retry_after, reset_delay) if delay is not None]
    return max(delays) if delays else BACKOFF_SECONDS * 2**attempt


def _wait_for_host(
    state: _HostState,
    token: CancellationToken,
    url: str,
    remaining_wait: float,
) -> tuple[float | None, float]:
    while True:
        token.raise_if_cancelled()
        now = time.monotonic()
        with _lock:
            resume_at = state.resume_at
            if resume_at is None:
                return None, remaining_wait
            if resume_at <= now and not state.probing:
                state.probing = True
                return resume_at, remaining_wait
            delay = PROBE_POLL_INTERVAL if state.probing else resume_at - now
        if delay > remaining_wait:
            msg = f"Release API cooldown exceeds the {MAX_WAIT}s retry budget"
            raise DownloadError(msg, url=url)
        token.wait(delay)
        remaining_wait -= delay


def request_with_rate_limit(url: str, send: Callable[[], Response]) -> Response:
    """Retry rate-limited reads and pause other workers sharing the host."""
    authority = urlsplit(url).netloc.lower()
    state = _state(authority)
    token = get_process_cancel_token()
    remaining_wait: float = MAX_WAIT
    limited = False

    def _send() -> Response:
        nonlocal limited, remaining_wait
        probe, remaining_wait = _wait_for_host(state, token, url, remaining_wait)
        recovered = False
        try:
            token.raise_if_cancelled()
            response = send()
            attempt = retrying.statistics["attempt_number"]
            cooldown = rate_limit_delay(response, attempt - 1)
            limited = cooldown is not None
            if cooldown is None:
                recovered = True
            else:
                with _lock:
                    deadline = time.monotonic() + cooldown
                    state.resume_at = deadline if state.resume_at is None else max(state.resume_at, deadline)
                logger.warning(
                    "Rate limited by {} (HTTP {}), cooldown {:.1f}s (attempt {}/{}).",
                    authority,
                    response.status_code,
                    cooldown,
                    attempt,
                    MAX_ATTEMPTS,
                )
            return response
        finally:
            if probe is not None:
                with _lock:
                    if recovered and state.resume_at == probe:
                        state.resume_at = None
                    state.probing = False

    def _close_before_retry(attempt: RetryCallState) -> None:
        if attempt.outcome is not None:
            attempt.outcome.result().close()

    retrying = Retrying(
        retry=retry_if_result(lambda _: limited),
        stop=stop_after_attempt(MAX_ATTEMPTS),
        before_sleep=_close_before_retry,
        retry_error_callback=lambda state: state.outcome.result() if state.outcome is not None else None,
    )
    return cast("Response", retrying(_send))
