"""Apply the one-click PS5 worker setup to the Josiah Saves repository.

Run from the repo root after services/ps5_worker_setup.py and
static/garlic-worker-ps5.elf are in place:
    python packaging/ps5-refresh/worker_auto_apply.py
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
            raise SystemExit("anchor missing in %s: %r" % (rel, old[:100]))
        return
    put(rel, t.replace(old, new, count))


# ---- Keep the bundled worker ELF in git --------------------------------------------------------
gi = text(".gitignore")
if "static/*.elf" in gi:
    put(".gitignore", gi.replace("static/*.elf\r\n", "").replace("static/*.elf\n", ""))

# ---- routes/contribute.py: one-click setup and status -----------------------------------------
sub("routes/contribute.py",
    'import hashlib\nimport hmac\nimport os\n\nfrom quart import Blueprint, flash, redirect, render_template, request, session, url_for\n\nfrom auth import login_required\nfrom config import WORKER_SIGNING_KEY\nfrom models import get_db\n',
    'import asyncio\nimport hashlib\nimport hmac\nimport os\n\nfrom quart import Blueprint, flash, jsonify, redirect, render_template, request, session, url_for\n\nfrom auth import login_required\nfrom config import WORKER_SIGNING_KEY\nfrom models import get_db\nfrom services.ps5_worker_setup import local_lan_ip, setup_worker\n')

sub("routes/contribute.py",
    'async def key_generation_enabled():\n',
    '''def _worker_endpoint():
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


async def _ensure_worker_key(user_id):
    """Return an active worker key for this user, and create one if needed."""
    db = await get_db()
    try:
        cursor = await db.execute(
            "SELECT key FROM worker_keys WHERE user_id = ? AND is_active = 1 ORDER BY id DESC LIMIT 1",
            (user_id,),
        )
        row = await cursor.fetchone()
        if row and row["key"]:
            return row["key"]
        cursor = await db.execute(
            "INSERT INTO worker_keys (user_id, key, name) VALUES (?, '', ?)",
            (user_id, "PS5 auto worker"),
        )
        key_id = cursor.lastrowid
        key = generate_worker_key(user_id, key_id)
        await db.execute("UPDATE worker_keys SET key = ? WHERE id = ?", (key, key_id))
        await db.commit()
        return key
    finally:
        await db.close()


@contribute_bp.route("/contribute/auto-setup", methods=["POST"])
@login_required
async def auto_setup_worker():
    """Find the PS5, write the worker config, send the worker, and let it start."""
    user_id = session["user_id"]
    form = await request.form
    ps5_ip = (form.get("ps5_ip") or "").strip()
    worker_host, worker_port = _worker_endpoint()
    worker_key = await _ensure_worker_key(user_id)
    result = await asyncio.to_thread(
        setup_worker, ps5_ip or None, worker_host, worker_port, worker_key
    )
    if result.get("ok"):
        await flash("Worker sent to the PS5. It should come online within 30 seconds.", "success")
    return jsonify(result)


@contribute_bp.route("/contribute/status")
@login_required
async def worker_status():
    """Online state used by the automatic setup progress list."""
    db = await get_db()
    try:
        cursor = await db.execute(
            "SELECT COUNT(*) AS n FROM worker_instances wi "
            "JOIN worker_keys wk ON wk.id = wi.worker_key_id "
            "WHERE wi.is_ps5_capable = 1 "
            "  AND wi.last_seen > datetime('now', '-300 seconds') "
            "  AND wk.is_active = 1 "
            "  AND (wk.suspended_until IS NULL OR wk.suspended_until <= datetime('now'))"
        )
        row = await cursor.fetchone()
        count = int(row["n"]) if row else 0
    finally:
        await db.close()
    return jsonify({"online": count > 0, "ps5_workers": count})


async def key_generation_enabled():
''')

sub("routes/contribute.py",
    '    host_header = request.host or "127.0.0.1:5000"\n    host, _, port_text = host_header.rpartition(":")\n    if not host or not port_text.isdigit():\n        host, port = host_header, 80\n    else:\n        port = int(port_text)\n    worker_host = os.getenv("WORKER_SERVER_HOST") or host\n    try:\n        worker_port = int(os.getenv("WORKER_SERVER_PORT") or port)\n    except ValueError:\n        worker_port = port\n',
    '    worker_host, worker_port = _worker_endpoint()\n')

# ---- templates/contribute.html: automatic setup panel and progress list ------------------------
auto_panel = '''
<section class="panel" style="border-color: rgba(10,132,255,0.35); background: linear-gradient(120deg, rgba(10,132,255,0.08), rgba(255,255,255,0.6));">
    <h2>Set up the worker automatically</h2>
    <p style="color:var(--text-1); margin-bottom:0.6rem;">Turn on your jailbroken PS5 with elfldr and FTP running. Then click this button. Josiah Saves finds the PS5, writes the config, adds the worker to the Y2JB autoloader, and sends the worker. No FTP typing and no nc command.</p>
    <form id="auto-worker-form" class="inline-form" onsubmit="return false;">
        <input type="text" id="ps5-ip" name="ps5_ip" placeholder="PS5 IP (leave empty to scan your network)" maxlength="45" style="flex:1; min-width:240px;">
        <button type="submit" id="auto-worker-btn">Set up worker automatically</button>
    </form>
    <ul id="auto-worker-log" style="margin:0.8rem 0 0; padding-left:1.1rem; font-size:0.86rem; color:var(--text-1);"></ul>
    <p id="auto-worker-state" style="font-size:0.82rem; margin:0.6rem 0 0; color:var(--text-2);"></p>
    <p style="font-size:0.78rem; margin:0.5rem 0 0; color:var(--text-2);">The PS5 and this computer must be on the same Wi-Fi or router. Your PS5 needs its jailbreak FTP server open on port 2121 or 1337, and elfldr on port 9021. The worker file is already included in this app.</p>
</section>
'''
t = text("templates/contribute.html")
if "id=\"auto-worker-form\"" not in t:
    anchor = "{% if new_key %}"
    if anchor not in t:
        raise SystemExit("contribute.html anchor missing")
    t = t.replace(anchor, auto_panel + "\n" + anchor, 1)
auto_js = '''
<script>
(function() {
    const form = document.getElementById('auto-worker-form');
    if (!form) return;
    const btn = document.getElementById('auto-worker-btn');
    const log = document.getElementById('auto-worker-log');
    const state = document.getElementById('auto-worker-state');
    function addStep(ok, name, detail) {
        const li = document.createElement('li');
        li.textContent = (ok ? 'OK  ' : 'FAIL  ') + name + (detail ? ': ' + detail : '');
        li.style.color = ok ? 'var(--green)' : 'var(--red)';
        log.appendChild(li);
    }
    form.addEventListener('submit', async function(ev) {
        ev.preventDefault();
        btn.disabled = true;
        log.innerHTML = '';
        state.textContent = 'Setting up the PS5 worker...';
        try {
            const fd = new FormData();
            fd.append('ps5_ip', document.getElementById('ps5-ip').value.trim());
            const res = await fetch('{{ url_for("contribute.auto_setup_worker") }}', { method: 'POST', body: fd });
            const data = await res.json();
            (data.steps || []).forEach(function(s) { addStep(s.ok, s.name, s.detail); });
            if (!data.ok) {
                state.textContent = 'Setup needs one more look. Read the steps above.';
                return;
            }
            state.textContent = 'Worker sent. Waiting for the PS5 to check in...';
            for (let i = 0; i < 20; i++) {
                await new Promise(function(r) { setTimeout(r, 3000); });
                const r = await fetch('{{ url_for("contribute.worker_status") }}');
                const st = await r.json();
                if (st.online) {
                    state.textContent = 'PS5 worker is online. Reloading...';
                    location.reload();
                    return;
                }
            }
            state.textContent = 'Worker sent. Keep the PS5 on. Reload this page in a moment.';
        } catch (err) {
            state.textContent = 'Could not run setup: ' + err;
        } finally {
            btn.disabled = false;
        }
    });
})();
</script>
'''
if "auto-worker-form" in t and "async function(ev)" not in t:
    idx = t.rfind("{% endblock %}")
    if idx == -1:
        raise SystemExit("contribute.html end block missing")
    t = t[:idx] + auto_js + t[idx:]
put("templates/contribute.html", t)

# ---- Let PS5 jobs queue without waiting for the worker check on submit -------------------------
sub("routes/decrypt.py",
    '        if platform == "ps5":\n            if not await ps5_workers_online():\n                await flash("This console step needs a PS5 worker. Local save tools work without one.", "error")\n                return await render_template("decrypt.html")\n            job.logger.info("Decrypting PS5 save...")\n',
    '        if platform == "ps5":\n            job.logger.info("Decrypting PS5 save. Waiting for a PS5 worker if needed...")\n')
sub("routes/encrypt.py",
    '        if platform == "ps5" and not await ps5_workers_online():\n            await flash("This console step needs a PS5 worker. Local save tools work without one.", "error")\n            return await render_template("encrypt.html", profiles=profiles)\n',
    '        # PS5 jobs queue automatically; a worker picks the job when it checks in.\n')
sub("routes/resign.py",
    '        if platform == "ps5":\n            if not await ps5_workers_online():\n                await flash("This console step needs a PS5 worker. Local save tools work without one.", "error")\n                return await render_template("resign.html", profiles=profiles)\n',
    '        # PS5 jobs queue automatically; a worker picks the job when it checks in.\n')
sub("routes/createsave.py",
    '        if platform == "ps5" and not await ps5_workers_online():\n            await flash("This console step needs a PS5 worker. Local save tools work without one.", "error")\n            return await render_template("createsave.html")\n',
    '        # PS5 jobs queue automatically; a worker picks the job when it checks in.\n', required=False)
sub("routes/createsave.py",
    '        if platform == "ps5" and not await ps5_workers_online():\n            await flash("This console step needs a PS5 worker. Local save tools work without one.", "error")\n            return await render_template("createsave.html", profiles=profiles)\n',
    '        # PS5 jobs queue automatically; a worker picks the job when it checks in.\n')
sub("routes/reregion.py",
    '        if platform == "ps5":\n            if not await ps5_workers_online():\n                await flash("This console step needs a PS5 worker. Local save tools work without one.", "error")\n                return await render_template("reregion.html", profiles=profiles)\n',
    '        # PS5 jobs queue automatically; a worker picks the job when it checks in.\n')

# ---- Version 1.4.0 ----------------------------------------------------------------------------
for rel, old, new in [
    ("desktop.py", 'print("Josiah Saves desktop 1.3.0")', 'print("Josiah Saves desktop 1.4.0")'),
    ("pyproject.toml", 'version = "1.2.0"', 'version = "1.4.0"'),
    ("packaging/windows-installer.nsi", '!define APP_VERSION "1.3.0"', '!define APP_VERSION "1.4.0"'),
    ("packaging/windows-installer.nsi", 'VIProductVersion "1.3.0.0"', 'VIProductVersion "1.4.0.0"'),
    ("packaging/josiahsaves.spec", '"CFBundleShortVersionString": "1.3.0"', '"CFBundleShortVersionString": "1.4.0"'),
    ("scripts/build-linux-packages.sh", 'VERSION="${2:-1.3.0}"', 'VERSION="${2:-1.4.0}"'),
]:
    p = ROOT / rel
    if p.exists():
        s = p.read_text(encoding="utf-8")
        if old in s:
            p.write_text(s.replace(old, new), encoding="utf-8")

# ---- Website 1.4.0 and feature note ------------------------------------------------------------
site = text("docs/index.html")
site = site.replace("1.3.0", "1.4.0")
bullet = '            <li><span class="tick">✓</span><span><b>One-click PS5 worker setup</b> writes the config and sends the worker for you.</span></li>\n'
if "One-click PS5 worker setup" not in site:
    anchor = '<li><span class="tick">✓</span><span><b>White and blue PS5 look</b>'
    if anchor in site:
        site = site.replace(anchor, bullet + "            " + anchor, 1)
put("docs/index.html", site)

# ---- README: automatic setup first, manual steps as fallback ------------------------------------
readme = text("README.md")
start = readme.find("## Connect a PS5 worker")
end = readme.find("## Account profiles")
if start != -1 and end != -1:
    new_section = '''## Connect a PS5 worker

The fastest way is the automatic setup in the app:

1. Open Josiah Saves and create an account.
2. On the jailbroken PS5, load the jailbreak and keep elfldr (port 9021) and FTP (port 2121 or 1337) running. Keep the PS5 and this computer on the same Wi-Fi or router.
3. Open **PS5 Worker** in the sidebar and click **Set up worker automatically**. Leave the IP box empty to scan your network, or type the PS5 IP address.
4. The app finds the PS5, makes a worker key, writes `/data/garlic/config.ini`, adds the worker to `/data/ps5_autoloader/autoload.txt`, and sends the worker to elfldr. The worker comes online within 30 seconds.
5. Decrypt, encrypt, and resign then run without more steps. The worker also starts with your Y2JB autoloader next time.

Manual setup is still available on the same page if you prefer to paste the config and send the ELF yourself. The app includes `garlic-worker-ps5.elf`; it does not need to download it from the original server. The worker needs plain HTTP access to this server. Do not put a TLS-only proxy in front of the worker endpoint unless the worker supports it.

'''
    readme = readme[:start] + new_section + readme[end:]
    put("README.md", readme)

print("WORKER_AUTO_APPLIED")
