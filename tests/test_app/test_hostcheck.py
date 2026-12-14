import pytest

from app.hostcheck import is_allowed_host, same_origin


@pytest.mark.parametrize("host", [
    "localhost", "LOCALHOST:8765", "127.0.0.1:8765", "100.101.102.103", "100.64.0.0",
    "100.127.255.254:8765", "laptop.tail1234.ts.net", "laptop.tail1234.ts.net:8765", "[::1]:8765",
])
def test_allowed(host):
    assert is_allowed_host(host)


@pytest.mark.parametrize("host", [
    "evil.example", "100.64.0.1.evil.example", "8.8.8.8", "100.128.0.1", "100.63.255.255",
    "10.0.0.5", "192.168.1.5", "tailscale.net", "evilts.net", "ts.net", "", "[2001:db8::1]:8765",
    "thinkpad",
])
def test_rejected(host):
    assert not is_allowed_host(host)


def test_extra_names_case_insensitive():
    assert is_allowed_host("ThinkPad:8765", extra=["thinkpad"])
    assert not is_allowed_host("other", extra=["thinkpad"])
    assert not is_allowed_host("thinkpad.evil.example", extra=["thinkpad"])


def test_same_origin():
    assert same_origin("http://laptop:8765", "laptop:8765")
    assert same_origin("https://Laptop:8765", "laptop:8765")
    assert not same_origin("http://laptop:9999", "laptop:8765")
    assert not same_origin("https://evil.example", "laptop:8765")
    assert not same_origin("null", "laptop:8765")
    assert not same_origin("", "laptop:8765")


@pytest.mark.parametrize("host", ["[::1]evil.example", "localhost:abc", "localhost:", "localhost:99999999", "[::1]:", "100.64.0.1:x"])
def test_malformed_host_or_port_rejected(host):
    assert not is_allowed_host(host)
