"""SSRF guard for code that fetches URLs chosen by a user, a model or a web page.

Address classification adapted from OpenJarvis (Apache-2.0) src/openjarvis/security/ssrf.py; the rest
(resolve-all, IP pinning, manual redirects, size/time caps, allow-list) is Jazper's. See docs/openjarvis-adoption/A4-ssrf-guard.md.

check_url(url)  -> raises SSRFError unless every address the host resolves to is public
safe_get(url)   -> requests.Response-like (status, headers, text/content) with the connection pinned to the checked IP
"""
from __future__ import annotations

import ipaddress
import logging
import os
import socket
import threading
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

log = logging.getLogger("jasper.ssrf")

MAX_REDIRECTS = 3
MAX_BYTES = 5 * 1024 * 1024

_BLOCKED_NAMES = frozenset({"localhost", "metadata.google.internal", "metadata.google.com", "metadata", "instance-data"})
_BLOCKED_SUFFIXES = (".local", ".localhost", ".internal", ".lan", ".home", ".corp", ".intranet")
_BLOCKED_NETS = [ipaddress.ip_network(n) for n in (
    "0.0.0.0/8", "10.0.0.0/8", "127.0.0.0/8", "169.254.0.0/16", "172.16.0.0/12", "192.168.0.0/16",
    "100.64.0.0/10",  # CGNAT; also Tailscale and Alibaba's metadata address
    "192.0.0.0/24", "198.18.0.0/15", "224.0.0.0/4", "240.0.0.0/4",
    "::/128", "::1/128", "64:ff9b:1::/48", "fc00::/7", "fe80::/10", "ff00::/8",
)]
_PUBLIC_EXCEPTIONS = frozenset(ipaddress.ip_address(x) for x in ("192.0.0.9", "192.0.0.10"))


class SSRFError(PermissionError):
    """The URL points somewhere the founder's PC must not be made to fetch."""


def _embedded_v4(a: ipaddress.IPv6Address):
    if a.ipv4_mapped is not None:
        return a.ipv4_mapped
    p = a.packed
    if p[:12] == bytes.fromhex("0064ff9b0000000000000000"):  # NAT64
        return ipaddress.IPv4Address(p[12:])
    if p[:2] == b"\x20\x02":  # 6to4
        return ipaddress.IPv4Address(p[2:6])
    if p[:12] == b"\x00" * 12 and a not in (ipaddress.IPv6Address("::"), ipaddress.IPv6Address("::1")):
        return ipaddress.IPv4Address(p[12:])
    return None


def is_blocked_ip(ip: str) -> bool:
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return True  # not an address we can reason about: block
    if isinstance(a, ipaddress.IPv6Address):
        e = _embedded_v4(a)
        if e is not None:
            a = e
    if a in _PUBLIC_EXCEPTIONS:
        return False
    return any(a in n for n in _BLOCKED_NETS)


def _allowed_hosts() -> set[str]:
    return {h.strip().lower() for h in os.getenv("SSRF_ALLOW_HOSTS", "").split(",") if h.strip()}


def _literal_ip(host: str):
    """Normalise decimal/hex/octal IPv4 forms (2130706433, 0x7f.1, 0177.0.0.1) the way a browser or libc would."""
    h = host.strip("[]")
    try:
        return str(ipaddress.ip_address(h))
    except ValueError:
        pass
    try:
        return socket.inet_ntoa(socket.inet_aton(h))  # inet_aton accepts the legacy short/hex/octal forms
    except OSError:
        return None


def resolve_public(url: str, https_only: bool = False) -> tuple[str, str, int]:
    """Validate the URL and return (host, pinned_ip, port). Raises SSRFError. Fails closed on any DNS problem."""
    parts = urlsplit(url)
    if parts.scheme not in (("https",) if https_only else ("http", "https")):
        raise SSRFError("only plain " + ("https" if https_only else "http/https") + " URLs are allowed")
    if parts.username or parts.password:
        raise SSRFError("credentials in the URL are not allowed")
    host = (parts.hostname or "").lower().rstrip(".")
    if not host:
        raise SSRFError("URL has no host")
    port = parts.port or (443 if parts.scheme == "https" else 80)
    if host in _allowed_hosts():
        log.warning("SSRF allow-list used for %s", host)
        ip = _literal_ip(host) or socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)[0][4][0]
        return host, ip, port
    if host in _BLOCKED_NAMES or host.endswith(_BLOCKED_SUFFIXES):
        raise SSRFError(f"host '{host}' is internal and blocked")
    lit = _literal_ip(host)
    if lit is not None:
        if is_blocked_ip(lit):
            raise SSRFError("private, loopback and link-local addresses are blocked")
        return host, lit, port
    try:
        ips = [row[4][0] for row in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]
    except OSError as e:
        raise SSRFError("could not resolve URL host") from e
    if not ips:
        raise SSRFError("could not resolve URL host")
    if any(is_blocked_ip(i) for i in ips):  # one private record is enough to refuse (rebinding mixes)
        raise SSRFError("private, loopback and link-local addresses are blocked")
    return host, ips[0], port


def check_url(url: str, https_only: bool = False) -> None:
    resolve_public(url, https_only)


# ---- IP pinning: connect to the address we checked, keep the hostname for TLS (SNI + certificate) ----
_local = threading.local()
_patched = False


def _install_pin_hook() -> None:
    global _patched
    if _patched:
        return
    import urllib3.util.connection as uc
    orig = uc.create_connection

    def create_connection(address, *a, **kw):
        pins = getattr(_local, "pins", None)
        host, port = address
        if pins and host in pins:
            address = (pins[host], port)
        return orig(address, *a, **kw)

    uc.create_connection = create_connection
    _patched = True


@dataclass
class Fetched:
    status: int
    headers: dict
    content: bytes
    url: str

    @property
    def text(self) -> str:
        return self.content.decode("utf-8", errors="replace")

    def raise_for_status(self) -> None:
        if self.status >= 400:
            raise RuntimeError(f"HTTP {self.status} for {self.url}")


def safe_get(url: str, headers: dict | None = None, timeout: float = 15, max_bytes: int = MAX_BYTES, https_only: bool = False) -> Fetched:
    """GET with the SSRF checks applied to the URL and every redirect hop; connection pinned to the checked IP."""
    import requests
    _install_pin_hook()
    cur = url
    for hop in range(MAX_REDIRECTS + 1):
        host, ip, _port = resolve_public(cur, https_only)
        _local.pins = {host: ip}
        try:
            resp = requests.get(cur, headers=headers, timeout=timeout, allow_redirects=False, stream=True)
            try:
                if resp.is_redirect or resp.status_code in (301, 302, 303, 307, 308):
                    loc = resp.headers.get("location")
                    if not loc:
                        raise SSRFError("redirect without a location")
                    cur = urljoin(cur, loc)
                    continue
                body = bytearray()
                for chunk in resp.iter_content(64 * 1024):
                    body += chunk
                    if len(body) > max_bytes:
                        break
                return Fetched(resp.status_code, dict(resp.headers), bytes(body[:max_bytes]), cur)
            finally:
                resp.close()
        finally:
            _local.pins = None
    raise SSRFError("too many redirects")
