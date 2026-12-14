"""Host-header and Origin checks (stops DNS rebinding and cross-site requests)."""
from __future__ import annotations

import ipaddress
from typing import Iterable
from urllib.parse import urlparse

_TAILSCALE_V4 = ipaddress.ip_network("100.64.0.0/10")
_TAILSCALE_V6 = ipaddress.ip_network("fd7a:115c:a1e0::/48")


def _valid_port(port: str) -> bool:
    return port.isdigit() and len(port) <= 5 and 1 <= int(port) <= 65535


def _hostname_of(host_header: str) -> str | None:
    h = (host_header or "").strip().lower()
    if not h:
        return None
    if h.startswith("["):  # bracketed IPv6, optionally followed by :port and nothing else
        end = h.find("]")
        if end < 0:
            return None
        rest = h[end + 1:]
        if rest and not (rest.startswith(":") and _valid_port(rest[1:])):
            return None
        return h[1:end]
    if h.count(":") > 1:
        return None
    if ":" in h:
        name, port = h.rsplit(":", 1)
        return name.rstrip(".") if _valid_port(port) else None
    return h.rstrip(".")


def is_allowed_host(host_header: str, extra: Iterable[str] = ()) -> bool:
    host = _hostname_of(host_header)
    if not host:
        return False
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None:
        if ip.is_loopback:
            return True
        return ip in (_TAILSCALE_V4 if ip.version == 4 else _TAILSCALE_V6)
    if host == "localhost":
        return True
    if host.endswith(".ts.net") and len(host) > len(".ts.net"):
        return True
    return host in {e.strip().lower().rstrip(".") for e in extra if e and e.strip()}


def same_origin(origin: str, host_header: str) -> bool:
    """True when the Origin header points at the same host:port the request was sent to."""
    if not origin or origin == "null" or not host_header:
        return False
    return urlparse(origin).netloc.lower() == host_header.strip().lower()
