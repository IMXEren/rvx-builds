"""Shared, cancellable cooldowns for git-host release APIs."""

import math
import time
from dataclasses import dataclass, field
from datetime import UTC
from email.utils import parsedate_to_datetime
from http import HTTPStatus
from threading import Lock
from typing import cast
from urllib.parse import urlsplit
lazy from collections.abc import Callable

from loguru import logger
from tenacity import RetryCallState, Retrying, retry_if_result, stop_after_attempt
lazy from requests import Response

from src.signals import get_process_cancel_token

MAX_ATTEMPTS = 3
BACKOFF_SECONDS = 60
RATE_LIMIT_MESSAGES = ("api rate limit exceeded", "secondary rate limit")


@dataclass(slots=True)
class _HostState:
    gate: Lock = field(default_factory=Lock)
    resume_at: float = 0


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


def request_with_rate_limit(url: str, send: Callable[[], Response]) -> Response:
    """Retry rate-limited reads and pause other workers sharing the host."""
    authority = urlsplit(url).netloc.lower()
    state = _state(authority)
    token = get_process_cancel_token()

    def _send() -> Response:
        while True:
            token.raise_if_cancelled()
            # Publish cooldowns before another worker sends a request.
            with state.gate:
                with _lock:
                    delay = state.resume_at - time.monotonic()
                if delay <= 0:
                    token.raise_if_cancelled()
                    response = send()
                    attempt = retrying.statistics["attempt_number"]
                    cooldown = rate_limit_delay(response, attempt - 1)
                    if cooldown is not None:
                        final_url = getattr(response, "url", None)
                        final_authority = (
                            urlsplit(final_url).netloc.lower() if isinstance(final_url, str) else authority
                        )
                        final_state = _state(final_authority or authority)
                        with _lock:
                            deadline = time.monotonic() + cooldown
                            state.resume_at = max(state.resume_at, deadline)
                            final_state.resume_at = max(final_state.resume_at, deadline)
                        logger.warning(
                            "Rate limited by {} (HTTP {}), cooldown {:.1f}s (attempt {}/{}).",
                            final_authority or authority,
                            response.status_code,
                            cooldown,
                            attempt,
                            MAX_ATTEMPTS,
                        )
                    return response
            token.wait(min(max(0, delay), BACKOFF_SECONDS))

    def _close_before_retry(attempt: RetryCallState) -> None:
        if attempt.outcome is not None:
            attempt.outcome.result().close()

    retrying = Retrying(
        retry=retry_if_result(lambda response: rate_limit_delay(response, 0) is not None),
        stop=stop_after_attempt(MAX_ATTEMPTS),
        before_sleep=_close_before_retry,
        retry_error_callback=lambda state: state.outcome.result() if state.outcome is not None else None,
    )
    return cast("Response", retrying(_send))
