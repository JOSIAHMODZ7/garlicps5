import asyncio
import hashlib
import hmac
import os

from quart import Blueprint, flash, jsonify, redirect, render_template, request, session, url_for

from auth import login_required
from config import WORKER_SIGNING_KEY
from models import get_db
from services.ps5_worker_setup import local_lan_ip, setup_worker

contribute_bp = Blueprint("contribute", __name__)


def generate_worker_key(user_id: int, key_id: int) -> str:
    """Generate HMAC-SHA256 worker key from user_id and key_id."""
    message = f"{user_id}:{key_id}".encode()
    return hmac.new(WORKER_SIGNING_KEY.encode(), message, hashlib.sha256).hexdigest()


def _worker_endpoint():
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
    db = await get_db()
    try:
        cursor = await db.execute(
            "SELECT value FROM settings WHERE key = 'worker_key_generation_enabled'"
        )
        row = await cursor.fetchone()
        return bool(row and row["value"] == "1")
    finally:
        await db.close()


@contribute_bp.route("/contribute", methods=["GET", "POST"])
@login_required
async def contribute():
    user_id = session["user_id"]

    if request.method == "POST":
        if not await key_generation_enabled():
            await flash("Worker key generation is currently disabled.", "error")
            return redirect(url_for("contribute.contribute"))

        form = await request.form
        name = form.get("name", "").strip()

        if not name:
            await flash("Please provide a name for this key.", "error")
            return redirect(url_for("contribute.contribute"))

        if len(name) > 64:
            await flash("Key name must be 64 characters or less.", "error")
            return redirect(url_for("contribute.contribute"))

        db = await get_db()
        try:
            # Insert a placeholder row to get the key_id
            cursor = await db.execute(
                "INSERT INTO worker_keys (user_id, key, name) VALUES (?, '', ?)",
                (user_id, name),
            )
            key_id = cursor.lastrowid

            # Generate the HMAC key using the row ID
            key = generate_worker_key(user_id, key_id)

            # Update the row with the real key
            await db.execute(
                "UPDATE worker_keys SET key = ? WHERE id = ?", (key, key_id)
            )
            await db.commit()
        finally:
            await db.close()

        # Store in session so it's not exposed in URL
        session["new_worker_key"] = key
        await flash(
            "Worker key created! Copy it now, it won't be shown again.", "success"
        )
        return redirect(url_for("contribute.contribute"))

    # GET — list user's keys with success rate from job_stats
    db = await get_db()
    try:
        cursor = await db.execute(
            "SELECT wk.id, wk.name, wk.is_active, wk.created_at, wk.last_used, wk.last_platform, "
            "wk.jobs_completed, wk.suspended_until, wk.online_since, "
            "CASE WHEN wk.last_used IS NOT NULL AND wk.last_used > datetime('now', '-300 seconds') THEN 1 ELSE 0 END as is_online, "
            "CASE WHEN wk.suspended_until IS NOT NULL AND wk.suspended_until > datetime('now') THEN 1 ELSE 0 END as is_suspended, "
            "COALESCE(ps.hist_done, 0) as stats_done, "
            "COALESCE(ps.hist_failed, 0) as stats_failed, "
            "COALESCE(ps.hist_total, 0) as stats_total, "
            "COALESCE(ic.ps4_online, 0) as ps4_online, "
            "COALESCE(ic.ps5_online, 0) as ps5_online "
            "FROM worker_keys wk "
            "LEFT JOIN ("
            "  SELECT worker_key_id, SUM(done) as hist_done, SUM(failed) as hist_failed, "
            "  SUM(total) as hist_total FROM job_stats GROUP BY worker_key_id"
            ") ps ON ps.worker_key_id = wk.id "
            "LEFT JOIN ("
            "  SELECT worker_key_id, "
            "    SUM(CASE WHEN last_seen > datetime('now','-300 seconds') AND is_ps4_capable=1 THEN 1 ELSE 0 END) as ps4_online, "
            "    SUM(CASE WHEN last_seen > datetime('now','-300 seconds') AND is_ps5_capable=1 THEN 1 ELSE 0 END) as ps5_online "
            "  FROM worker_instances GROUP BY worker_key_id"
            ") ic ON ic.worker_key_id = wk.id "
            "WHERE wk.user_id = ? ORDER BY wk.created_at DESC",
            (user_id,),
        )
        keys = [dict(row) for row in await cursor.fetchall()]
    finally:
        await db.close()

    new_key = session.pop("new_worker_key", None)

    if any(k["is_suspended"] for k in keys):
        await flash(
            "Oops! Your worker has been suspended! This isn't your fault. Your console just needs to be rebooted "
            'and make sure you are running the <a href="#" target="_blank">latest worker ELF</a>, '
            "then simply click the Reactivate button. Suspension happens after 10 failed jobs in a row.",
            "error",
        )

    host_header = request.host or "127.0.0.1:5000"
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
        "contribute.html",
        keys=keys,
        new_key=new_key,
        key_generation_enabled=await key_generation_enabled(),
        worker_host=worker_host,
        worker_port=worker_port,
    )


@contribute_bp.route("/contribute/<int:key_id>/revoke", methods=["POST"])
@login_required
async def revoke_key(key_id):
    user_id = session["user_id"]
    db = await get_db()
    try:
        await db.execute(
            "UPDATE worker_keys SET is_active = 0 WHERE id = ? AND user_id = ?",
            (key_id, user_id),
        )
        await db.commit()
    finally:
        await db.close()

    await flash("Worker key revoked.", "success")
    return redirect(url_for("contribute.contribute"))


@contribute_bp.route("/contribute/<int:key_id>/reactivate", methods=["POST"])
@login_required
async def reactivate_key(key_id):
    user_id = session["user_id"]
    db = await get_db()
    try:
        await db.execute(
            "UPDATE worker_keys SET suspended_until = NULL WHERE id = ? AND user_id = ?",
            (key_id, user_id),
        )
        await db.commit()
    finally:
        await db.close()

    await flash(
        "Worker reactivated. Make sure you've rebooted your console!", "success"
    )
    return redirect(url_for("contribute.contribute"))
