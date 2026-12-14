"""Start the app: python -m app  (or double-click "Start TeamContactFinder.bat")."""
from __future__ import annotations

import socket
import threading
import webbrowser
from pathlib import Path

import uvicorn

from app.server import create_app

PROJECT_DIR = Path(__file__).resolve().parent.parent
HOST = "127.0.0.1"


def free_port(start: int = 8765, end: int = 8775) -> int:
    for port in range(start, end + 1):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex((HOST, port)) != 0:
                return port
    raise SystemExit(f"No free port between {start} and {end}. Is the app already open?")


def main() -> None:
    port = free_port()
    url = f"http://{HOST}:{port}/"
    app = create_app(PROJECT_DIR, PROJECT_DIR / "app_data")
    print(f"TeamContactFinder is running at {url}  (close this window to stop it)")
    threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host=HOST, port=port, log_level="warning")


if __name__ == "__main__":
    main()
