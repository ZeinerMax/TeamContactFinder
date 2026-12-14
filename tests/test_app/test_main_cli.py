import pytest

from app import __main__ as cli
from app.settings_store import SettingsStore


def test_defaults():
    a = cli.parse_args([])
    assert (a.command, a.host, a.port, a.allowed_host, a.no_browser) == ("run", "127.0.0.1", None, [], False)


def test_server_flags():
    a = cli.parse_args(["--host", "0.0.0.0", "--port", "8765", "--no-browser",
                        "--allowed-host", "a", "--allowed-host", "b"])
    assert (a.host, a.port, a.no_browser, a.allowed_host) == ("0.0.0.0", 8765, True, ["a", "b"])


def test_set_password_command():
    assert cli.parse_args(["set-password"]).command == "set-password"


def test_non_loopback_without_password_exits(tmp_path):
    store = SettingsStore(tmp_path / "s.json")
    with pytest.raises(SystemExit) as exc:
        cli.validate_bind("0.0.0.0", store)
    assert "set-password" in str(exc.value)


def test_bind_allowed_cases(tmp_path):
    store = SettingsStore(tmp_path / "s.json")
    for host in ("127.0.0.1", "localhost", "::1"):
        cli.validate_bind(host, store)  # never needs a password
    store.set_password("correct horse")
    cli.validate_bind("0.0.0.0", store)


def test_allowed_hosts_merge_flags_and_env():
    a = cli.parse_args(["--allowed-host", "thinkpad", "--allowed-host", "Laptop"])
    env = {"TCF_ALLOWED_HOSTS": "laptop, , other,thinkpad"}
    assert cli.allowed_hosts(a, env) == ["thinkpad", "laptop", "other"]
    assert cli.allowed_hosts(cli.parse_args([]), {}) == []


def test_main_ignores_proxy_headers(tmp_path, monkeypatch):
    # X-Forwarded-For must not be able to change the address the login throttle sees
    captured = {}
    monkeypatch.setattr(cli, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(cli, "create_app", lambda *a, **k: object())
    monkeypatch.setattr(cli.uvicorn, "run", lambda app, **kw: captured.update(kw))
    assert cli.main(["--no-browser", "--port", "8791"]) == 0
    assert captured["proxy_headers"] is False
