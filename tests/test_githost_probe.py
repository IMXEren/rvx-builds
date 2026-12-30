"""Unknown forge detection and its routing boundaries."""

# ruff: noqa: PT009

import json
import os
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from types import SimpleNamespace
from typing import cast
from unittest import TestCase
from unittest.mock import patch

from curl_cffi import Response

from src.downloader.factory import DownloaderFactory
from src.downloader.git_release import GitRelease
from src.githosts import HostKind, auth_headers, host_for, parse_hosts
from src.githosts.probe import MAX_PROBE_BYTES, PROBES, probe_kind
lazy from src.config import BuilderConfig

type ProbeReply = tuple[int, dict[str, object], dict[str, str]]


class _Server(ThreadingHTTPServer):
    """Serve provider fingerprints on an otherwise unknown origin."""

    def __init__(self) -> None:
        self.requests: list[str] = []
        self.credentials: list[str] = []
        self.responses: dict[str, ProbeReply] = {}
        super().__init__(("127.0.0.1", 0), _Handler)


class _Handler(BaseHTTPRequestHandler):
    """Record probe requests and return the endpoint fixtures."""

    def do_GET(self) -> None:
        """Send the configured response or a missing endpoint."""
        server = cast("_Server", self.server)
        server.requests.append(self.path)
        for key in ("Authorization", "Private-Token"):
            if key in self.headers:
                server.credentials.append(self.headers[key])
        status, payload, headers = server.responses.get(self.path, (404, {}, {}))
        content = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(content)))
        for key, value in headers.items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(content)


def _config(raw: str = "{}") -> BuilderConfig:
    return cast("BuilderConfig", SimpleNamespace(git_hosts=parse_hosts(raw), github_pat=None, gitlab_pat=None))


