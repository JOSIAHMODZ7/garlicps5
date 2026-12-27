# Josiah Saves

A PS5-only save toolkit that installs like a normal desktop app on **Windows 10/11, macOS, and Linux**. You do not install Python, open a terminal, or start a web server. Download one file, install it, and open Josiah Saves from your desktop or applications menu.

Josiah Saves is an unofficial custom version of the open-source [GarlicSaves](https://github.com/earthonion/HTOS-web) project. It decrypts, encrypts, resigns, creates, and inspects PS5 save files. Save decrypt, encrypt, and sign run on your own compatible jailbroken PS5 through the open-source `garlic-worker` payload.

This is an unofficial fork. It is not affiliated with GarlicSaves, earthonion, Sony, or PlayStation.

## Install

| System | Installer | What to do |
| --- | --- | --- |
| Windows 10/11 (x64) | `JosiahSaves-Setup-1.1.0.exe` | Double-click, then follow the install wizard. It installs for your user account and adds a Start Menu and desktop shortcut. |
| macOS 11+ Apple Silicon | `JosiahSaves-1.1.0-macOS-AppleSilicon.dmg` | Open the disk image, drag Josiah Saves to Applications, then open it. |
| macOS 11+ Intel | `JosiahSaves-1.1.0-macOS-Intel.dmg` | Open the disk image, drag Josiah Saves to Applications, then open it. |
| Linux (Debian/Ubuntu) | `JosiahSaves_1.1.0_amd64.deb` | Double-click to install with your software app, or run `sudo apt install ./JosiahSaves_1.1.0_amd64.deb`. |
| Linux (any distro) | `JosiahSaves-1.1.0-x86_64.AppImage` | Make it executable and double-click. If your system has no FUSE, run it with `--appimage-extract-and-run`. |
| Linux (no package tools) | `JosiahSaves-Linux-x86_64.tar.gz` | Extract, then run `./install.sh` once. It installs for your user only and adds a menu entry. Run `./uninstall.sh` to remove it. |

The latest installers are on the [GitHub release page](https://github.com/leonmcdonagh222-lab/garlicps5/releases/latest).

Windows and macOS installers are built by the included GitHub Actions workflow on real Windows and macOS machines. Push this project to GitHub, open **Actions → Build desktop installers → Run workflow**, and download the setup file or disk image from the run. The workflow also builds the Linux packages. See [BUILDING-DESKTOP.md](BUILDING-DESKTOP.md) for details.

The builds are not signed with a paid certificate. Windows SmartScreen may warn you. On macOS, right-click Josiah Saves and choose **Open** the first time.

## How the app runs

- The installed app starts its own local server and opens the interface in a window.
- On Windows, the window uses the built-in WebView2 runtime from Edge.
- On macOS, the window uses the built-in WKWebView.
- On Linux, the app opens a standalone Chrome, Chromium, Edge, or Brave window. If none is installed, the default browser opens. The `.deb` recommends a Chromium browser.
- Closing the window stops the local server.
- The app listens on your local network so a PS5 worker can reach it. On Windows, allow **Private networks** if the firewall asks. Only use it on a network you trust.

No Python installation is needed by the user. The installer contains the app and its runtime.

## Features

| Feature | Needs PS5 worker? | Notes |
| --- | --- | --- |
| Decrypt PS5 saves | Yes | Upload an encrypted PS5 save; optional second-layer game decryption. |
| Encrypt and resign | Yes | Upload edited files; repackage and sign for a PSN account profile. |
| Resign | Yes | Re-sign an encrypted save for another account profile. |
| Create Save | Yes | Build a new encrypted PS5 save from raw files and `sce_sys`. |
| Save DB | No for browsing | Community saves; encrypting an entry needs a worker. |
| param.sfo Viewer | No | Parses a `param.sfo` or ZIP in the browser. Files are not uploaded. |
| PS5 Title ID Lookup | No | PS5 only (PPSA IDs). |
| PS5 Update Lookup | No | Version XML / package URL lookup. |
| Error Code Lookup | No | PS5 error codes. |
| UE4/UE5 Save Editor | No | Edit decrypted Unreal Engine saves in the browser. |

## Connect a PS5 worker

The fastest way is the automatic setup in the app:

1. Open Josiah Saves and create an account.
2. On the jailbroken PS5, load the jailbreak and keep elfldr (port 9021) and FTP (port 2121 or 1337) running. Keep the PS5 and this computer on the same Wi-Fi or router.
3. Open **PS5 Worker** in the sidebar and click **Set up worker automatically**. Leave the IP box empty to scan your network, or type the PS5 IP address.
4. The app finds the PS5, makes a worker key, writes `/data/garlic/config.ini`, adds the worker to `/data/ps5_autoloader/autoload.txt`, and sends the worker to elfldr. The worker comes online within 30 seconds.
5. Decrypt, encrypt, and resign then run without more steps. The worker also starts with your Y2JB autoloader next time.

On Windows, click **Yes** if the Windows security prompt asks to let Josiah Saves through the firewall. On macOS, click **Allow** if the firewall asks for incoming connections. On Linux, allow the app port in your firewall if it blocks incoming connections. The app listens on all local network interfaces so the PS5 can reach it.

Manual setup is still available on the same page if you prefer to paste the config and send the ELF yourself. The app includes `garlic-worker-ps5.elf`; it does not need to download it from the original server. The worker needs plain HTTP access to this server. Do not put a TLS-only proxy in front of the worker endpoint unless the worker supports it.

## Account profiles

Save signing needs a 16-character PSN Account ID. Add it on the dashboard under **PS5 Account Profiles**. You can read your current Account ID from Garlic SaveMgr or GarlicTransfer on the PS5. If a save reports that it belongs to a different user, use **Swap Endian** on the profile.

## App data and settings

The app creates a data folder on first run:

- Windows: `%LOCALAPPDATA%\JosiahSaves`
- macOS: `~/Library/Application Support/JosiahSaves`
- Linux: `~/.local/share/JosiahSaves` or `$XDG_DATA_HOME/JosiahSaves`

It holds the database, `.env`, `titles.db`, `josiahsaves.log`, and the `workspace` folder. The app uses the first free port from `47321`.

## For developers

Build and source instructions are in [BUILDING-DESKTOP.md](BUILDING-DESKTOP.md). The project layout is:

```text
desktop.py               Desktop launcher: local server, window, data folder
packaging/               PyInstaller spec, app icons, Windows NSIS script, Linux files
scripts/                 Source launch shortcuts and Linux package builder
.github/workflows/       Builds Windows, macOS, and Linux installers
release/                 Built Linux packages and checksums
app.py                   Quart app factory and entry point
routes/                  Web pages and worker API
services/                Background jobs, workers, titles, file helpers
templates/               Jinja templates (Josiah Saves PS5 theme)
static/ps5.css           Josiah Saves theme
```

## Safety and license

Modified saves can corrupt progress, and save editing may break game or platform rules. Keep an untouched backup of every original save. Read the in-app disclaimer before using save operations.

The project is distributed under **GPL-3.0**. Upstream credit and change notes are in [NOTICE](NOTICE).
