"""Shared-password login: password hashing, signed session tokens, brute-force throttle."""
from __future__ import annotations

import hashlib
import hmac
import math
import os
import time
from typing import Callable

_SCRYPT = dict(n=2 ** 14, r=8, p=1, dklen=32)
MAX_PASSWORD_LENGTH = 1024


def _scrypt(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, **_SCRYPT)


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    return f"scrypt${salt.hex()}${_scrypt(password, salt).hex()}"


def verify_password(password: str, stored: str) -> bool:
    if not password or len(password) > MAX_PASSWORD_LENGTH:
        return False
    try:
        scheme, salt_hex, hash_hex = stored.split("$")
        if scheme != "scrypt":
            return False
        expected = bytes.fromhex(hash_hex)
        actual = _scrypt(password, bytes.fromhex(salt_hex))
    except (ValueError, AttributeError):
        return False
    return hmac.compare_digest(actual, expected)


def _sign(key: bytes, expires: int) -> str:
    return hmac.new(key, str(expires).encode("ascii"), hashlib.sha256).hexdigest()


def make_token(key: bytes, expires_at: float) -> str:
    expires = int(expires_at)
    return f"{expires}.{_sign(key, expires)}"


def verify_token(key: bytes, token: str, now: float | None = None) -> bool:
    parts = (token or "").split(".")
    if len(parts) != 2:
        return False
    try:
        expires = int(parts[0])
    except ValueError:
        return False
    if not hmac.compare_digest(parts[1], _sign(key, expires)):
        return False
    return (time.time() if now is None else now) < expires


class LoginThrottle:
    """Locks a client address out after too many wrong passwords."""

    def __init__(self, max_failures: int = 5, window_seconds: int = 900, clock: Callable[[], float] = time.time):
        self.max_failures = max_failures
        self.window = window_seconds
        self.clock = clock
        self._failures: dict[str, list[float]] = {}
        self._until: dict[str, float] = {}

    def blocked_for(self, client: str) -> int:
        until = self._until.get(client)
        if until is None:
            return 0
        remaining = until - self.clock()
        if remaining <= 0:
            del self._until[client]
            return 0
        return math.ceil(remaining)

    def record_failure(self, client: str) -> None:
        now = self.clock()
        for stale in [c for c, until in self._until.items() if until <= now]:
            del self._until[stale]
        for stale in [c for c, ts in self._failures.items() if not ts or now - ts[-1] >= self.window]:
            del self._failures[stale]
        recent = [t for t in self._failures.get(client, []) if now - t < self.window]
        recent.append(now)
        if len(recent) >= self.max_failures:
            self._until[client] = now + self.window
            recent = []
        self._failures[client] = recent

    def reset(self, client: str) -> None:
        self._failures.pop(client, None)
        self._until.pop(client, None)
