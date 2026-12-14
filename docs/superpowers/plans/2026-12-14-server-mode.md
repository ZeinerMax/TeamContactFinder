# Server Mode Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (inline). Steps use checkbox syntax.

**Goal:** Let three people reach the app on an always-on Windows laptop over Tailscale, protected by one shared password.

**Architecture:** Small pure modules (`auth.py`, `hostcheck.py`) plus changes to `settings_store.py`, `server.py`, `__main__.py` and the front end; Windows scripts under `deploy/windows/`.

**Tech Stack:** Python 3.12 stdlib (`hashlib.scrypt`, `hmac`, `ipaddress`), FastAPI (existing), PowerShell 5.1, Windows Task Scheduler.

**Spec:** `docs/superpowers/specs/2026-12-14-server-mode-design.md`

## Global Constraints
- No new dependencies. LF line endings in all files.
- Default behaviour (no password set, no `--host`) is unchanged: localhost only, no login.
- Auth is enforced whenever a password is set. Non-loopback `--host` without a password exits.
- Password and session secret only in `app_data/settings.json` (git-ignored). Never logged.
- Allowed hosts: `localhost`, `127.0.0.1`, `*.ts.net`, IPs in `100.64.0.0/10`, plus configured names.
- Tests: `venv\Scripts\python.exe -m pytest -q` (58 pass now).

## Review Focus
1. Wrong, empty and very long passwords; changing the password signs out existing sessions.
2. A tampered, expired or foreign-secret cookie is rejected.
3. Lockout after 5 wrong attempts and recovery after the window; a different address is not locked.
4. Host header spoofing (`evil.example`, `100.64.0.1.evil.example`, a public IP) is rejected; port in Host header is ignored.
5. Unauthenticated access to every route, including the SSE stream, results and download, is refused.

---

### Task 1: Password storage and session tokens
**Files:** Create `app/auth.py`, `tests/test_app/test_auth.py`; Modify `app/settings_store.py`, `tests/test_app/test_settings_store.py`
**Interfaces (produces):**
- `auth.hash_password(password: str) -> str` (scrypt, random salt, format `scrypt$<salt_hex>$<hash_hex>`); `auth.verify_password(password: str, stored: str) -> bool` (constant time, False on malformed `stored`)
- `auth.make_token(key: bytes, expires_at: float) -> str`; `auth.verify_token(key: bytes, token: str, now: float | None = None) -> bool`
- `auth.LoginThrottle(max_failures=5, window_seconds=900, clock=time.time)` with `.blocked_for(client: str) -> int` (seconds left, 0 if not blocked), `.record_failure(client)`, `.reset(client)`
- `SettingsStore.has_password() -> bool`, `.set_password(password: str) -> None` (rejects shorter than 8 chars with `ValueError`; also creates `session_secret` if missing), `.check_password(password: str) -> bool`, `.session_key() -> bytes` (secret + password hash, so a new password invalidates tokens)
- [ ] Tests first (`test_auth.py`): hash is not plaintext and differs per call; verify right/wrong/empty/malformed; token valid before expiry, invalid after, invalid with other key, invalid when tampered; throttle blocks on the 5th failure, `blocked_for` counts down, unblocks after window (fake clock), is per client, `reset` clears. In `test_settings_store.py`: `set_password` + `check_password` round trip across instances, password never appears in the file text, short password raises, `session_key()` changes after a new password.
- [ ] Run, see them fail. Implement. Run full suite. Commit.

### Task 2: Host and origin checks
**Files:** Create `app/hostcheck.py`, `tests/test_app/test_hostcheck.py`
**Interfaces (produces):** `hostcheck.is_allowed_host(host_header: str, extra: Iterable[str] = ()) -> bool`; `hostcheck.same_origin(origin: str, host_header: str) -> bool`
- [ ] Tests first: allowed: `localhost`, `127.0.0.1:8765`, `100.101.102.103`, `100.127.255.254:8765`, `laptop.tail1234.ts.net`, `thinkpad` when in `extra` (case-insensitive); rejected: `evil.example`, `100.64.0.1.evil.example`, `8.8.8.8`, `100.128.0.1`, `10.0.0.5`, `tailscale.net`, empty string, `thinkpad` when not in `extra`. `same_origin("http://laptop:8765", "laptop:8765")` true, `("https://evil.example", "laptop:8765")` false, `("null", "x")` false.
- [ ] Run, see fail. Implement with `ipaddress` (handle bracketed IPv6 hosts: not allowed except `::1`). Run suite. Commit.

### Task 3: Server auth, host and origin wiring
**Files:** Modify `app/server.py`, `tests/test_app/test_server.py`; Create `app/static/login.html`
**Interfaces:** Consumes Tasks 1-2. `create_app(..., allowed_hosts: Iterable[str] = ())`. New routes: `GET /login` (public page), `POST /api/login` body `{"password": str}` -> `{"ok": true}` + cookie `tcf_session`, 401 `{"detail": "Wrong password"}`, 429 `{"detail": "Too many attempts. Try again in N minutes."}`; `POST /api/logout` clears the cookie. Replaces `TrustedHostMiddleware` and the localhost-only origin rule with `hostcheck`.
- [ ] Tests first (add to `test_server.py`; existing tests keep their no-password behaviour): with password set: `GET /` -> 302 `/login`; `GET /api/history`, `/api/config`, `/api/searches/x/results`, `/api/searches/x/download`, `/api/runs/x/events` -> 401; `GET /login` and `/static/app.js` -> 200; wrong password -> 401; correct -> 200 and `set-cookie` has `HttpOnly` and `SameSite=strict`; then `/api/history` -> 200; logout then 401 again; 5 wrong attempts then the correct one -> 429; a tampered cookie -> 401; changing the password signs the old cookie out; no password set -> `/api/history` still 200 without login; Host `100.101.102.103:8765` -> 200, `evil.example` -> 400; `allowed_hosts=["thinkpad"]` allows Host `thinkpad:8765`; POST with `Origin: https://evil.example` -> 403 and with same-origin Origin -> not 403; the 401/403 bodies never contain the password.
- [ ] Run, see fail. Implement: one `http` middleware doing host check (400) -> origin check (403) -> auth (redirect `/login` for non-`/api` GET paths, 401 JSON for `/api/*`); exempt `/login`, `/api/login`, `/static/*`. Client address for the throttle = `request.client.host`. `login.html` is a small page in the app's style that POSTs to `/api/login` and goes to `/`. Run suite. Commit.