class ProbeTests(TestCase):
    """Test classification over real HTTP without calling unrelated hosts."""

    def setUp(self) -> None:
        """Isolate cached results and start an ephemeral loopback server."""
        self.enterContext(patch("src.githosts.probe._states", {}))
        self.server = _Server()
        self.worker = Thread(target=self.server.serve_forever)
        self.worker.start()
        self.addCleanup(self._stop_server)
        self.origin = f"http://127.0.0.1:{self.server.server_port}"

    def _stop_server(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.worker.join(timeout=5)

    def test_supported_fingerprints(self) -> None:
        """A real response identifies the forge without relying on generic version endpoints."""
        cases: tuple[tuple[HostKind, str, ProbeReply], ...] = (
            (HostKind.FORGEJO, "/api/forgejo/v1/version", (200, {"version": "17.0.0"}, {})),
            (HostKind.GITEA, "/api/v1/settings/api", (200, {"default_paging_num": 30, "max_response_items": 50}, {})),
            (HostKind.GITLAB, "/api/v4/version", (401, {}, {"X-GitLab-Meta": "{}"})),
            (HostKind.GITHUB, "/api/v3/meta", (200, {"installed_version": "3.22.0"}, {})),
        )
        for expected, path, response in cases:
            with self.subTest(kind=expected), patch("src.githosts.probe._states", {}):
                self.server.responses = {path: response}
                source = f"{self.origin}/team/repository/releases/latest"
                host = host_for(source, _config())
                self.assertIsNotNone(host)
                self.assertEqual(expected, host.kind if host else None)

    def test_parallel_lookups_share_one_probe(self) -> None:
        """Concurrent repo lookups share detection and the factory reuses it."""
        path = "/api/forgejo/v1/version"
        self.server.responses[path] = (200, {"version": "17.0.0"}, {})
        config = _config()
        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(lambda index: host_for(f"{self.origin}/team/repo{index}", config), range(4)))
        self.assertEqual([HostKind.FORGEJO] * 4, [host.kind if host else None for host in results])
        self.assertIsInstance(DownloaderFactory.create_downloader(config, f"{self.origin}/team/repo"), GitRelease)
        self.assertEqual([path], self.server.requests)
        self.assertEqual([], self.server.credentials)

    def test_factory_probes_an_unknown_repository(self) -> None:
        """An unknown forge can be used directly as an app's source."""
        self.server.responses["/api/v4/version"] = (401, {}, {"X-GitLab-Meta": "{}"})
        self.assertIsInstance(DownloaderFactory.create_downloader(_config(), f"{self.origin}/team/repo"), GitRelease)
        self.assertEqual("/api/v4/version", self.server.requests[-1])

    def test_inconclusive_responses_are_cached_and_redirects_are_not_followed(self) -> None:
        """Generic JSON and redirects do not classify a website as a forge."""
        self.server.responses["/api/v1/settings/api"] = (200, {"version": "1.0"}, {})
        self.server.responses["/api/forgejo/v1/version"] = (302, {}, {"Location": "/unexpected"})
        self.assertIsNone(probe_kind(self.origin))
        self.assertIsNone(host_for(f"{self.origin}/team/repo", _config()))
        self.assertEqual([path for _, path, _ in PROBES], self.server.requests)

    def test_transient_probe_result_expires(self) -> None:
        """A rate-limited origin can be detected after its Retry-After deadline."""
        path = "/api/forgejo/v1/version"
        self.server.responses[path] = (429, {}, {"Retry-After": "4"})
        with patch("src.githosts.probe.time.monotonic", return_value=100) as clock:
            self.assertIsNone(probe_kind(self.origin))
            self.server.responses[path] = (200, {"version": "17.0.0"}, {})
            clock.return_value = 103
            self.assertIsNone(probe_kind(self.origin))
            self.assertEqual([path], self.server.requests)
            clock.return_value = 104
            self.assertEqual(HostKind.FORGEJO, probe_kind(self.origin))
            self.assertEqual([path, path], self.server.requests)

    def test_probe_uses_the_environment_proxy(self) -> None:
        """An unresolvable origin is reachable only through the configured proxy."""
        origin = "http://lab.example.test"
        path = "/api/forgejo/v1/version"
        self.server.responses[origin + path] = (200, {"version": "17.0.0"}, {})
        with patch.dict(os.environ, {"http_proxy": self.origin, "no_proxy": ""}):
            self.assertEqual(HostKind.FORGEJO, probe_kind(origin))
        self.assertEqual([origin + path], self.server.requests)

    def test_oversized_probe_body_is_rejected(self) -> None:
        """A large JSON document is not a forge fingerprint."""
        payload: dict[str, object] = {"version": "17.0.0", "padding": "x" * MAX_PROBE_BYTES}
        self.server.responses["/api/forgejo/v1/version"] = (200, payload, {})
        self.assertIsNone(probe_kind(self.origin))

    def test_probe_does_not_send_credentials(self) -> None:
        """The host token is only used after detection."""
        authority = "lab.example.test"
        url = f"https://{authority}/team/repo"
        config = _config(f'{{{authority}: {{token: "synthetic-token"}}}}')
        response = Response()
        response.status_code = 401
        response.headers["X-GitLab-Meta"] = "{}"
        with patch("src.githosts.probe.Session") as session:
            get = session.return_value.__enter__.return_value.get
            get.return_value = response
            self.assertIsNotNone(host_for(url, config))
            self.assertNotIn("synthetic-token", str(session.mock_calls))
            self.assertFalse(get.call_args.kwargs["allow_redirects"])
        self.assertEqual({"PRIVATE-TOKEN": "synthetic-token"}, auth_headers(url, config))

    def test_non_repositories_and_known_hosts_are_not_probed(self) -> None:
        """Preserve configured providers and ordinary download URLs."""
        with patch("src.githosts.probe._identify") as identify:
            self.assertIsNotNone(host_for("https://github.com/example/repo", _config()))
            forced = _config("{forced.example.test: {kind: gitea}}")
            self.assertIsNotNone(host_for("https://forced.example.test/example/repo", forced))
            for path in ("/v1/patches.rvp", "/get/file?download=1", "/team/repo/-/raw/main/a.bin"):
                self.assertIsNone(host_for(self.origin + path, _config()))
            identify.assert_not_called()
