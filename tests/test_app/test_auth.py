import pytest

from app import auth


def test_hash_is_not_plaintext_and_salted():
    h1, h2 = auth.hash_password("correct horse"), auth.hash_password("correct horse")
    assert "correct horse" not in h1 and h1 != h2 and h1.startswith("scrypt$")


def test_verify_password_cases():
    h = auth.hash_password("correct horse")
    assert auth.verify_password("correct horse", h)
    assert not auth.verify_password("wrong", h)
    assert not auth.verify_password("", h)
    assert not auth.verify_password("x" * 100000, h)
    for bad in ("", "nonsense", "scrypt$zz$zz", "scrypt$00"):
        assert not auth.verify_password("correct horse", bad)


def test_token_valid_expired_tampered_and_foreign_key():
    key = b"k" * 32
    tok = auth.make_token(key, expires_at=1000.0)
    assert auth.verify_token(key, tok, now=999.0)
    assert not auth.verify_token(key, tok, now=1001.0)
    assert not auth.verify_token(b"other" * 8, tok, now=999.0)
    exp, sig = tok.split(".")
    assert not auth.verify_token(key, f"9999999.{sig}", now=999.0)
    assert not auth.verify_token(key, tok + "0", now=999.0)
    for bad in ("", "abc", ".", "1.2.3", "x.y"):
        assert not auth.verify_token(key, bad, now=999.0)


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def test_throttle_blocks_counts_down_and_recovers():
    clock = Clock()
    th = auth.LoginThrottle(max_failures=5, window_seconds=900, clock=clock)
    for _ in range(4):
        th.record_failure("1.2.3.4")
    assert th.blocked_for("1.2.3.4") == 0
    th.record_failure("1.2.3.4")
    assert th.blocked_for("1.2.3.4") == 900
    clock.t += 300
    assert th.blocked_for("1.2.3.4") == 600
    assert th.blocked_for("5.6.7.8") == 0  # other address unaffected
    clock.t += 601
    assert th.blocked_for("1.2.3.4") == 0


def test_throttle_reset_clears():
    th = auth.LoginThrottle(clock=Clock())
    for _ in range(5):
        th.record_failure("a")
    th.reset("a")
    assert th.blocked_for("a") == 0


def test_throttle_forgets_stale_clients():
    clock = Clock()
    th = auth.LoginThrottle(clock=clock)
    th.record_failure("old-client")
    for _ in range(5):
        th.record_failure("locked-client")
    clock.t += 5000
    th.record_failure("new-client")
    assert "old-client" not in th._failures and "locked-client" not in th._until
