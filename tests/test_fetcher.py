"""Unit tests for SSRF-hardened URL validation, DNS/redirect checks, and HTTP retries."""

from __future__ import annotations

import gzip
import io
import unittest
import urllib.error
import urllib.request
from email.message import Message

from src.fetcher import (
    ALLOWED_ITUNES_HOSTS,
    FetchError,
    SSRFBlockedError,
    SafeHttpFetcher,
    validate_public_url,
)


def _public_dns(_host: str, _port: int):
    return ["93.184.216.34"]


class _FakeHttpResponse:
    def __init__(
        self,
        body: bytes,
        url: str,
        headers: dict | None = None,
    ) -> None:
        self._buf = io.BytesIO(body)
        self._url = url
        self.headers = headers or {}

    def geturl(self) -> str:
        return self._url

    def read(self, n: int = -1) -> bytes:
        return self._buf.read(n)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class TestFetcher(unittest.TestCase):
    def test_itunes_allowlist_and_scheme_enforcement(self) -> None:
        url = "https://itunes.apple.com/search?media=podcast&term=ai"
        self.assertEqual(
            validate_public_url(
                url,
                allowed_hosts=ALLOWED_ITUNES_HOSTS,
                allow_http=False,
                dns_resolver=_public_dns,
            ),
            url,
        )
        with self.assertRaises(SSRFBlockedError):
            validate_public_url(
                "http://itunes.apple.com/search?media=podcast",
                allowed_hosts=ALLOWED_ITUNES_HOSTS,
                allow_http=False,
                dns_resolver=_public_dns,
            )
        with self.assertRaises(SSRFBlockedError):
            validate_public_url(
                "https://evil.example.com/search",
                allowed_hosts=ALLOWED_ITUNES_HOSTS,
                allow_http=False,
                dns_resolver=_public_dns,
            )

    def test_blocks_private_loopback_imds_and_obfuscated_ips(self) -> None:
        bad_urls = [
            "",
            "file:///etc/passwd",
            "ftp://feeds.example.com/rss.xml",
            "https://user:pass@feeds.example.com/rss.xml",
            "https://localhost/rss.xml",
            "https://service.internal/rss.xml",
            "https://printer.local/rss.xml",
            "https://metadata.google.internal/computeMetadata/v1/",
            "https://127.0.0.1/rss.xml",
            "http://169.254.169.254/latest/meta-data/",
            "https://10.0.0.5/rss.xml",
            "https://[::1]/rss.xml",
            "https://2130706433/rss.xml",
            "https://0x7f000001/rss.xml",
            "https://feeds.example.com:8443/rss.xml",
            "https://intranet/rss.xml",
            "https://feeds.example.com/rss\nX-Injected: 1",
        ]
        for bad in bad_urls:
            with self.subTest(bad=bad):
                with self.assertRaises(SSRFBlockedError):
                    validate_public_url(
                        bad,
                        allowed_hosts=None,
                        allow_http=True,
                        dns_resolver=_public_dns,
                    )

    def test_blocks_dns_resolving_to_private_or_mapped_v6(self) -> None:
        for ip in ("127.0.0.1", "10.20.30.40", "169.254.169.254", "192.168.1.1", "100.64.0.1", "198.18.0.1", "::1", "::ffff:127.0.0.1", "fd00:ec2::254"):
            with self.subTest(ip=ip):
                with self.assertRaises(SSRFBlockedError):
                    validate_public_url(
                        "https://feeds.example.com/podcast.xml",
                        allowed_hosts=None,
                        allow_http=False,
                        dns_resolver=lambda _h, _p, addr=ip: [addr],
                    )

    def test_redirect_to_internal_ip_is_blocked(self) -> None:
        def _dns(host: str, _port: int):
            if host == "feeds.example.com":
                return ["93.184.216.34"]
            return ["127.0.0.1"]

        class _RedirectOpener(urllib.request.OpenerDirector):
            def open(self, fullurl, data=None, timeout=None):
                return _FakeHttpResponse(
                    b"<rss></rss>",
                    url="http://internal.corp/secret.xml",
                )

        fetcher = SafeHttpFetcher(
            dns_resolver=_dns,
            opener_factory=lambda: _RedirectOpener(),
        )
        with self.assertRaises(SSRFBlockedError):
            fetcher.get_xml_text("https://feeds.example.com/rss.xml")

    def test_retry_on_429_and_gzip_decode(self) -> None:
        xml_payload = b"<rss><channel><title>AI Pod</title></channel></rss>"
        gz_payload = gzip.compress(xml_payload)
        calls = {"n": 0}
        sleeps = []

        class _RetryOpener(urllib.request.OpenerDirector):
            def open(self, fullurl, data=None, timeout=None):
                calls["n"] += 1
                if calls["n"] == 1:
                    hdrs = Message()
                    hdrs["Retry-After"] = "0.1"
                    raise urllib.error.HTTPError(
                        fullurl.full_url, 429, "Too Many Requests", hdrs, None
                    )
                return _FakeHttpResponse(
                    gz_payload,
                    url=fullurl.full_url,
                    headers={"Content-Encoding": "gzip"},
                )

        fetcher = SafeHttpFetcher(
            max_retries=2,
            dns_resolver=_public_dns,
            sleep_fn=lambda d: sleeps.append(d),
            opener_factory=lambda: _RetryOpener(),
        )
        final_url, text = fetcher.get_xml_text("https://feeds.example.com/ai.rss")
        self.assertEqual(final_url, "https://feeds.example.com/ai.rss")
        self.assertIn("<title>AI Pod</title>", text)
        self.assertEqual(calls["n"], 2)
        self.assertEqual(sleeps, [0.1])

    def test_max_response_bytes_enforced(self) -> None:
        oversized = b"x" * 2048

        class _BigOpener(urllib.request.OpenerDirector):
            def open(self, fullurl, data=None, timeout=None):
                return _FakeHttpResponse(oversized, url=fullurl.full_url)

        fetcher = SafeHttpFetcher(
            max_response_bytes=1024,
            dns_resolver=_public_dns,
            opener_factory=lambda: _BigOpener(),
        )
        with self.assertRaises(FetchError):
            fetcher.get_xml_text("https://feeds.example.com/big.xml")


if __name__ == "__main__":
    unittest.main()
