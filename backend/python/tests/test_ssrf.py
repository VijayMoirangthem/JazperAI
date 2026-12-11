"""A4: the SSRF guard blocks private/internal targets, normalises odd IP forms, checks redirects, pins the IP."""
import socket

import pytest

from core import ssrf
from core.ssrf import SSRFError


def _resolver(mapping):
    def fake(host, port, *a, **kw):
        ips = mapping.get(host)
        if ips is None:
            raise socket.gaierror("nope")
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port)) for ip in ips]
    return fake


@pytest.fixture
def dns(monkeypatch):
    table = {"example.com": ["93.184.216.34"], "mixed.example": ["93.184.216.34", "10.0.0.5"], "evil.example": ["127.0.0.1"]}
    monkeypatch.setattr(ssrf.socket, "getaddrinfo", _resolver(table))
    return table


@pytest.mark.parametrize("url", [
    "http://127.0.0.1/", "http://localhost/admin", "http://LOCALHOST./", "http://10.1.2.3/", "http://192.168.1.1/", "http://172.20.0.1/",
    "http://169.254.169.254/latest/meta-data", "http://metadata.google.internal/", "http://100.100.100.200/", "http://100.64.1.2/",
    "http://[::1]/", "http://[fd00::1]/", "http://[fe80::1]/", "http://[::ffff:127.0.0.1]/", "http://0.0.0.0/",
    "http://2130706433/", "http://0x7f.0.0.1/", "http://0177.0.0.1/", "http://127.1/",
    "http://printer.local/", "http://nas.internal/", "http://user:pw@example.com/", "file:///etc/passwd", "gopher://example.com/",
    "ftp://example.com/", "http:///nohost", "http://evil.example/", "http://mixed.example/", "http://does-not-resolve.example/",
])
def test_blocked(dns, url):
    with pytest.raises(SSRFError):
        ssrf.check_url(url)


def test_public_is_allowed_and_ip_is_returned(dns):
    host, ip, port = ssrf.resolve_public("https://example.com/path")
    assert (host, ip, port) == ("example.com", "93.184.216.34", 443)
    ssrf.check_url("http://93.184.216.34/")


def test_https_only_mode(dns):
    with pytest.raises(SSRFError):
        ssrf.check_url("http://example.com/", https_only=True)
    ssrf.check_url("https://example.com/", https_only=True)


def test_ssrf_error_is_a_permission_error():
    assert issubclass(SSRFError, PermissionError)


def test_allow_list_is_explicit_and_logged(dns, monkeypatch, caplog):
    monkeypatch.setenv("SSRF_ALLOW_HOSTS", "nas.internal")
    monkeypatch.setattr(ssrf.socket, "getaddrinfo", _resolver({"nas.internal": ["192.168.1.9"]}))
    with caplog.at_level("WARNING", logger="jasper.ssrf"):
        assert ssrf.resolve_public("http://nas.internal/")[1] == "192.168.1.9"
    assert "allow-list used" in caplog.text


class _Resp:
    def __init__(self, status=200, headers=None, body=b"hello"):
        self.status_code, self.headers, self._body = status, headers or {}, body
        self.is_redirect = status in (301, 302, 303, 307, 308)

    def iter_content(self, n):
        yield self._body

    def close(self):
        pass


def test_safe_get_follows_public_redirect_and_pins(dns, monkeypatch):
    dns["cdn.example"] = ["93.184.216.35"]
    seen = []

    def fake_get(url, **kw):
        seen.append((url, dict(ssrf._local.pins)))
        assert kw["allow_redirects"] is False
        return _Resp(302, {"location": "https://cdn.example/x"}) if "example.com" in url else _Resp(200, {}, b"ok")

    import requests
    monkeypatch.setattr(requests, "get", fake_get)
    r = ssrf.safe_get("https://example.com/")
    assert r.text == "ok" and r.url == "https://cdn.example/x"
    assert seen[0][1] == {"example.com": "93.184.216.34"} and seen[1][1] == {"cdn.example": "93.184.216.35"}
    assert ssrf._local.pins is None


def test_safe_get_blocks_redirect_to_private_address(dns, monkeypatch):
    import requests
    calls = []

    def fake_get(url, **kw):
        calls.append(url)
        return _Resp(302, {"location": "http://169.254.169.254/latest/meta-data"})

    monkeypatch.setattr(requests, "get", fake_get)
    with pytest.raises(SSRFError):
        ssrf.safe_get("https://example.com/")
    assert calls == ["https://example.com/"], "the private hop must never be requested"


def test_safe_get_limits_redirects_and_size(dns, monkeypatch):
    import requests
    monkeypatch.setattr(requests, "get", lambda url, **kw: _Resp(302, {"location": "https://example.com/again"}))
    with pytest.raises(SSRFError, match="too many"):
        ssrf.safe_get("https://example.com/")
    monkeypatch.setattr(requests, "get", lambda url, **kw: _Resp(200, {}, b"x" * 5000))
    assert len(ssrf.safe_get("https://example.com/", max_bytes=100).content) == 100


def test_pinned_connection_uses_checked_ip():
    """The socket goes to the IP we validated, whatever the name would resolve to now (DNS rebinding)."""
    import urllib3.util.connection as uc
    ssrf._install_pin_hook()
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]
    ssrf._local.pins = {"never-resolves.invalid": "127.0.0.1"}
    try:
        c = uc.create_connection(("never-resolves.invalid", port), 2)  # would raise gaierror without the pin
        c.close()
    finally:
        ssrf._local.pins = None
        srv.close()
    with pytest.raises(OSError):  # without a pin the name is not used as-is
        uc.create_connection(("never-resolves.invalid", port), 2)


@pytest.mark.parametrize("path", ["agents/roster/phantom_agent.py", "core/services/knowledge_service.py", "core/files/service.py"])
def test_every_url_fetcher_uses_the_guard(path):
    from pathlib import Path
    src = (Path(__file__).resolve().parents[1] / path).read_text(encoding="utf-8")
    assert "ssrf." in src
    assert "requests.get(url" not in src