### Task 4: Launcher options and front end
**Files:** Modify `app/__main__.py`, `app/static/app.js`, `app/static/index.html`, `app/static/app.css`; Create `tests/test_app/test_main_cli.py`
**Interfaces (produces):** `__main__.parse_args(argv) -> Namespace` with `command` (`run` default or `set-password`), `--host` (default `127.0.0.1`), `--port` (default None), `--allowed-host` (append), `--no-browser`; `__main__.validate_bind(host: str, store: SettingsStore) -> None` raises `SystemExit` with a clear message when `host` is not loopback and no password is set; `__main__.allowed_hosts(args, environ) -> list[str]` merges flags and `TCF_ALLOWED_HOSTS`.
- [ ] Tests first: defaults; `--host 0.0.0.0 --port 8765 --no-browser --allowed-host a --allowed-host b`; `set-password` command; `validate_bind("0.0.0.0", store_without_password)` exits and its message mentions `set-password`; passes with a password and always passes for `127.0.0.1`/`localhost`/`::1`; env var and flags merged without duplicates, blanks dropped.
- [ ] Run, see fail. Implement `main()`: `set-password` prompts twice with `getpass`, rejects mismatches and short passwords; `run` uses `validate_bind`, strict port when `--port` given, only opens the browser when host is loopback and not `--no-browser`, passes `allowed_hosts` to `create_app`, prints the URL. Front end: on a 401 response `api()` sets `location = "/login"`; add a "Log out" button under Settings in the sidebar (POST `/api/logout` then go to `/login`), shown only when the server says auth is on (`/api/config` gains `auth_enabled: bool`; add a server test). Run suite. Commit.

### Task 5: Windows deployment scripts and checklist
**Files:** Create `deploy/windows/run-server.bat`, `install-service.ps1`, `uninstall-service.ps1`, `update.bat`, `docs/deploy-windows-laptop.md`; Modify `.gitignore` (add `logs/`), `README.md`, `CLAUDE.md`
- [ ] `run-server.bat`: `cd /d "%~dp0..\.."`, create `logs` if missing, `venv\Scripts\python.exe -m app --host 0.0.0.0 --port 8765 --no-browser` plus `--allowed-host %TCF_HOST_NAME%` when that variable is set (read from `deploy\windows\host-name.txt`, written by the installer), output appended to `logs\server.log`.
- [ ] `install-service.ps1` (needs Administrator, checks and says so): parameters `-HostName` (required, the laptop's Tailscale name) and `-Port 8765`; refuses if no password is set (`app_data\settings.json` lacks `password_hash`) and tells the user to run `venv\Scripts\python.exe -m app set-password`; writes `host-name.txt`; registers task `TeamContactFinder` (trigger AtStartup, principal SYSTEM, RunLevel Highest, restart 999 times every 1 minute, no execution time limit, StartWhenAvailable, runs on battery); firewall rule `TeamContactFinder (Tailscale only)` inbound TCP port from `100.64.0.0/10` only; power: `powercfg` standby and hibernate timeouts 0 on AC, lid-close action do nothing on AC; starts the task; prints how to check. Idempotent (re-running replaces task and rule).
- [ ] `uninstall-service.ps1`: stops and removes the task and the firewall rule. `update.bat`: `git pull --ff-only`, `venv\Scripts\python.exe -m pip install -r requirements.txt`, then restarts the task (`schtasks /end` + `/run`), says when not elevated.
- [ ] Verify: parse every `.ps1` with `[System.Management.Automation.Language.Parser]::ParseFile` (Expected: no errors); `run-server.bat` quickly started on this PC on a spare port with a temporary password would need changes to app_data, so instead verify by running `python -m app --host 0.0.0.0 --port 8791 --no-browser` WITHOUT a password and checking it exits with the `set-password` message (Expected: exit code non-zero, message shown).
- [ ] Checklist doc `docs/deploy-windows-laptop.md`: laptop preparation (Windows updates, install Python 3.12 and Git, Tailscale on the laptop and on the two other computers, note the laptop's name from the Tailscale app), clone the repo, create venv + install requirements, `set-password`, open the app locally once to paste the Anthropic API key (or set `ANTHROPIC_API_KEY`), run `install-service.ps1 -HostName <name>`, verify from another computer (`http://<name>:8765`), reboot test, what to do after power cuts (BIOS: power on after AC loss), battery advice, how to update and how to uninstall, troubleshooting (400 = wrong host name, 429 = locked out, cannot connect = Tailscale or firewall). README and CLAUDE.md get a short "Running on a server" paragraph. Commit.

### Final
- [ ] Full suite, then one fresh-context review of the branch (focus on the five Review Focus items), fix findings test-first, update the vault notes, then ask the user how to integrate (PR/merge).
