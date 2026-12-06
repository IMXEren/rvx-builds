"""Rate-limit headers, shared cooldowns and cancellation."""

# ruff: noqa: PT009

from datetime import UTC, datetime
from email.utils import format_datetime
from unittest import TestCase
from unittest.mock import Mock, patch

import pytest
from requests import Response

from src.exceptions import DownloadError
from src.githosts.rate_limit import rate_limit_delay, request_with_rate_limit
from src.signals import CancellationToken, OperationCancelledError

URL = "https://git.example.test/resource"
NOW = 1_800_000_000


def _response(status: int, headers: dict[str, str] | None = None, body: str = "") -> Response:
    """Create a buffered response without a live connection."""
    response = Response()
    response.status_code = status
    response.url = URL
    response.headers.update(headers or {})
    response._content = body.encode()  # noqa: SLF001 - populate the real response fixture
    _ = response.content
    return response


class RateLimitPolicyTests(TestCase):
    """Only confirmed limits receive server-directed or fallback waits."""

    def setUp(self) -> None:
        """Use a fixed wall clock for reset and HTTP-date headers."""
        self.enterContext(patch("src.githosts.rate_limit.time.time", return_value=NOW))

    def test_retry_after_seconds_and_http_date(self) -> None:
        """Both Retry-After representations describe a delay."""
        date = format_datetime(datetime.fromtimestamp(NOW + 12, UTC), usegmt=True)
        for header in ("12", date):
            self.assertEqual(12, rate_limit_delay(_response(429, {"Retry-After": header}), 0))

    def test_exhausted_quota_uses_later_reset(self) -> None:
        """Primary quota reset cannot be shortened by Retry-After."""
        for prefix in ("X-RateLimit", "RateLimit"):
            headers = {f"{prefix}-Remaining": "0", f"{prefix}-Reset": str(NOW + 90), "Retry-After": "10"}
            self.assertEqual(90, rate_limit_delay(_response(403, headers), 0))

    def test_secondary_limit_ignores_unexhausted_primary_reset(self) -> None:
        """A secondary limit must not inherit an unrelated primary quota reset."""
        headers = {"X-RateLimit-Remaining": "20", "X-RateLimit-Reset": str(NOW + 3600), "Retry-After": "15"}
        self.assertEqual(15, rate_limit_delay(_response(403, headers), 0))

    def test_confirmed_rate_limit_messages(self) -> None:
        """Primary and secondary GitHub limit messages identify an otherwise bare 403."""
        for message in ("API rate limit exceeded", "You have exceeded a secondary rate limit"):
            self.assertEqual(60, rate_limit_delay(_response(403, body=message), 0))

    def test_ordinary_denials_are_not_retried(self) -> None:
        """Permission failures and unrelated statuses remain terminal."""
        for status in (200, 401, 403, 404, 500):
            self.assertIsNone(rate_limit_delay(_response(status, body="Access denied"), 0))

    def test_invalid_headers_use_bounded_attempt_backoff(self) -> None:
        """Malformed or non-finite headers cannot poison cooldown state."""
        for value in ("invalid", "NaN", "inf"):
            self.assertEqual(120, rate_limit_delay(_response(429, {"Retry-After": value}), 1))
        headers = {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "?"}
        self.assertEqual(60, rate_limit_delay(_response(429, headers), 0))

    def test_elapsed_headers_allow_immediate_retry(self) -> None:
        """Past deadlines do not create negative waits."""
        headers = {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(NOW - 1)}
        self.assertEqual(0, rate_limit_delay(_response(403, headers), 0))


class RateLimitedRequestTests(TestCase):
    """Retry budgets and host state are shared across git-host API calls."""

    def setUp(self) -> None:
        """Advance a fake monotonic clock instead of sleeping through cooldowns."""
        self.clock = 0.0
        self.token = Mock(spec=CancellationToken)
        self.token.wait.side_effect = self._advance
        self.enterContext(patch("src.githosts.rate_limit._hosts", {}))
        self.enterContext(patch("src.githosts.rate_limit.time.monotonic", side_effect=lambda: self.clock))
        self.enterContext(patch("src.githosts.rate_limit.get_process_cancel_token", return_value=self.token))

    def _advance(self, delay: float) -> None:
        self.clock += delay

    def test_retry_closes_rejected_stream_and_returns_success(self) -> None:
        """A rejected stream is closed before the successful response is returned."""
        limited, success = _response(429, {"Retry-After": "5"}), _response(200)
        send = Mock(side_effect=[limited, success])
        with patch.object(limited, "close") as close:
            self.assertIs(success, request_with_rate_limit(URL, send))
        close.assert_called_once()
        self.assertEqual(5, self.clock)
        self.assertEqual(2, send.call_count)

    def test_retry_budget_returns_final_failure(self) -> None:
        """Exhausted retries leave the final response to the caller's normal error handler."""
        response = _response(429, {"Retry-After": "1"})
        send = Mock(return_value=response)
        with patch.object(response, "close") as close:
            self.assertIs(response, request_with_rate_limit(URL, send))
        self.assertEqual(3, send.call_count)
        self.assertEqual(2, close.call_count)

    def test_default_backoff_excludes_request_latency(self) -> None:
        """Both default cooldowns fit the wait budget even when HTTP takes time."""
        limited = _response(429)

        def send() -> Response:
            self.clock += 0.25
            return limited

        wrapped = Mock(side_effect=send)
        self.assertIs(limited, request_with_rate_limit(URL, wrapped))
        self.assertEqual(3, wrapped.call_count)
        self.assertEqual([60, 120], [call.args[0] for call in self.token.wait.call_args_list])
        self.assertEqual(180.75, self.clock)

    def test_shared_cooldown_is_host_scoped(self) -> None:
        """Later workers inherit even an exhausted worker's cooldown, but other hosts don't."""
        request_with_rate_limit(URL, Mock(return_value=_response(429, {"Retry-After": "5"})))
        self.assertEqual(10, self.clock)
        request_with_rate_limit("https://other.example.test/file", Mock(return_value=_response(200)))
        self.assertEqual(10, self.clock)
        request_with_rate_limit("https://git.example.test/other-repo", Mock(return_value=_response(200)))
        self.assertEqual(15, self.clock)

    def test_long_cooldown_fails_without_waiting_or_retrying_early(self) -> None:
        """A server deadline outside the local budget remains shared but does not stall workers."""
        send = Mock(return_value=_response(429, {"Retry-After": "86400"}))
        for _ in range(2):
            with pytest.raises(DownloadError, match="retry budget"):
                request_with_rate_limit(URL, send)
        send.assert_called_once()
        self.token.wait.assert_not_called()

    def test_cancellation_interrupts_cooldown(self) -> None:
        """No further request is sent after cancellation during a wait."""
        token = CancellationToken()

        def cancel(_delay: float) -> None:
            token.cancel()

        send = Mock(return_value=_response(429, {"Retry-After": "60"}))
        self.token.wait.side_effect = cancel
        self.token.raise_if_cancelled.side_effect = token.raise_if_cancelled
        with pytest.raises(OperationCancelledError):
            request_with_rate_limit(URL, send)
        self.assertEqual(1, send.call_count)

    def test_permission_denied_returns_without_retry(self) -> None:
        """An ordinary 403 neither sleeps nor consumes retry attempts."""
        response = _response(403, body="Permission denied")
        send = Mock(return_value=response)
        self.assertIs(response, request_with_rate_limit(URL, send))
        send.assert_called_once()
        self.token.wait.assert_not_called()
