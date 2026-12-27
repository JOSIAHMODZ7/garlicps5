"""One-click setup for the garlic-worker PS5 payload.

The function here runs on the computer that runs Josiah Saves, on the same
home network as the PS5. It finds the console, writes the worker config and
autoload files over FTP, and sends the bundled garlic-worker-ps5.elf to
elfldr on port 9021. No manual key copy, FTP client, or nc command is needed.
"""

from __future__ import annotations

import ftplib
import io
import ipaddress
import os
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ELF_NAME = "garlic-worker-ps5.elf"
ELF_PORT = 9021
FTP_PORTS = (2121, 1337, 2120)
SCAN_PORTS = (ELF_PORT,) + FTP_PORTS
FIREWALL_RULE = "Josiah Saves PS5 worker"


def resource_root() -> Path:
    """Folder that holds bundled static files, in source or packaged form."""
    bundle = getattr(sys, "_MEIPASS", None)
    if getattr(sys, "frozen", False) and bundle:
        return Path(bundle)
    return Path(__file__).resolve().parents[1]


def bundled_elf_path() -> Path:
    return resource_root() / "static" / ELF_NAME


def worker_config_text(server_host: str, server_port: int, worker_key: str) -> str:
    return (
        "serverHost=%s\n"
        "serverPort=%s\n"
        "workerKey=%s\n"
        "pollInterval=30\n" % (server_host, server_port, worker_key)
    )


def local_lan_ip() -> str:
    """Best-effort IPv4 address of this computer on the home network."""
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.settimeout(0.5)
            sock.connect(("8.8.8.8", 80))  # route lookup only; sends nothing
            ip = sock.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
        finally:
            sock.close()
    except OSError:
        pass
    try:
        ip = socket.gethostbyname(socket.gethostname())
        if ip and not ip.startswith("127."):
            return ip
    except OSError:
        pass
    return ""


def _port_open(ip: str, port: int, timeout: float) -> bool:
    try:
        with socket.create_connection((ip, port), timeout=timeout):
            return True
    except OSError:
        return False


def scan_for_ps5(timeout: float = 0.35, max_workers: int = 128) -> list[dict]:
    """Scan the local /24 network for a PS5 with elfldr or FTP open.

    Returns a list of dicts: {"ip": "192.168.1.50", "ports": [9021, 2121]},
    best candidate first (elfldr plus FTP, then elfldr, then FTP).
    """
    my_ip = local_lan_ip()
    if not my_ip:
        return []
    try:
        ipaddress.IPv4Address(my_ip)
    except ValueError:
        return []
    prefix = ".".join(my_ip.split(".")[:3])
    hosts = [f"{prefix}.{n}" for n in range(1, 255) if f"{prefix}.{n}" != my_ip]
    tasks = [(host, port) for host in hosts for port in SCAN_PORTS]
    found: dict[str, list[int]] = {}
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {pool.submit(_port_open, host, port, timeout): (host, port) for host, port in tasks}
        for future in as_completed(futures):
            host, port = futures[future]
            try:
                if future.result():
                    found.setdefault(host, []).append(port)
            except Exception:
                pass
    out = []
    for host, ports in found.items():
        ports = sorted(set(ports), key=SCAN_PORTS.index)
        score = (ELF_PORT in ports) * 2 + bool(set(ports) & set(FTP_PORTS))
        out.append((score, host, ports))
    out.sort(key=lambda item: (-item[0], tuple(int(x) for x in item[1].split("."))))
    return [{"ip": host, "ports": ports} for _score, host, ports in out]


def send_elf(ip: str, port: int = ELF_PORT, elf_path: str | None = None, timeout: float = 8.0) -> dict:
    """Send the worker ELF to elfldr on the PS5. Returns data size sent."""
    path = Path(elf_path) if elf_path else bundled_elf_path()
    if not path.is_file():
        raise RuntimeError(
            "The bundled worker file is missing: %s. Reinstall Josiah Saves." % path.name
        )
    data = path.read_bytes()
    if not data.startswith(b"\x7fELF"):
        raise RuntimeError("The bundled worker file is not a valid ELF file.")
    with socket.create_connection((ip, port), timeout=timeout) as sock:
        sock.settimeout(timeout)
        sock.sendall(data)
        try:
            sock.shutdown(socket.SHUT_WR)
        except OSError:
            pass
    return {"port": port, "bytes": len(data)}


def _ftp_connect(ip: str, ports=FTP_PORTS, timeout: float = 6.0) -> tuple[ftplib.FTP, int]:
    last = None
    for port in ports:
        ftp = ftplib.FTP()
        try:
            ftp.connect(ip, port, timeout=timeout)
            ftp.login("anonymous", "")
            ftp.set_pasv(True)
            return ftp, port
        except Exception as exc:
            last = exc
            try:
                ftp.close()
            except Exception:
                pass
    raise RuntimeError("Could not open the PS5 FTP port %s: %s" % (", ".join(str(p) for p in ports), last))


