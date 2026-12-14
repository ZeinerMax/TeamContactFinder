# Server mode: run the app on an always-on laptop, reachable by three people

Date: 2026-12-14
Status: approved by the user 2026-12-14 ("one shared password is fine, go ahead")

## Intent
The app (see `2026-12-14-desktop-app-design.md`) only works on the PC it runs on. The user and two others want to use it from their own computers over the internet, without paying for hosting (more projects will follow). Decision: an old ThinkPad (Windows 10) at the user's home becomes an always-on server; the three people reach it through **Tailscale** (private network, free, nothing exposed to the public internet).

## Goals
- Reach the app from any of the three computers via the laptop's Tailscale name or IP.
- One shared password protects everything (all pages and API calls).
- The app starts by itself at boot on the laptop, restarts after a crash, and needs nobody logged in.
- Updating = double-click a script that pulls from GitHub.
- A written setup checklist for the laptop.

## Non-goals
- No public internet exposure, no domain, no HTTPS certificates (Tailscale already encrypts the traffic).
- No per-person accounts, no per-person history: one shared workspace, one shared Anthropic key.
- No backups yet (history and results are plain files in the project folder; a nightly copy can be added later).
- No change to the finder or to how searches work.

## Anti-goals
- A server reachable without a password. The app refuses to listen on a non-local address until a password is set.
- Local use on this PC getting harder: with no password set and no `--host`, it behaves exactly as today.
- The password or session secret ending up in git or in logs.

## Approaches considered
| | Approach | Verdict |
|---|---|---|
| A (picked) | Old laptop + Tailscale + shared password | Free, no rewrite, nothing public. Needs the laptop to stay on. |
| B | Vercel + Supabase | Needs a rewrite: a search runs ~10 min, serverless calls are cut off, the finder uses disk and a subprocess. |
| C | Railway/Render/VPS | Works with small changes, but costs money per month. |
| D | Cloudflare Tunnel (public address) | Free, but the login page is open to the whole internet; needs a domain. |

## Design
- **Password:** `python -m app set-password` asks twice (hidden) and stores a salted scrypt hash in `app_data/settings.json`. Also stores a random session secret there. Auth is enforced whenever a password is set.
- **Login:** `/login` page (public), `POST /api/login`, `POST /api/logout`. Success sets a signed cookie (HMAC over expiry, keyed with the session secret + password hash, so changing the password signs everyone out): HttpOnly, SameSite=Strict, 30 days, `Secure` only when the request is HTTPS. Everything except `/login`, `/api/login` and `/static/*` needs the cookie: pages redirect to `/login`, API calls return 401, and the front end sends the user to `/login` on a 401. A Log out button sits in the sidebar.
- **Brute force:** 5 wrong passwords from one address within 15 minutes locks that address out for the rest of the window (HTTP 429 with the minutes left).
- **Hosts:** a Host-header check replaces the fixed localhost list. Allowed: `localhost`, `127.0.0.1`, `*.ts.net`, any IP in Tailscale's range `100.64.0.0/10`, plus names given with `--allowed-host` (repeatable) or `TCF_ALLOWED_HOSTS` (comma separated), e.g. the laptop's short Tailscale name. Anything else gets 400 (stops DNS rebinding).
- **Origin:** a non-GET request with an `Origin` header must have the same host as the request's `Host` header, else 403 (stops cross-site requests).
- **Launcher:** `python -m app --host 0.0.0.0 --port 8765 --no-browser --allowed-host <name>`. Defaults stay `127.0.0.1`, next free port from 8765, opens the browser. A non-loopback `--host` without a password set exits with an explanation. An explicit `--port` is used strictly (no hunting for a free one).
- **Windows deployment** (`deploy/windows/`): `install-service.ps1` (run as Administrator) registers a Scheduled Task that starts at boot as SYSTEM via `run-server.bat` (logs to `logs\server.log`), restarts after failures, has no time limit; adds a firewall rule that allows the port only from `100.64.0.0/10`; and sets power options so the laptop never sleeps, even with the lid closed (on mains). `update.bat` pulls from GitHub, installs requirements and restarts the task. `uninstall-service.ps1` removes task and rule.
- **Docs:** `docs/deploy-windows-laptop.md`, the step-by-step checklist (what to install, what to run, how to verify from another computer).

## Constraints
- Windows 10 laptop, Python 3.12, existing `requirements.txt`. No new dependencies (scrypt/hmac are in the standard library).
- The 58 existing tests keep passing.
- The PowerShell scripts cannot be run on this PC (they change tasks, firewall and power settings); they are syntax-checked here and first really run on the laptop.

## Left to the builder
File layout inside `app/`, exact page styling for the login page (match the app), scheduled-task details.
