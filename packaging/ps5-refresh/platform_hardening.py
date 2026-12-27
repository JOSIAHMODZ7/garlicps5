"""Apply cross-platform hardening and version 1.4.1 to the repository.

Run from the repo root after the new services/ps5_worker_setup.py and
scripts/smoke_test_worker.py are in place:
    python packaging/ps5-refresh/platform_hardening.py
"""
import sys
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parents[2]


def text(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def put(rel, value):
    p = ROOT / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(value, encoding="utf-8")


def sub(rel, old, new, count=1, required=True):
    t = text(rel)
    if new in t:
        return
    if old not in t:
        if required:
            raise SystemExit("anchor missing in %s: %r" % (rel, old[:120]))
        return
    put(rel, t.replace(old, new, count))


# ---- routes/contribute.py ---------------------------------------------------------------------
sub(
    "routes/contribute.py",
    "import asyncio\nimport hashlib\nimport hmac\nimport os\n\nfrom quart import Blueprint, flash, jsonify, redirect, render_template, request, session, url_for\n",
    "import asyncio\nimport hashlib\nimport hmac\nimport os\nimport secrets\nfrom urllib.parse import urlsplit\n\nfrom quart import Blueprint, flash, jsonify, redirect, render_template, request, session, url_for\n",
)

old_endpoint = '''def _worker_endpoint():
    """Host and port the PS5 worker should use to reach this server."""
    host_header = request.host or "127.0.0.1:5000"
    host, _, port_text = host_header.rpartition(":")
    if not host or not port_text.isdigit():
        host, port = host_header, 80
    else:
        port = int(port_text)
    worker_host = os.getenv("WORKER_SERVER_HOST") or host
    if worker_host in ("127.0.0.1", "localhost", "::1"):
        worker_host = local_lan_ip() or worker_host
    try:
        worker_port = int(os.getenv("WORKER_SERVER_PORT") or port)
    except ValueError:
        worker_port = port
    return worker_host, worker_port
'''
new_endpoint = '''def _worker_endpoint():
    """Host and port the PS5 worker should use to reach this server."""
    parsed = urlsplit(request.host_url)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    worker_host = os.getenv("WORKER_SERVER_HOST") or host
    if worker_host in ("127.0.0.1", "localhost", "::1"):
        worker_host = local_lan_ip() or worker_host
    try:
        worker_port = int(os.getenv("WORKER_SERVER_PORT") or port)
    except ValueError:
        worker_port = port
    return worker_host, worker_port
'''
sub("routes/contribute.py", old_endpoint, new_endpoint)

sub(
    "routes/contribute.py",
    '            "SELECT key FROM worker_keys WHERE user_id = ? AND is_active = 1 ORDER BY id DESC LIMIT 1",\n',
    '            "SELECT key FROM worker_keys WHERE user_id = ? AND is_active = 1 "\n'
    '            "AND (suspended_until IS NULL OR suspended_until <= datetime(\'now\')) "\n'
    '            "ORDER BY id DESC LIMIT 1",\n',
)
sub(
    "routes/contribute.py",
    '            "INSERT INTO worker_keys (user_id, key, name) VALUES (?, \'\', ?)",\n            (user_id, "PS5 auto worker"),\n',
    '            "INSERT INTO worker_keys (user_id, key, name) VALUES (?, ?, ?)",\n            (user_id, "pending-" + secrets.token_hex(16), "PS5 auto worker"),\n',
)
sub(
    "routes/contribute.py",
    '        cursor = await db.execute(\n'
    '            "SELECT COUNT(*) AS n FROM worker_instances wi "\n'
    '            "JOIN worker_keys wk ON wk.id = wi.worker_key_id "\n'
    '            "WHERE wi.is_ps5_capable = 1 "\n'
    '            "  AND wi.last_seen > datetime(\'now\', \'-300 seconds\') "\n'
    '            "  AND wk.is_active = 1 "\n'
    '            "  AND (wk.suspended_until IS NULL OR wk.suspended_until <= datetime(\'now\'))"\n'
    '        )\n',
    '        user_id = session["user_id"]\n'
    '        cursor = await db.execute(\n'
    '            "SELECT COUNT(*) AS n FROM worker_instances wi "\n'
    '            "JOIN worker_keys wk ON wk.id = wi.worker_key_id "\n'
    '            "WHERE wi.is_ps5_capable = 1 "\n'
    '            "  AND wi.last_seen > datetime(\'now\', \'-300 seconds\') "\n'
    '            "  AND wk.is_active = 1 "\n'
    '            "  AND wk.user_id = ? "\n'
    '            "  AND (wk.suspended_until IS NULL OR wk.suspended_until <= datetime(\'now\'))",\n'
    '            (user_id,),\n'
    '        )\n',
)
sub(
    "routes/contribute.py",
    '            cursor = await db.execute(\n'
    '                "INSERT INTO worker_keys (user_id, key, name) VALUES (?, \'\', ?)",\n'
    '                (user_id, name),\n'
    '            )\n',
    '            cursor = await db.execute(\n'
    '                "INSERT INTO worker_keys (user_id, key, name) VALUES (?, ?, ?)",\n'
    '                (user_id, "pending-" + secrets.token_hex(16), name),\n'
    '            )\n',
)
old_manual_endpoint = '''    host_header = request.host or "127.0.0.1:5000"
    host, _, port_text = host_header.rpartition(":")
    if not host or not port_text.isdigit():
        host, port = host_header, 80
    else:
        port = int(port_text)
    worker_host = os.getenv("WORKER_SERVER_HOST") or host
    try:
        worker_port = int(os.getenv("WORKER_SERVER_PORT") or port)
    except ValueError:
        worker_port = port

    return await render_template(
'''
new_manual_endpoint = '''    worker_host, worker_port = _worker_endpoint()

    return await render_template(
'''
sub("routes/contribute.py", old_manual_endpoint, new_manual_endpoint)

# ---- templates/contribute.html ----------------------------------------------------------------
sub(
    "templates/contribute.html",
    "The PS5 and this computer must be on the same Wi-Fi or router. Your PS5 needs its jailbreak FTP server open on port 2121 or 1337, and elfldr on port 9021. The worker file is already included in this app.",
    "The PS5 and this computer must be on the same Wi-Fi or router. Your PS5 needs its jailbreak FTP server open on port 2121 or 1337, and elfldr on port 9021. The worker file is already included in this app. On Windows or macOS, allow Josiah Saves through the firewall if the system asks. On Linux, allow the app port if your firewall blocks incoming connections.",
)
sub(
    "templates/contribute.html",
    "The values above come from this server address. Your PS5 must be able to reach <code>{{ worker_host }}:{{ worker_port }}</code> over plain HTTP. For a local server, set <code>WORKER_SERVER_HOST</code> to your computer's LAN IP and <code>WORKER_SERVER_PORT</code> to <code>5000</code> in <code>.env</code>, then reload this page.",
    "The values above come from this server address. The desktop app fills this in for you. Your PS5 must be able to reach <code>{{ worker_host }}:{{ worker_port }}</code> over plain HTTP.",
)

# ---- Version 1.4.1 ----------------------------------------------------------------------------
for rel, old, new in [
    ("desktop.py", 'print("Josiah Saves desktop 1.4.0")', 'print("Josiah Saves desktop 1.4.1")'),
    ("pyproject.toml", 'version = "1.4.0"', 'version = "1.4.1"'),
    ("packaging/windows-installer.nsi", '!define APP_VERSION "1.4.0"', '!define APP_VERSION "1.4.1"'),
    ("packaging/windows-installer.nsi", 'VIProductVersion "1.4.0.0"', 'VIProductVersion "1.4.1.0"'),
    ("packaging/josiahsaves.spec", '"CFBundleShortVersionString": "1.4.0"', '"CFBundleShortVersionString": "1.4.1"'),
    ("scripts/build-linux-packages.sh", 'VERSION="${2:-1.4.0}"', 'VERSION="${2:-1.4.1}"'),
]:
    p = ROOT / rel
    if p.exists():
        s = p.read_text(encoding="utf-8")
        if old in s:
            p.write_text(s.replace(old, new), encoding="utf-8")

# ---- Website 1.4.1 ----------------------------------------------------------------------------
site = text("docs/index.html")
site = site.replace("1.4.0", "1.4.1")
site = site.replace(
    "<b>One-click PS5 worker setup</b> writes the config and sends the worker for you.",
    "<b>One-click PS5 worker setup</b> writes the config and sends the worker for you. Works on Windows, macOS, and Linux.",
)
put("docs/index.html", site)

# ---- README: firewall note --------------------------------------------------------------------
readme = text("README.md")
readme = readme.replace("1.4.0", "1.4.1")
if "On Windows, click **Yes** if the Windows security prompt" not in readme:
    anchor = "Manual setup is still available on the same page"
    if anchor not in readme:
        raise SystemExit("README manual setup anchor missing")
    note = (
        "On Windows, click **Yes** if the Windows security prompt asks to let Josiah Saves through the firewall. "
        "On macOS, click **Allow** if the firewall asks for incoming connections. "
        "On Linux, allow the app port in your firewall if it blocks incoming connections. "
        "The app listens on all local network interfaces so the PS5 can reach it.\n\n"
    )
    readme = readme.replace(anchor, note + anchor, 1)
put("README.md", readme)

# ---- BUILDING-DESKTOP.md: version, smoke test note, and firewall note --------------------------
build = text("BUILDING-DESKTOP.md")
build = build.replace("1.1.0", "1.4.1")
if "smoke_test_worker.py" not in build:
    anchor = "It builds the title database, runs PyInstaller, starts the built app in `--server` mode, checks the home page and PS5 title lookup over HTTP, builds the installers, and uploads artifacts."
    replacement = (
        anchor
        + " It also runs `scripts/smoke_test_worker.py` on Windows, macOS, and Linux. That test runs the automatic worker setup against a fake PS5 FTP server and elfldr listener, checks the bundled worker bytes, and checks the real worker poll endpoint."
    )
    if anchor not in build:
        raise SystemExit("BUILDING-DESKTOP workflow anchor missing")
    build = build.replace(anchor, replacement, 1)
if "Windows shows one security prompt" not in build:
    anchor = "- To force a worker address, edit `WORKER_SERVER_HOST` in the data folder's `.env`. The worker port follows the current app port.\n"
    note = (
        "- On Windows, the automatic worker setup adds an inbound Windows Firewall rule for the app on Private and Domain networks. Windows shows one security prompt; click Yes. On macOS, click Allow if the macOS firewall asks for incoming connections. On Linux, allow the app port in your firewall if it blocks incoming connections.\n"
    )
    if anchor not in build:
        raise SystemExit("BUILDING-DESKTOP runtime anchor missing")
    build = build.replace(anchor, anchor + note, 1)
put("BUILDING-DESKTOP.md", build)

# ---- Sanity checks ----------------------------------------------------------------------------
for rel in ("services/ps5_worker_setup.py", "scripts/smoke_test_worker.py"):
    if not (ROOT / rel).is_file():
        raise SystemExit("missing required file: " + rel)
if "ensure_windows_firewall_rule" not in text("services/ps5_worker_setup.py"):
    raise SystemExit("services/ps5_worker_setup.py is not the hardened version")
if "WORKER_SMOKE_OK" not in text("scripts/smoke_test_worker.py"):
    raise SystemExit("scripts/smoke_test_worker.py is missing")

print("PLATFORM_HARDENING_APPLIED")