def _ftp_cwd(ftp: ftplib.FTP, path: str) -> None:
    ftp.cwd("/")
    for part in [p for p in path.strip("/").split("/") if p]:
        try:
            ftp.cwd(part)
        except ftplib.error_perm:
            ftp.mkd(part)
            ftp.cwd(part)


def _ftp_store(ftp: ftplib.FTP, directory: str, name: str, data: bytes) -> None:
    _ftp_cwd(ftp, directory)
    ftp.storbinary("STOR " + name, io.BytesIO(data))


def _ftp_read_text(ftp: ftplib.FTP, directory: str, name: str) -> str:
    _ftp_cwd(ftp, directory)
    chunks: list[bytes] = []
    try:
        ftp.retrbinary("RETR " + name, chunks.append)
    except ftplib.error_perm:
        return ""
    return b"".join(chunks).decode("utf-8", "ignore")


def upload_setup_files(
    ip: str,
    config_text: str,
    elf_bytes: bytes,
    ftp_ports=FTP_PORTS,
    timeout: float = 6.0,
) -> dict:
    """Write config.ini, the autoload ELF, and update autoload.txt over FTP."""
    ftp, port = _ftp_connect(ip, ftp_ports, timeout)
    try:
        _ftp_store(ftp, "/data/garlic", "config.ini", config_text.encode("utf-8"))
        _ftp_store(ftp, "/data/ps5_autoloader", ELF_NAME, elf_bytes)
        existing = _ftp_read_text(ftp, "/data/ps5_autoloader", "autoload.txt")
        names = [line.strip() for line in existing.splitlines() if line.strip()]
        changed = False
        if ELF_NAME not in names:
            new_text = existing
            if new_text and not new_text.endswith("\n"):
                new_text += "\n"
            new_text += ELF_NAME + "\n"
            _ftp_store(ftp, "/data/ps5_autoloader", "autoload.txt", new_text.encode("utf-8"))
            changed = True
        return {"port": port, "autoload_added": changed}
    finally:
        try:
            ftp.quit()
        except Exception:
            try:
                ftp.close()
            except Exception:
                pass


def ensure_windows_firewall_rule(timeout: float = 25.0) -> tuple[bool, str]:
    """Allow this app through Windows Firewall so the PS5 can reach it."""
    if os.name != "nt":
        return True, "Not needed on this system."
    if os.environ.get("JOSIAHSAVES_SKIP_FIREWALL") == "1":
        return True, "Skipped by test setting."
    if not getattr(sys, "frozen", False):
        return True, "Source run: allow Python in Windows Firewall if asked."

    exe = str(Path(sys.executable).resolve())
    create_no_window = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    show_cmd = ["netsh", "advfirewall", "firewall", "show", "rule", "name=" + FIREWALL_RULE]

    def rule_exists() -> bool:
        try:
            out = subprocess.run(
                show_cmd,
                capture_output=True,
                text=True,
                timeout=10,
                creationflags=create_no_window,
            )
            return out.returncode == 0 and FIREWALL_RULE.lower() in (out.stdout or "").lower()
        except Exception:
            return False

    if rule_exists():
        return True, "Windows Firewall rule is already set."

    add_args = [
        "advfirewall",
        "firewall",
        "add",
        "rule",
        "name=" + FIREWALL_RULE,
        "dir=in",
        "action=allow",
        "program=" + exe,
        "enable=yes",
        "profile=private,domain",
    ]
    try:
        result = subprocess.run(
            ["netsh"] + add_args,
            capture_output=True,
            text=True,
            timeout=15,
            creationflags=create_no_window,
        )
        if result.returncode == 0 and rule_exists():
            return True, "Windows Firewall rule added."
    except Exception:
        pass

    ps_exe = exe.replace("'", "''")
    ps_script = (
        "$exe = '" + ps_exe + "'; "
        "$arg = 'advfirewall firewall add rule name=\"" + FIREWALL_RULE + "\" "
        "dir=in action=allow program=\"' + $exe + '\" enable=yes profile=private,domain'; "
        "Start-Process -FilePath netsh.exe -ArgumentList $arg -Verb RunAs -Wait -WindowStyle Hidden"
    )
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
            capture_output=True,
            text=True,
            timeout=timeout,
            creationflags=create_no_window,
        )
    except Exception:
        pass
    if rule_exists():
        return True, "Windows Firewall rule added."
    return False, (
        "Windows Firewall did not allow the app. Click Yes on the Windows security prompt, "
        "or allow Josiah Saves in Windows Defender Firewall on Private networks."
    )


