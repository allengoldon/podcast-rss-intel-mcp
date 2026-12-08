"""SSRF-hardened HTTP/HTTPS client for Apple iTunes Search API and public Podcast RSS/Atom XML feeds."""

from __future__ import annotations

import gzip
import ipaddress
import json
import os
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from typing import Any, Callable, Dict, FrozenSet, Iterable, Optional, Tuple, Union

from src.models import DEFAULT_USER_AGENT

ALLOWED_ITUNES_HOSTS: FrozenSet[str] = frozenset({"itunes.apple.com"})
_FAKE_IP_PROXY_NET = ipaddress.ip_network("198.18.0.0/15")
MAX_RESPONSE_BYTES: int = 20 * 1024 * 1024  # 20 MiB memory safety cap for large podcast XML feeds
RETRYABLE_HTTP_STATUSES: FrozenSet[int] = frozenset({429, 500, 502, 503, 504})

BLOCKED_HOSTNAMES: FrozenSet[str] = frozenset(
    {
        "localhost",
        "localhost.localdomain",
        "ip6-localhost",
        "ip6-loopback",
        "metadata",
        "metadata.google.internal",
        "metadata.goog",
        "instance-data",
        "instance-data.ec2.internal",
    }
)

BLOCKED_HOSTNAME_SUFFIXES: Tuple[str, ...] = (
    ".localhost",
    ".local",
    ".localdomain",
    ".internal",
    ".home.arpa",
)

_BLOCKED_V4_NETWORKS = (
    ipaddress.ip_network("0.0.0.0/8"),        # Unspecified / current network
    ipaddress.ip_network("10.0.0.0/8"),       # RFC 1918 private LAN
    ipaddress.ip_network("100.64.0.0/10"),    # CGNAT shared address space
    ipaddress.ip_network("127.0.0.0/8"),      # Loopback
    ipaddress.ip_network("169.254.0.0/16"),   # Link-local / Cloud IMDS metadata
    ipaddress.ip_network("172.16.0.0/12"),    # RFC 1918 private LAN
    ipaddress.ip_network("192.0.0.0/24"),     # IETF protocol assignments
    ipaddress.ip_network("192.0.2.0/24"),     # TEST-NET-1
    ipaddress.ip_network("192.168.0.0/16"),   # RFC 1918 private LAN
    ipaddress.ip_network("198.18.0.0/15"),    # Benchmarking
    ipaddress.ip_network("198.51.100.0/24"),  # TEST-NET-2
    ipaddress.ip_network("203.0.113.0/24"),   # TEST-NET-3
    ipaddress.ip_network("224.0.0.0/4"),      # Multicast
    ipaddress.ip_network("240.0.0.0/4"),      # Reserved / broadcast
)
_BLOCKED_V6_NETWORKS = (
    ipaddress.ip_network("::/128"),           # Unspecified
    ipaddress.ip_network("::1/128"),          # Loopback
    ipaddress.ip_network("64:ff9b::/96"),     # NAT64 well-known prefix
    ipaddress.ip_network("100::/64"),         # Discard-only
    ipaddress.ip_network("fc00::/7"),         # Unique local address (ULA)
    ipaddress.ip_network("fe80::/10"),        # Link-local
    ipaddress.ip_network("ff00::/8"),         # Multicast
    ipaddress.ip_network("2001:db8::/32"),    # Documentation
    ipaddress.ip_network("fd00:ec2::254/128"),  # AWS IPv6 IMDS
)
_METADATA_IPS: FrozenSet[str] = frozenset(
    {
        "169.254.169.254",
        "169.254.170.2",
        "100.100.100.200",
        "fd00:ec2::254",
    }
)


class FetchError(RuntimeError):
    """Raised when an upstream Apple iTunes or public RSS feed request fails."""


class SSRFBlockedError(FetchError):
    """Raised when a URL or redirect violates scheme, host, or public-IP SSRF checks."""


def _is_non_public_ip(ip_text: str) -> bool:
    """Return True if the IP belongs to loopback, private, CGNAT, link-local, or metadata ranges."""
    cleaned = ip_text.split("%", 1)[0].strip()
    if not cleaned or cleaned in _METADATA_IPS:
        return True
    try:
        addr = ipaddress.ip_address(cleaned)
    except ValueError:
        return True

    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped

    if isinstance(addr, ipaddress.IPv4Address):
        if any(addr in net for net in _BLOCKED_V4_NETWORKS):
            return True
    else:
        if any(addr in net for net in _BLOCKED_V6_NETWORKS):
            return True

    return (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
        or not addr.is_global
    )


