#!/usr/bin/env python3
"""End-to-end smoke test for one-click PS5 worker setup.

Runs a built Josiah Saves app, a fake PS5 FTP server, and a fake elfldr
listener. Then it logs in, runs the automatic setup, checks the files on the
fake PS5, checks the ELF bytes, and checks the real worker poll endpoint.

Usage:
    python scripts/smoke_test_worker.py --app dist/JosiahSaves --port 47656
"""

from __future__ import annotations

import argparse
import hashlib
import http.cookiejar
import json
import logging
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from pyftpdlib.authorizers import DummyAuthorizer
from pyftpdlib.handlers import FTPHandler
from pyftpdlib.servers import FTPServer

ELF_SHA = "b9bb5c393af4af7575a6291e9bf34745f04e83fc2c0c8fc9717beff8005d868f"
ELF_SIZE = 264128
ELF_NAME = "garlic-worker-ps5.elf"
FTP_PORTS = (2121, 1337, 2120)
ELF_PORT = 9021


def wait_for_http(opener, url: str, timeout: float = 60.0) -> str:
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        try:
            with opener.open(url, timeout=2) as resp:
                return resp.read().decode("utf-8", "ignore")
        except Exception as exc:
            last = exc
            time.sleep(0.3)
    raise SystemExit(f"App server did not start at {url}: {last}")


