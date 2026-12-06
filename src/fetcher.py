"""SSRF-hardened HTTPS client for official open R&D APIs."""

from __future__ import annotations

from dataclasses import dataclass
import ipaddress
import socket
import ssl
import time
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_USER_AGENT = (
    "GlobalRDTopicRadar/1.0 (+https://apify.com/store; official-open-api-client)"
)

ALLOWED_PUBLIC_HOSTS: Tuple[str, ...] = (
    "export.arxiv.org",
    "arxiv.org",
    "api.github.com",
    "api.openalex.org",
)

BLOCKED_HOSTNAMES: Tuple[str, ...] = (
    "localhost",
    "localhost.localdomain",
    "ip6-localhost",
    "ip6-loopback",
    "metadata.google.internal",
    "metadata.goog",
    "metadata",
    "instance-data",
    "169.254.169.254",
    "100.100.100.200",
    "fd00:ec2::254",
)

BLOCKED_HOSTNAME_SUFFIXES: Tuple[str, ...] = (
    ".local",
    ".internal",
    ".localhost",
    ".lan",
    ".home.arpa",
)

BLOCKED_IP_NETWORKS = (
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("100.64.0.0/10"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.0.0.0/24"),
    ipaddress.ip_network("192.0.2.0/24"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("198.18.0.0/15"),
    ipaddress.ip_network("198.51.100.0/24"),
    ipaddress.ip_network("203.0.113.0/24"),
    ipaddress.ip_network("224.0.0.0/4"),
    ipaddress.ip_network("240.0.0.0/4"),
    ipaddress.ip_network("::/128"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
    ipaddress.ip_network("ff00::/8"),
    ipaddress.ip_network("2001:db8::/32"),
)

RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})


class SSRFProtectionError(ValueError):
    """Raised when a URL fails HTTPS-only or public-network SSRF validation."""


class FetchError(RuntimeError):
    """Raised when an official upstream API request fails after retries."""

    def __init__(self, message: str, status_code: Optional[int] = None) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass
class FetchResponse:
    """Normalized HTTP response payload."""

    url: str
    status_code: int
    headers: Dict[str, str]
    body_text: str


def _ensure_public_ip(raw_ip: str) -> None:
    """Verify an IP literal is a globally routable public address."""
    cleaned = raw_ip.split("%", 1)[0].strip()
    try:
        ip_obj = ipaddress.ip_address(cleaned)
    except ValueError as exc:
        raise SSRFProtectionError(f"Invalid IP address resolved: {raw_ip!r}") from exc

    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        _ensure_public_ip(str(ip_obj.ipv4_mapped))

    if (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
        or not ip_obj.is_global
    ):
        raise SSRFProtectionError(
            f"Blocked non-public IP address for SSRF protection: {ip_obj}"
        )

    for network in BLOCKED_IP_NETWORKS:
        if ip_obj.version == network.version and ip_obj in network:
            raise SSRFProtectionError(
                f"Blocked IP address {ip_obj} in restricted range {network}"
            )


def _default_dns_resolver(hostname: str, port: int) -> List[str]:
    infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    ips: List[str] = []
    for entry in infos:
        sockaddr = entry[4]
        if sockaddr and sockaddr[0] not in ips:
            ips.append(str(sockaddr[0]))
    return ips


def validate_public_https_url(
    url: str,
    allowed_hosts: Optional[Sequence[str]] = ALLOWED_PUBLIC_HOSTS,
    resolver: Optional[Callable[[str, int], Iterable[str]]] = None,
) -> str:
    """Validate that URL is HTTPS, public, non-metadata, and resolves to public IPs."""
    if not url or not isinstance(url, str):
        raise SSRFProtectionError("URL must be a non-empty string")

    parsed = urllib.parse.urlsplit(url.strip())
    if parsed.scheme.lower() != "https":
        raise SSRFProtectionError(
            f"Only HTTPS URLs are permitted (got scheme {parsed.scheme!r})"
        )
    if parsed.username or parsed.password:
        raise SSRFProtectionError("Embedded credentials in URL are not permitted")

    hostname = (parsed.hostname or "").strip().lower().rstrip(".")
    if not hostname:
        raise SSRFProtectionError("URL must contain a valid hostname")

    if parsed.port not in (None, 443):
        raise SSRFProtectionError(
            f"Only standard HTTPS port 443 is permitted (got {parsed.port})"
        )

    if hostname in BLOCKED_HOSTNAMES or any(
        hostname.endswith(suffix) for suffix in BLOCKED_HOSTNAME_SUFFIXES
    ):
        raise SSRFProtectionError(f"Blocked internal or metadata hostname: {hostname}")

    # Reject raw IP literals unconditionally for API endpoints, and verify private ranges
    try:
        ipaddress.ip_address(hostname)
    except ValueError:
        is_ip_literal = False
    else:
        is_ip_literal = True

    if is_ip_literal:
        _ensure_public_ip(hostname)
        raise SSRFProtectionError(
            f"Direct IP literal URLs are not permitted for official API access: {hostname}"
        )

    if allowed_hosts is not None:
        normalized_allowlist = {host.strip().lower().rstrip(".") for host in allowed_hosts}
        if hostname not in normalized_allowlist:
            raise SSRFProtectionError(
                f"Hostname {hostname!r} is outside allowed public API domains"
            )

    dns_fn = resolver or _default_dns_resolver
    try:
        resolved_ips = list(dns_fn(hostname, 443))
    except socket.gaierror as exc:
        raise FetchError(f"DNS resolution failed for {hostname}: {exc}") from exc
    except SSRFProtectionError:
        raise
    except Exception as exc:
        raise FetchError(f"DNS lookup error for {hostname}: {exc}") from exc

    if not resolved_ips:
        raise SSRFProtectionError(f"DNS lookup returned no addresses for {hostname}")

    for ip_str in resolved_ips:
        _ensure_public_ip(ip_str)

    return url.strip()


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Re-validate every HTTP redirect target against SSRF and HTTPS-only policies."""

    def __init__(
        self,
        allowed_hosts: Optional[Sequence[str]],
        resolver: Optional[Callable[[str, int], Iterable[str]]],
    ) -> None:
        super().__init__()
        self._allowed_hosts = allowed_hosts
        self._resolver = resolver

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> Optional[urllib.request.Request]:
        validate_public_https_url(
            newurl,
            allowed_hosts=self._allowed_hosts,
            resolver=self._resolver,
        )
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class SafeHttpClient:
    """Zero-dependency HTTPS client with SSRF validation and exponential backoff."""

    def __init__(
        self,
        timeout_sec: int = 20,
        max_retries: int = 3,
        backoff_base_sec: float = 0.6,
        max_response_bytes: int = 5 * 1024 * 1024,
        user_agent: str = DEFAULT_USER_AGENT,
        allowed_hosts: Optional[Sequence[str]] = ALLOWED_PUBLIC_HOSTS,
        resolver: Optional[Callable[[str, int], Iterable[str]]] = None,
        opener: Optional[Any] = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.timeout_sec = max(1, int(timeout_sec))
        self.max_retries = max(0, int(max_retries))
        self.backoff_base_sec = max(0.0, float(backoff_base_sec))
        self.max_response_bytes = max(1024, int(max_response_bytes))
        self.user_agent = user_agent
        self.allowed_hosts = tuple(allowed_hosts) if allowed_hosts is not None else None
        self._resolver = resolver
        self._sleep = sleep_fn
        if opener is not None:
            self._opener = opener
        else:
            ssl_ctx = ssl.create_default_context()
            self._opener = urllib.request.build_opener(
                urllib.request.HTTPSHandler(context=ssl_ctx),
                _SafeRedirectHandler(self.allowed_hosts, self._resolver),
            )

    def _compute_retry_delay(
        self, attempt: int, retry_after_header: Optional[str] = None
    ) -> float:
        if retry_after_header:
            try:
                parsed = float(retry_after_header.strip())
                if parsed >= 0:
                    return min(parsed, 15.0)
            except ValueError:
                pass
        return min(self.backoff_base_sec * (2 ** attempt), 15.0)

    def get_text(
        self,
        url: str,
        headers: Optional[Dict[str, str]] = None,
    ) -> FetchResponse:
        """Perform a validated HTTPS GET request with retries on transient errors."""
        safe_url = validate_public_https_url(
            url,
            allowed_hosts=self.allowed_hosts,
            resolver=self._resolver,
        )

        req_headers = {
            "User-Agent": self.user_agent,
            "Accept-Encoding": "identity",
        }
        if headers:
            req_headers.update(headers)

        last_error: Optional[Exception] = None
        for attempt in range(self.max_retries + 1):
            request = urllib.request.Request(safe_url, headers=req_headers, method="GET")
            try:
                with self._opener.open(request, timeout=self.timeout_sec) as response:
                    status = int(getattr(response, "status", response.getcode()))
                    raw_headers = {
                        k.lower(): v for k, v in dict(response.headers.items()).items()
                    }
                    raw_bytes = response.read(self.max_response_bytes + 1)
                    if len(raw_bytes) > self.max_response_bytes:
                        raise FetchError(
                            f"Response exceeded maximum size limit ({self.max_response_bytes} bytes)"
                        )
                    charset = "utf-8"
                    content_type = raw_headers.get("content-type", "")
                    if "charset=" in content_type.lower():
                        charset = (
                            content_type.lower()
                            .split("charset=", 1)[1]
                            .split(";", 1)[0]
                            .strip()
                            or "utf-8"
                        )
                    body_text = raw_bytes.decode(charset, errors="replace")
                    final_url = str(getattr(response, "geturl", lambda: safe_url)())
                    return FetchResponse(
                        url=final_url,
                        status_code=status,
                        headers=raw_headers,
                        body_text=body_text,
                    )
            except SSRFProtectionError:
                raise
            except urllib.error.HTTPError as exc:
                status = int(exc.code)
                retry_after = exc.headers.get("Retry-After") if exc.headers else None
                last_error = FetchError(
                    f"HTTP {status} from {safe_url}: {exc.reason}",
                    status_code=status,
                )
                if status in RETRYABLE_STATUS_CODES and attempt < self.max_retries:
                    self._sleep(self._compute_retry_delay(attempt, retry_after))
                    continue
                raise last_error from exc
            except (urllib.error.URLError, TimeoutError, socket.timeout, OSError) as exc:
                last_error = FetchError(f"Network error fetching {safe_url}: {exc}")
                if attempt < self.max_retries:
                    self._sleep(self._compute_retry_delay(attempt))
                    continue
                raise last_error from exc

        raise last_error or FetchError(f"Failed to fetch {safe_url}")