def _is_obfuscated_ip_host(hostname: str) -> bool:
    """Reject decimal, octal, or hex IPv4 literal obfuscations such as 2130706433 or 0x7f000001."""
    stripped = hostname.strip("[]")
    try:
        ipaddress.ip_address(stripped)
        return True
    except ValueError:
        pass

    parts = stripped.split(".")
    if 1 <= len(parts) <= 4 and all(p != "" for p in parts):
        numeric_like = True
        has_non_decimal = False
        for part in parts:
            if part.startswith(("0x", "0X")):
                try:
                    int(part, 16)
                    has_non_decimal = True
                    continue
                except ValueError:
                    numeric_like = False
                    break
            if part.isdigit():
                if len(part) > 1 and part.startswith("0"):
                    has_non_decimal = True
                continue
            numeric_like = False
            break
        if numeric_like and (has_non_decimal or len(parts) < 4):
            return True
    return False


def _is_fake_ip_proxy_address(ip_text: str) -> bool:
    """Return True if ip_text is in RFC 2544 (198.18.0.0/15) used by local desktop TUN proxies."""
    try:
        addr = ipaddress.ip_address(ip_text.split("%", 1)[0].strip())
    except ValueError:
        return False
    return isinstance(addr, ipaddress.IPv4Address) and addr in _FAKE_IP_PROXY_NET


def _has_local_system_proxy() -> bool:
    """Detect whether an OS/env proxy is configured outside Apify Cloud."""
    if os.environ.get("APIFY_IS_AT_HOME"):
        return False
    proxies = urllib.request.getproxies()
    return bool(proxies.get("https") or proxies.get("HTTPS") or proxies.get("http") or proxies.get("HTTP"))


def _default_dns_resolver(hostname: str, port: int) -> Iterable[str]:
    infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    return [info[4][0] for info in infos if info and info[4]]


def validate_public_url(
    url: str,
    allowed_hosts: Optional[FrozenSet[str]] = None,
    allow_http: bool = False,
    resolve_dns: bool = True,
    dns_resolver: Callable[[str, int], Iterable[str]] = _default_dns_resolver,
    allow_fake_ip_for_proxy: bool = False,
) -> str:
    """Strictly validate that a URL uses an allowed scheme, safe public host, standard port, and public DNS IPs."""
    if not isinstance(url, str) or not url.strip():
        raise SSRFBlockedError("Empty URL is not allowed.")

    cleaned = url.strip()
    if any(ch.isspace() or ord(ch) < 32 for ch in cleaned):
        raise SSRFBlockedError("URL must not contain control or whitespace characters.")

    parsed = urllib.parse.urlparse(cleaned)
    scheme = (parsed.scheme or "").lower()
    allowed_schemes = ("https", "http") if allow_http else ("https",)
    if scheme not in allowed_schemes:
        raise SSRFBlockedError(
            f"Unsupported URL scheme '{scheme or 'none'}'; permitted: {', '.join(allowed_schemes)}."
        )

    if parsed.username is not None or parsed.password is not None:
        raise SSRFBlockedError("Embedded URL credentials are not permitted.")

    hostname = (parsed.hostname or "").strip().lower().rstrip(".")
    if not hostname:
        raise SSRFBlockedError("URL must contain a valid hostname.")

    if hostname in BLOCKED_HOSTNAMES or any(
        hostname.endswith(suffix) for suffix in BLOCKED_HOSTNAME_SUFFIXES
    ):
        raise SSRFBlockedError(f"Blocked internal or reserved hostname: '{hostname}'.")

    if _is_obfuscated_ip_host(hostname):
        raise SSRFBlockedError(f"Direct or obfuscated IP literal access is blocked: '{hostname}'.")

    if "." not in hostname:
        raise SSRFBlockedError(f"Single-label internal hostnames are blocked: '{hostname}'.")

    try:
        port = parsed.port if parsed.port is not None else (443 if scheme == "https" else 80)
    except ValueError as exc:
        raise SSRFBlockedError(f"Invalid port in URL: {cleaned}") from exc

    expected_port = 443 if scheme == "https" else 80
    if port != expected_port:
        raise SSRFBlockedError(
            f"Non-standard port {port} is blocked for scheme '{scheme}' (expected {expected_port})."
        )

    if allowed_hosts is not None and hostname not in allowed_hosts:
        raise SSRFBlockedError(
            f"Host '{hostname}' is not in the allowlisted official API hosts."
        )

    if resolve_dns:
        try:
            resolved_ips = list(dns_resolver(hostname, port))
        except OSError as exc:
            raise FetchError(f"DNS resolution failed for {hostname}: {exc}") from exc
        if not resolved_ips:
            raise SSRFBlockedError(f"DNS returned no addresses for '{hostname}'.")
        for ip_text in resolved_ips:
            if _is_non_public_ip(ip_text):
                if allow_fake_ip_for_proxy and _is_fake_ip_proxy_address(ip_text):
                    continue
                raise SSRFBlockedError(
                    f"Resolved non-public/SSRF IP address '{ip_text}' for host '{hostname}'."
                )

    return cleaned


