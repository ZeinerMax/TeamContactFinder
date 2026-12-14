"""Start the app.

    python -m app                      local use: 127.0.0.1, opens the browser
    python -m app set-password         set or change the shared password
    python -m app --host 0.0.0.0 --port 8765 --no-browser --allowed-host <name>
                                       server mode (needs a password; see docs/deploy-windows-laptop.md)
"""
from __future__ import annotations

import argparse
import getpass
import ipaddress
import os
import socket
import sys
import threading
import webbrowser
from pathlib import Path
from typing import Iterable, Mapping

import uvicorn

from app.server import create_app
from app.settings_store import MIN_PASSWORD_LENGTH, SettingsStore

PROJECT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_DIR / "app_data"
LOCAL_HOST = "127.0.0.1"


def parse_args(argv: Iterable[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="python -m app", description="TeamContactFinder app")
    p.add_argument("command", nargs="?", choices=["run", "set-password"], default="run")
    p.add_argument("--host", default=LOCAL_HOST, help="address to listen on (default 127.0.0.1, this computer only)")
    p.add_argument("--port", type=int, default=None, help="port (default: first free port from 8765)")
    p.add_argument("--allowed-host", action="append", default=[], metavar="NAME",
                   help="extra host name the app answers to, e.g. the laptop's Tailscale name (repeatable)")
    p.add_argument("--no-browser", action="store_true", help="do not open the browser")
    return p.parse_args(None if argv is None else list(argv))


def is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def validate_bind(host: str, store: SettingsStore) -> None:
    if not is_loopback(host) and not store.has_password():
        raise SystemExit(
            f"Refusing to listen on {host} without a password: anyone who can reach this computer could use the app.\n"
            "Set one first:  venv\Scripts\python.exe -m app set-password"
        )


def allowed_hosts(args: argparse.Namespace, environ: Mapping[str, str]) -> list[str]:
    names = list(args.allowed_host) + environ.get("TCF_ALLOWED_HOSTS", "").split(",")
    out: list[str] = []
    for n in names:
        n = n.strip().lower()
        if n and n not in out:
            out.append(n)
    return out


def free_port(start: int = 8765, end: int = 8775) -> int:
    for port in range(start, end + 1):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex((LOCAL_HOST, port)) != 0:
                return port
    raise SystemExit(f"No free port between {start} and {end}. Is the app already open?")


def set_password_interactive(store: SettingsStore) -> int:
    first = getpass.getpass(f"New shared password (at least {MIN_PASSWORD_LENGTH} characters): ")
    if getpass.getpass("Type it again: ") != first:
        print("The two entries do not match. Nothing was changed.")
        return 1
    try:
        store.set_password(first)
    except ValueError as exc:
        print(f"{exc} Nothing was changed.")
        return 1
    print("Password saved. Everyone who was logged in has to log in again.")
    return 0


def main(argv: Iterable[str] | None = None) -> int:
    args = parse_args(argv)
    store = SettingsStore(DATA_DIR / "settings.json")
    if args.command == "set-password":
        return set_password_interactive(store)

    validate_bind(args.host, store)
    port = args.port if args.port is not None else free_port()
    local = is_loopback(args.host)
    app = create_app(PROJECT_DIR, DATA_DIR, allowed_hosts=allowed_hosts(args, os.environ))
    if local:
        url = f"http://localhost:{port}/"
        print(f"TeamContactFinder is running at {url}  (close this window to stop it)")
        if not args.no_browser:
            threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    else:
        print(f"TeamContactFinder is listening on {args.host}:{port}")
    # proxy_headers=False: never trust X-Forwarded-For/-Proto, so the login throttle sees the real address
    uvicorn.run(app, host=args.host, port=port, log_level="warning", proxy_headers=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