def post_form(opener, url: str, data: dict, timeout: float = 60.0):
    body = urllib.parse.urlencode(data).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    return opener.open(req, timeout=timeout)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--app", required=True, help="Path to the built Josiah Saves app or executable")
    parser.add_argument("--port", type=int, default=47656)
    args = parser.parse_args()

    app_path = Path(args.app)
    if not app_path.is_file():
        raise SystemExit(f"App file not found: {app_path}")

    logging.getLogger("pyftpdlib").setLevel(logging.ERROR)
    work = Path(tempfile.mkdtemp(prefix="js-worker-smoke-"))
    ftp_root = work / "ps5"
    ftp_root.mkdir()
    data_dir = work / "data"
    log_path = work / "app.log"
    log_file = open(log_path, "w", encoding="utf-8", errors="replace")

    authorizer = DummyAuthorizer()
    authorizer.add_user("anonymous", "", str(ftp_root), perm="elrwmd")
    handler = type("SmokeFTPHandler", (FTPHandler,), {"authorizer": authorizer, "timeout": 30})
    ftp_server = None
    ftp_port = None
    for candidate in FTP_PORTS:
        try:
            ftp_server = FTPServer(("127.0.0.1", candidate), handler)
            ftp_port = candidate
            break
        except OSError:
            continue
    if ftp_server is None:
        raise SystemExit(f"Could not bind any PS5 FTP test port: {FTP_PORTS}")
    ftp_thread = threading.Thread(
        target=ftp_server.serve_forever, kwargs={"blocking": True, "timeout": 0.2}, daemon=True
    )
    ftp_thread.start()

    elf_bytes = bytearray()
    elf_error: list[str] = []
    elf_done = threading.Event()

    def elf_listener() -> None:
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            srv.bind(("127.0.0.1", ELF_PORT))
            srv.listen(1)
            srv.settimeout(90)
            conn, _ = srv.accept()
            with conn:
                while True:
                    chunk = conn.recv(65536)
                    if not chunk:
                        break
                    elf_bytes.extend(chunk)
        except Exception as exc:
            elf_error.append(str(exc))
        finally:
            srv.close()
            elf_done.set()

    threading.Thread(target=elf_listener, daemon=True).start()

    env = os.environ.copy()
    env.pop("WORKER_SERVER_HOST", None)
    env.pop("WORKER_SERVER_PORT", None)
    proc = subprocess.Popen(
        [str(app_path), "--server", "--port", str(args.port), "--data-dir", str(data_dir)],
        env=env,
        stdout=log_file,
        stderr=subprocess.STDOUT,
    )
    try:
        base = f"http://127.0.0.1:{args.port}"
        jar = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(jar)
        )
        wait_for_http(opener, base + "/")

        with post_form(opener, base + "/login", {"username": "LMCD23", "password": "Leon2023"}) as resp:
            login_body = resp.read().decode("utf-8", "ignore")
            if "Sign in" in login_body and "dashboard" not in resp.geturl():
                raise SystemExit("Login failed")
        with opener.open(base + "/contribute", timeout=15) as resp:
            page = resp.read().decode("utf-8", "ignore")
            if "auto-worker-form" not in page or "Set up worker automatically" not in page:
                raise SystemExit("Automatic worker setup form is missing from the page")

        with post_form(opener, base + "/contribute/auto-setup", {"ps5_ip": "127.0.0.1"}) as resp:
            result = json.loads(resp.read().decode("utf-8"))
        print("AUTO_SETUP_RESULT", json.dumps(result))
        if not result.get("ok"):
            raise SystemExit("Automatic worker setup failed: " + json.dumps(result))

        if not elf_done.wait(20):
            raise SystemExit("elfldr test listener did not receive the worker")
        if elf_error:
            raise SystemExit("elfldr test listener error: " + elf_error[0])
        if len(elf_bytes) != ELF_SIZE:
            raise SystemExit(f"Wrong ELF byte count sent to elfldr: {len(elf_bytes)}")
        if hashlib.sha256(elf_bytes).hexdigest() != ELF_SHA:
            raise SystemExit("Wrong ELF bytes sent to elfldr")

        config_path = ftp_root / "data" / "garlic" / "config.ini"
        elf_file = ftp_root / "data" / "ps5_autoloader" / ELF_NAME
        autoload_path = ftp_root / "data" / "ps5_autoloader" / "autoload.txt"
        if not config_path.is_file() or not elf_file.is_file() or not autoload_path.is_file():
            raise SystemExit("Setup files were not written to the PS5 over FTP")
        config = config_path.read_text(encoding="utf-8")
        values = {}
        for line in config.splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                values[k.strip()] = v.strip()
        if not values.get("serverHost") or values["serverHost"] in ("127.0.0.1", "localhost", "::1"):
            raise SystemExit("Worker config has no usable LAN serverHost: " + repr(values.get("serverHost")))
        if str(values.get("serverPort")) != str(args.port):
            raise SystemExit("Worker config has wrong serverPort: " + repr(values.get("serverPort")))
        if not values.get("workerKey"):
            raise SystemExit("Worker config has no workerKey")
        if hashlib.sha256(elf_file.read_bytes()).hexdigest() != ELF_SHA:
            raise SystemExit("Autoload ELF on PS5 does not match the bundled worker")
        if ELF_NAME not in autoload_path.read_text(encoding="utf-8"):
            raise SystemExit("Autoload list does not include the worker")

        req = urllib.request.Request(
            base + "/api/worker/next?platform=ps5",
            headers={
                "X-Worker-Key": values["workerKey"],
                "User-Agent": "garlic-worker/1.7.11",
            },
        )
        with opener.open(req, timeout=15) as resp:
            if resp.status not in (200, 204):
                raise SystemExit(f"Worker poll returned {resp.status}")
            resp.read()
        with opener.open(base + "/contribute/status", timeout=15) as resp:
            status = json.loads(resp.read().decode("utf-8"))
        print("WORKER_STATUS", json.dumps(status))
        if not status.get("online") or int(status.get("ps5_workers", 0)) < 1:
            raise SystemExit("Worker did not show online after its first poll")
        print("WORKER_SMOKE_OK", f"ftp_port={ftp_port}")
        return 0
    except BaseException:
        try:
            log_file.flush()
            print("---- app log ----", file=sys.stderr)
            print(log_path.read_text(encoding="utf-8", errors="replace")[-4000:], file=sys.stderr)
        except Exception:
            pass
        raise
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            proc.kill()
        try:
            ftp_server.close_all()
        except Exception:
            pass
        try:
            log_file.close()
        except Exception:
            pass
        time.sleep(0.5)
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
