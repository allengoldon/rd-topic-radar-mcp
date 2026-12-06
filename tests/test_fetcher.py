"""Unit tests for SSRF protection, HTTPS-only validation, and retry behavior."""

from __future__ import annotations

import io
from pathlib import Path
import sys
import unittest
import urllib.error
import urllib.request

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.fetcher import (
    FetchError,
    SSRFProtectionError,
    SafeHttpClient,
    _SafeRedirectHandler,
    validate_public_https_url,
)


class _DummyResponse:
    def __init__(self, body: bytes, status: int = 200, url: str = "https://api.openalex.org/works") -> None:
        self._body = body
        self.status = status
        self._url = url
        self.headers = {"Content-Type": "application/json; charset=utf-8"}

    def read(self, n: int = -1) -> bytes:
        return self._body[:n] if n >= 0 else self._body

    def getcode(self) -> int:
        return self.status

    def geturl(self) -> str:
        return self._url

    def __enter__(self) -> _DummyResponse:
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None


class TestSSRFAndSafeFetcher(unittest.TestCase):
    def test_blocks_non_https_and_dangerous_schemes(self) -> None:
        for bad_url in (
            "http://export.arxiv.org/api/query?search_query=all:rag",
            "file:///etc/passwd",
            "ftp://api.github.com/repos",
            "gopher://127.0.0.1:70/",
            "https://user:secret@api.github.com/search/repositories",
            "https://api.github.com:8443/search/repositories",
        ):
            with self.subTest(url=bad_url):
                with self.assertRaises(SSRFProtectionError):
                    validate_public_https_url(bad_url)

    def test_blocks_private_ips_loopback_and_cloud_metadata(self) -> None:
        blocked_targets = (
            "https://127.0.0.1/admin",
            "https://localhost/secret",
            "https://[::1]/secret",
            "https://10.0.0.5/internal",
            "https://172.16.0.12/internal",
            "https://192.168.1.1/router",
            "https://100.64.0.10/cgnat",
            "https://169.254.169.254/latest/meta-data/",
            "https://100.100.100.200/latest/meta-data/",
            "https://metadata.google.internal/computeMetadata/v1/",
            "https://service.cluster.local/api",
            "https://internal.example.internal/status",
        )
        for url in blocked_targets:
            with self.subTest(url=url):
                with self.assertRaises(SSRFProtectionError):
                    validate_public_https_url(url, allowed_hosts=None)

    def test_blocks_dns_rebinding_to_private_or_metadata_ips(self) -> None:
        for resolved_ip in (
            "127.0.0.1",
            "10.1.2.3",
            "172.20.0.4",
            "192.168.0.10",
            "169.254.169.254",
            "100.64.10.2",
            "::1",
            "fe80::1",
            "::ffff:127.0.0.1",
        ):
            with self.subTest(resolved_ip=resolved_ip):
                with self.assertRaises(SSRFProtectionError):
                    validate_public_https_url(
                        "https://api.openalex.org/works",
                        resolver=lambda _h, _p, ip=resolved_ip: [ip],
                    )

    def test_blocks_unlisted_public_domain_by_default(self) -> None:
        with self.assertRaises(SSRFProtectionError):
            validate_public_https_url(
                "https://untrusted-host.example.com/api",
                resolver=lambda _h, _p: ["93.184.216.34"],
            )

    def test_allows_official_https_api_with_public_ip(self) -> None:
        valid_url = "https://api.openalex.org/works?search=rag"
        checked = validate_public_https_url(
            valid_url,
            resolver=lambda _h, _p: ["104.21.40.10"],
        )
        self.assertEqual(checked, valid_url)

    def test_redirect_handler_blocks_ssrf_redirect(self) -> None:
        handler = _SafeRedirectHandler(
            allowed_hosts=("api.openalex.org",),
            resolver=lambda _h, _p: ["104.21.40.10"],
        )
        req = urllib.request.Request("https://api.openalex.org/works")
        with self.assertRaises(SSRFProtectionError):
            handler.redirect_request(
                req,
                io.BytesIO(b""),
                302,
                "Found",
                {},
                "https://169.254.169.254/latest/meta-data/",
            )

    def test_retries_transient_http_503_then_succeeds(self) -> None:
        calls = {"count": 0}
        sleeps = []

        class _FlakyOpener:
            def open(self, request, timeout=20):
                calls["count"] += 1
                if calls["count"] < 3:
                    raise urllib.error.HTTPError(
                        request.full_url,
                        503,
                        "Service Unavailable",
                        hdrs={},
                        fp=io.BytesIO(b""),
                    )
                return _DummyResponse(b'{"results": []}', status=200, url=request.full_url)

        client = SafeHttpClient(
            max_retries=3,
            backoff_base_sec=0.25,
            resolver=lambda _h, _p: ["104.21.40.10"],
            opener=_FlakyOpener(),
            sleep_fn=sleeps.append,
        )
        resp = client.get_text("https://api.openalex.org/works?search=rag")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.body_text, '{"results": []}')
        self.assertEqual(calls["count"], 3)
        self.assertEqual(sleeps, [0.25, 0.5])

    def test_does_not_retry_http_404(self) -> None:
        calls = {"count": 0}

        class _NotFoundOpener:
            def open(self, request, timeout=20):
                calls["count"] += 1
                raise urllib.error.HTTPError(
                    request.full_url, 404, "Not Found", hdrs={}, fp=io.BytesIO(b"")
                )

        client = SafeHttpClient(
            max_retries=3,
            resolver=lambda _h, _p: ["140.82.121.6"],
            opener=_NotFoundOpener(),
            sleep_fn=lambda _s: None,
        )
        with self.assertRaises(FetchError) as ctx:
            client.get_text("https://api.github.com/repos/nonexistent/repo/releases")
        self.assertEqual(ctx.exception.status_code, 404)
        self.assertEqual(calls["count"], 1)


if __name__ == "__main__":
    unittest.main()