def check_worker_address(server_host: str, server_port: int, timeout: float = 3.0) -> tuple[bool, str]:
    """Check that the PS5 will be able to reach this computer's local server."""
    host = (server_host or "").strip()
    if not host or host in ("127.0.0.1", "localhost", "::1"):
        return False, (
            "No local network address found. Connect this computer to the same Wi-Fi "
            "or router as the PS5, then try again."
        )
    try:
        with socket.create_connection((host, int(server_port)), timeout=timeout):
            return True, f"{host}:{server_port}"
    except OSError as exc:
        return False, (
            f"Could not reach this server at {host}:{server_port}. Allow Josiah Saves "
            f"through the firewall, then try again. ({exc})"
        )


def setup_worker(
    ip: str | None,
    server_host: str,
    server_port: int,
    worker_key: str,
    elf_path: str | None = None,
    scan: bool = True,
) -> dict:
    """Run every worker setup step and return a step-by-step result."""
    steps: list[dict] = []
    chosen = (ip or "").strip()

    if chosen:
        try:
            ipaddress.ip_address(chosen)
        except ValueError:
            return {
                "ok": False,
                "ip": chosen,
                "steps": [{"name": "Find the PS5", "ok": False, "detail": "Enter a valid IPv4 address, or leave it empty to scan."}],
            }
        steps.append({"name": "Find the PS5", "ok": True, "detail": chosen})
    elif scan:
        found = scan_for_ps5()
        if not found:
            return {
                "ok": False,
                "ip": "",
                "steps": [
                    {
                        "name": "Find the PS5",
                        "ok": False,
                        "detail": "No PS5 found on this network. Check that the PS5 is on, jailbroken with elfldr running, and on the same Wi-Fi or router.",
                    }
                ],
            }
        chosen = found[0]["ip"]
        ports_text = ", ".join(str(p) for p in found[0]["ports"])
        steps.append({"name": "Find the PS5", "ok": True, "detail": f"{chosen} (open ports: {ports_text})"})
    else:
        return {"ok": False, "ip": "", "steps": [{"name": "Find the PS5", "ok": False, "detail": "Enter the PS5 IP address."}]}

    firewall_ok = True
    if os.name == "nt":
        firewall_ok, firewall_detail = ensure_windows_firewall_rule()
        steps.append({"name": "Allow Windows Firewall", "ok": firewall_ok, "detail": firewall_detail})

    address_ok, address_detail = check_worker_address(server_host, server_port)
    steps.append({"name": "Check the worker server address", "ok": address_ok, "detail": address_detail})
    if not address_ok:
        return {"ok": False, "ip": chosen, "steps": steps}

    try:
        path = Path(elf_path) if elf_path else bundled_elf_path()
        elf_bytes = path.read_bytes()
        if not elf_bytes.startswith(b"\x7fELF"):
            raise RuntimeError("The bundled worker file is not a valid ELF file.")
        steps.append({"name": "Use the bundled worker", "ok": True, "detail": f"{len(elf_bytes)} bytes"})
    except Exception as exc:
        steps.append({"name": "Use the bundled worker", "ok": False, "detail": str(exc)})
        return {"ok": False, "ip": chosen, "steps": steps}

    config_text = worker_config_text(server_host, server_port, worker_key)
    try:
        ftp_info = upload_setup_files(chosen, config_text, elf_bytes)
        steps.append(
            {
                "name": "Write config and autoload over FTP",
                "ok": True,
                "detail": "FTP port %s. config.ini saved. Autostart %s."
                % (ftp_info["port"], "added" if ftp_info["autoload_added"] else "already set"),
            }
        )
    except Exception as exc:
        ftp_info = None
        steps.append({"name": "Write config and autoload over FTP", "ok": False, "detail": str(exc)})

    elf_ok = False
    try:
        sent = send_elf(chosen, ELF_PORT, elf_path=str(path))
        elf_ok = True
        steps.append(
            {
                "name": "Send the worker to elfldr",
                "ok": True,
                "detail": "Sent %s bytes to %s:%s." % (sent["bytes"], chosen, sent["port"]),
            }
        )
    except Exception as exc:
        steps.append({"name": "Send the worker to elfldr", "ok": False, "detail": str(exc)})

    return {"ok": bool(firewall_ok and address_ok and ftp_info and elf_ok), "ip": chosen, "steps": steps}


def wait_for_worker(check, attempts: int = 20, delay: float = 1.5) -> bool:
    """Poll check() until it returns True or attempts run out."""
    for i in range(attempts):
        try:
            if check():
                return True
        except Exception:
            pass
        if i + 1 < attempts:
            time.sleep(delay)
    return False
