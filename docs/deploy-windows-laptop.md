# Running TeamContactFinder on an always-on Windows laptop

Goal: the old ThinkPad (Windows 10) stays plugged in at home and runs the app. You and two other people open it from your own computers through **Tailscale** (a free private network, nothing is exposed to the public internet) and log in with one shared password.

Design: `docs/superpowers/specs/2026-12-14-server-mode-design.md`.

## Before you start
- Windows 10 no longer gets security updates (support ended October 2025). That is acceptable here because only people on your private Tailscale network can reach the laptop. Do not expose it to the internet in any other way (no router port forwarding).
- Everyone who will use the app needs a Tailscale account (free) and the Tailscale app on their computer.

## On the laptop

1. **Prepare Windows.** Plug it in (network cable if possible), run Windows Update, restart.
2. **Power on after a power cut (BIOS).** Restart, press F1 at the Lenovo logo, open `Config > Power` and set `After Power Loss` to `Power On` (not every model has it). Save and exit.
3. **Battery.** If the battery is removable, take it out. If not, limit its charge in Lenovo Vantage (battery "Conservation mode") or in the BIOS, so it is not kept at 100% for years.
4. **Install** (accept the defaults unless noted):
   - Git for Windows: https://git-scm.com/download/win
   - Python 3.12 from python.org. On the first screen tick **Install launcher for all users** and **Add python.exe to PATH**. (All-users matters: the server runs as the SYSTEM account.)
   - Tailscale: https://tailscale.com/download, then sign in.
5. **Tailscale settings.** Open https://login.tailscale.com/admin/machines, find the laptop, open its `...` menu and choose **Disable key expiry** (otherwise it drops off the network after about 6 months). Note the laptop's **name** (for example `thinkpad`) and its `100.x.y.z` address.
6. **Get the project.** In PowerShell:
   ```powershell
   git clone https://github.com/ZeinerMax/TeamContactFinder.git C:\Apps\TeamContactFinder
   cd C:\Apps\TeamContactFinder
   py -3.12 -m venv venv
   venv\Scripts\python.exe -m pip install -r requirements.txt
   ```
7. **Set the shared password** (at least 8 characters; you type it twice, nothing is shown):
   ```powershell
   venv\Scripts\python.exe -m app set-password
   ```
8. **Add the Anthropic API key.** Run `venv\Scripts\python.exe -m app`, log in with the password in the browser that opens, click **Settings** and paste the key. Pick the default model. Close the black window (Ctrl+C). The key is stored only on this laptop, in `app_data\settings.json`.
9. **Old results (optional).** Copy your `.xlsx` files into `C:\Apps\TeamContactFinder`. They show up in the history by themselves.
10. **Install the server.** Open PowerShell **as Administrator** (right-click, Run as administrator):
    ```powershell
    cd C:\Apps\TeamContactFinder
    powershell -ExecutionPolicy Bypass -File deploy\windows\install-service.ps1 -HostName thinkpad
    ```
    Use your laptop's Tailscale name instead of `thinkpad`. The script sets up the start-at-boot task, the firewall rule (Tailscale addresses only) and the power settings, then starts the server and tells you whether it answers.
11. **If Windows ever asks whether to allow Python through the firewall, click Cancel.** The script already made the right rule.

## Letting the other two in
In the Tailscale admin console, open the laptop's `...` menu, choose **Share**, and send each person the invite link. They install Tailscale, sign in with their own account and accept. Then they open `http://thinkpad:8765` (or `http://100.x.y.z:8765` if the name does not resolve for them) and log in with the shared password.

## Check it works
1. From your own PC: open `http://thinkpad:8765`. You should see the login page. Log in and run a **Preview candidates only** search.
2. From another person's computer: the same.
3. **Reboot test.** Restart the laptop, do not log in at the laptop, wait two minutes, then open the app from another computer. It should answer.

## Everyday use
- **Update:** right-click `deploy\windows\update.bat`, Run as administrator. It pulls the latest version from GitHub and restarts the server.
- **Change the password:** `venv\Scripts\python.exe -m app set-password`. Everyone is logged out and has to use the new one. No restart needed.
- **Logs:** `logs\server.log` (the server) and `run.log` (the finder).
- **Back up:** copy `app_data\` and the `.xlsx` files now and then. Nothing does it automatically yet.
- **Remove it:** `powershell -ExecutionPolicy Bypass -File deploy\windows\uninstall-service.ps1` as Administrator.

## When something is wrong
| What you see | Probably |
|---|---|
| "Host not allowed" (400) | You opened it by a name the app does not know. Use the Tailscale name you gave to `install-service.ps1`, or the `100.x.y.z` address. Wrong name? Run the install script again with `-HostName <right name>`. |
| "Too many attempts" (429) | Five wrong passwords from one computer. Wait 15 minutes. |
| Page does not load | Is Tailscale on for both computers (`tailscale ping thinkpad`)? Is the laptop on? On the laptop: `Get-ScheduledTask TeamContactFinder` should say Running; read `logs\server.log`. |
| Down after a power cut | Check the BIOS setting `After Power Loss` (step 2). |
| Everyone keeps being logged out | The password was changed, which logs everyone out once. |

## Good to know
- It is one shared workspace: everyone sees every search, and only one search runs at a time (a second one is refused with "A search is already running").
- Everyone uses the one Anthropic API key stored on the laptop.
- The password is shared, so anyone who knows it can use the app and see all contact data. Treat it like a key.
