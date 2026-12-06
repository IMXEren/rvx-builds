"""Exercise shared git-host rate limits over real HTTP connections."""

# ruff: noqa: PT009

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from typing import cast
from unittest import TestCase
from unittest.mock import patch

from src.githosts.gitlab import GitlabHost
from src.signals import CancellationToken
lazy from src.config import BuilderConfig


class _Server(ThreadingHTTPServer):
    """Record externally observed request arrival times."""

    def __init__(self) -> None:
        self.arrivals: dict[str, list[float]] = {}
        self.slow_started = threading.Event()
        self.allow_slow = threading.Event()
        super().__init__(("127.0.0.1", 0), _Handler)


class _Handler(BaseHTTPRequestHandler):
    """Limit the first lookup of one repository only."""

    def do_GET(self) -> None:
        """Serve a one-second rate limit or release inventory."""
        server = cast("_Server", self.server)
        arrivals = server.arrivals.setdefault(self.path, [])
        arrivals.append(time.monotonic())
        if "/team%2Fslow/" in self.path:
            server.slow_started.set()
            server.allow_slow.wait(5)
        if "/team%2Fpatches/" in self.path and len(arrivals) == 1:
            self.send_response(429)
            self.send_header("Retry-After", "1")
            body = b'{"message":"Rate limited"}'
        else:
            self.send_response(200)
            body = b'[{"tag_name":"v1"}]'
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class _Token(CancellationToken):
    """Signal when a worker enters a real cooldown wait."""

    def __init__(self) -> None:
        super().__init__()
        self.waiting = threading.Event()

    def wait(self, timeout: float | None = None) -> bool:
        """Expose wait entry without bypassing the real cancellation event."""
        self.waiting.set()
        return super().wait(timeout)


class RateLimitIntegrationTests(TestCase):
    """Release requests share a cooldown without pausing unrelated hosts."""

    def test_healthy_requests_do_not_wait_for_an_inflight_request(self) -> None:
        """Healthy calls to the same API can finish independently."""
        server = _Server()
        server_thread = threading.Thread(target=server.serve_forever)
        server_thread.start()
        origin = f"http://127.0.0.1:{server.server_port}"
        config = cast("BuilderConfig", SimpleNamespace(github_pat=None, gitlab_pat=None, git_hosts={}))
        try:
            with patch("src.githosts.rate_limit._hosts", {}), ThreadPoolExecutor(2) as workers:
                slow = workers.submit(GitlabHost(f"{origin}/team/slow", config).release)
                try:
                    self.assertTrue(server.slow_started.wait(3))
                    fast = workers.submit(GitlabHost(f"{origin}/team/fast", config).release)
                    self.assertEqual("v1", fast.result(timeout=3).tag)
                    self.assertFalse(slow.done())
                finally:
                    server.allow_slow.set()
                self.assertEqual("v1", slow.result(timeout=3).tag)
        finally:
            server.shutdown()
            server.server_close()
            server_thread.join(timeout=5)

    def test_parallel_repositories_share_cooldown(self) -> None:
        """A real 429 pauses another repository but not another authority."""
        server = _Server()
        server_thread = threading.Thread(target=server.serve_forever)
        server_thread.start()
        other_server = _Server()
        other_thread = threading.Thread(target=other_server.serve_forever)
        other_thread.start()
        token = _Token()
        origin = f"http://127.0.0.1:{server.server_port}"
        config = cast("BuilderConfig", SimpleNamespace(github_pat=None, gitlab_pat=None, git_hosts={}))
        try:
            with (
                patch("src.githosts.rate_limit._hosts", {}),
                patch("src.githosts.rate_limit.get_process_cancel_token", return_value=token),
                ThreadPoolExecutor(2) as workers,
            ):
                release = workers.submit(GitlabHost(f"{origin}/team/patches", config).release)
                self.assertTrue(token.waiting.wait(5), "API worker did not enter its cooldown")
                other_repo = workers.submit(GitlabHost(f"{origin}/team/other", config).release)
                other_host = GitlabHost(f"http://127.0.0.1:{other_server.server_port}/team/unrelated", config).release()
                self.assertEqual("v1", other_host.tag)
                self.assertEqual("v1", release.result(timeout=5).tag)
                self.assertEqual("v1", other_repo.result(timeout=5).tag)
            paths = {
                name: next(times for path, times in server.arrivals.items() if name in path)
                for name in ("team%2Fpatches/", "team%2Fother/")
            }
            limited = paths["team%2Fpatches/"]
            self.assertGreaterEqual(limited[1] - limited[0], 0.9)
            self.assertGreaterEqual(paths["team%2Fother/"][0] - limited[0], 0.9)
            other_arrival = next(iter(other_server.arrivals.values()))[0]
            self.assertLess(other_arrival, limited[1])
        finally:
            token.cancel()
            server.shutdown()
            server.server_close()
            server_thread.join(timeout=5)
            other_server.shutdown()
            other_server.server_close()
            other_thread.join(timeout=5)