class _SsrfRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Validate every HTTP redirect destination against SSRF rules before following."""

    def __init__(
        self,
        allowed_hosts: Optional[FrozenSet[str]],
        allow_http: bool,
        dns_resolver: Callable[[str, int], Iterable[str]],
        allow_fake_ip_for_proxy: bool = False,
    ) -> None:
        super().__init__()
        self._allowed_hosts = allowed_hosts
        self._allow_http = allow_http
        self._dns_resolver = dns_resolver
        self._allow_fake_ip_for_proxy = allow_fake_ip_for_proxy

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> Optional[urllib.request.Request]:
        target = urllib.parse.urljoin(req.full_url, newurl)
        validate_public_url(
            target,
            allowed_hosts=self._allowed_hosts,
            allow_http=self._allow_http,
            resolve_dns=True,
            dns_resolver=self._dns_resolver,
            allow_fake_ip_for_proxy=self._allow_fake_ip_for_proxy,
        )
        return super().redirect_request(req, fp, code, msg, headers, target)


def _decode_bounded_response(raw_bytes: bytes, content_encoding: str, max_bytes: int) -> bytes:
    """Safely decompress gzip/deflate payloads while enforcing a strict memory ceiling."""
    encoding = (content_encoding or "").strip().lower()
    if not raw_bytes or encoding in ("", "identity"):
        return raw_bytes

    if encoding == "gzip":
        try:
            decomp = zlib.decompressobj(16 + zlib.MAX_WBITS)
            data = decomp.decompress(raw_bytes, max_bytes + 1)
            if len(data) > max_bytes or decomp.unconsumed_tail:
                raise FetchError(f"Decompressed gzip payload exceeded {max_bytes} bytes.")
            tail = decomp.flush(max_bytes - len(data) + 1)
            combined = data + tail
            if len(combined) > max_bytes:
                raise FetchError(f"Decompressed gzip payload exceeded {max_bytes} bytes.")
            return combined
        except zlib.error:
            try:
                data = gzip.decompress(raw_bytes)
                if len(data) > max_bytes:
                    raise FetchError(f"Decompressed gzip payload exceeded {max_bytes} bytes.")
                return data
            except OSError as exc:
                raise FetchError(f"Invalid gzip response stream: {exc}") from exc

    if encoding == "deflate":
        for wbits in (zlib.MAX_WBITS, -zlib.MAX_WBITS):
            try:
                decomp = zlib.decompressobj(wbits)
                data = decomp.decompress(raw_bytes, max_bytes + 1)
                if len(data) > max_bytes or decomp.unconsumed_tail:
                    raise FetchError(f"Decompressed deflate payload exceeded {max_bytes} bytes.")
                combined = data + decomp.flush(max_bytes - len(data) + 1)
                if len(combined) > max_bytes:
                    raise FetchError(f"Decompressed deflate payload exceeded {max_bytes} bytes.")
                return combined
            except zlib.error:
                continue

    return raw_bytes


class SafeHttpFetcher:
    """Retry-capable, SSRF-protected JSON & XML HTTP client for iTunes API and public RSS feeds."""

    def __init__(
        self,
        timeout_seconds: float = 15.0,
        max_retries: int = 2,
        backoff_seconds: float = 0.75,
        max_response_bytes: int = MAX_RESPONSE_BYTES,
        itunes_allowed_hosts: FrozenSet[str] = ALLOWED_ITUNES_HOSTS,
        allow_http_feeds: bool = True,
        user_agent: str = DEFAULT_USER_AGENT,
        dns_resolver: Callable[[str, int], Iterable[str]] = _default_dns_resolver,
        sleep_fn: Callable[[float], None] = time.sleep,
        opener_factory: Optional[Callable[[], urllib.request.OpenerDirector]] = None,
    ) -> None:
        self.timeout_seconds = max(1.0, float(timeout_seconds))
        self.max_retries = max(0, int(max_retries))
        self.backoff_seconds = max(0.0, float(backoff_seconds))
        self.max_response_bytes = max(1024, int(max_response_bytes))
        self.itunes_allowed_hosts = itunes_allowed_hosts
        self.allow_http_feeds = bool(allow_http_feeds)
        self.user_agent = user_agent
        self._dns_resolver = dns_resolver
        self._sleep = sleep_fn
        self._opener_factory = opener_factory
        self._allow_fake_ip_for_proxy = (
            dns_resolver is _default_dns_resolver
            and opener_factory is None
            and _has_local_system_proxy()
        )

    def _build_opener(
        self,
        allowed_hosts: Optional[FrozenSet[str]],
        allow_http: bool,
    ) -> urllib.request.OpenerDirector:
        if self._opener_factory is not None:
            return self._opener_factory()
        redirect_handler = _SsrfRedirectHandler(
            allowed_hosts=allowed_hosts,
            allow_http=allow_http,
            dns_resolver=self._dns_resolver,
            allow_fake_ip_for_proxy=self._allow_fake_ip_for_proxy,
        )
        return urllib.request.build_opener(redirect_handler)

    def _fetch_bytes(
        self,
        url: str,
        accept_header: str,
        allowed_hosts: Optional[FrozenSet[str]],
        allow_http: bool,
    ) -> Tuple[str, bytes]:
        safe_url = validate_public_url(
            url,
            allowed_hosts=allowed_hosts,
            allow_http=allow_http,
            resolve_dns=True,
            dns_resolver=self._dns_resolver,
            allow_fake_ip_for_proxy=self._allow_fake_ip_for_proxy,
        )
        opener = self._build_opener(allowed_hosts=allowed_hosts, allow_http=allow_http)
        last_error: Optional[Exception] = None

        for attempt in range(self.max_retries + 1):
            req = urllib.request.Request(
                safe_url,
                headers={
                    "Accept": accept_header,
                    "Accept-Encoding": "gzip, deflate",
                    "User-Agent": self.user_agent,
                },
                method="GET",
            )
            try:
                with opener.open(req, timeout=self.timeout_seconds) as resp:
                    final_url = resp.geturl() or safe_url
                    validate_public_url(
                        final_url,
                        allowed_hosts=allowed_hosts,
                        allow_http=allow_http,
                        resolve_dns=True,
                        dns_resolver=self._dns_resolver,
                        allow_fake_ip_for_proxy=self._allow_fake_ip_for_proxy,
                    )
                    body = resp.read(self.max_response_bytes + 1)
                    if len(body) > self.max_response_bytes:
                        raise FetchError(
                            f"Response from {safe_url} exceeded {self.max_response_bytes} bytes."
                        )
                    content_encoding = (
                        resp.headers.get("Content-Encoding", "")
                        if getattr(resp, "headers", None)
                        else ""
                    )
                    decoded = _decode_bounded_response(
                        body, content_encoding, self.max_response_bytes
                    )
                    return final_url, decoded
            except SSRFBlockedError:
                raise
            except FetchError:
                raise
            except urllib.error.HTTPError as exc:
                status = getattr(exc, "code", 0)
                if status in RETRYABLE_HTTP_STATUSES and attempt < self.max_retries:
                    retry_after = self._parse_retry_after(exc.headers)
                    delay = (
                        retry_after
                        if retry_after is not None
                        else self.backoff_seconds * (2**attempt)
                    )
                    self._sleep(min(delay, 5.0))
                    last_error = exc
                    continue
                raise FetchError(
                    f"HTTP {status} from {safe_url}: {exc.reason}"
                ) from exc
            except (urllib.error.URLError, TimeoutError, socket.timeout, OSError) as exc:
                if attempt < self.max_retries:
                    self._sleep(min(self.backoff_seconds * (2**attempt), 5.0))
                    last_error = exc
                    continue
                raise FetchError(f"Network error calling {safe_url}: {exc}") from exc

        raise FetchError(f"Failed fetching {safe_url}: {last_error}")

    def get_json(self, url: str) -> Union[Dict[str, Any], Any]:
        """Fetch and decode JSON from an allowlisted HTTPS Apple iTunes Search endpoint."""
        final_url, body = self._fetch_bytes(
            url,
            accept_header="application/json",
            allowed_hosts=self.itunes_allowed_hosts,
            allow_http=False,
        )
        text = body.decode("utf-8", errors="replace")
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise FetchError(f"Invalid JSON payload from {final_url}: {exc}") from exc

    def get_xml_text(self, url: str) -> Tuple[str, str]:
        """Fetch a public RSS 2.0 / Atom XML feed with full SSRF validation and return (final_url, xml_text)."""
        final_url, body = self._fetch_bytes(
            url,
            accept_header="application/rss+xml, application/atom+xml, application/xml, text/xml;q=0.9, */*;q=0.5",
            allowed_hosts=None,
            allow_http=self.allow_http_feeds,
        )
        return final_url, body.decode("utf-8", errors="replace")

    @staticmethod
    def _parse_retry_after(headers: Any) -> Optional[float]:
        if not headers:
            return None
        raw = headers.get("Retry-After")
        if raw is None:
            return None
        try:
            value = float(str(raw).strip())
            if value >= 0:
                return value
        except ValueError:
            return None
        return None
