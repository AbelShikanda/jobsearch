"""Single-instance server control and safe in-app restart.

The local app should never run two servers against the same profile.  This
module owns the pid metadata, detects an already-running instance, and lets the
Settings screen restart the process without leaving an orphan or a duplicate.
"""
from __future__ import annotations

import ctypes
import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
PROFILE_DIR = BASE_DIR / "profile"
PID_FILE = PROFILE_DIR / "server.pid"
LOG_DIR = BASE_DIR / "logs"

_STATE: dict = {
    "server": None,
    "host": "127.0.0.1",
    "port": 8000,
    "pid": None,
    "started_at": None,
    "restarting": False,
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _pid_payload() -> dict:
    return {
        "pid": _STATE["pid"],
        "host": _STATE["host"],
        "port": _STATE["port"],
        "started_at": _STATE["started_at"],
    }


def configure(server, host: str, port: int) -> None:
    _STATE.update(
        server=server,
        host=host,
        port=int(port),
        pid=os.getpid(),
        started_at=_utc_now(),
        restarting=False,
    )
    try:
        PROFILE_DIR.mkdir(parents=True, exist_ok=True)
        PID_FILE.write_text(
            json.dumps(_pid_payload(), indent=2) + "\n", encoding="utf-8"
        )
    except OSError:
        pass


def clear() -> None:
    _STATE.update(server=None, restarting=False)
    try:
        PID_FILE.unlink(missing_ok=True)
    except OSError:
        pass


def info() -> dict:
    configured = _STATE["server"] is not None
    host = _STATE["host"]
    port = _STATE["port"]
    return {
        "app": "LeadForge",
        "running": configured,
        "pid": _STATE["pid"] if configured else None,
        "host": host,
        "port": port,
        "url": f"http://{host}:{port}" if configured else None,
        "started_at": _STATE["started_at"] if configured else None,
        "restarting": bool(_STATE["restarting"]),
        "single_instance": True,
    }


def read_pid_file() -> dict | None:
    try:
        text = PID_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    if not text:
        return None
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            return data
    except ValueError:
        pass
    if text.isdigit():
        return {"pid": int(text)}
    return None


def process_alive(pid: int | None) -> bool:
    if not pid or pid <= 0:
        return False
    if os.name == "nt":
        # OpenProcess(SYNCHRONIZE) + WaitForSingleObject(0) is a non-invasive
        # liveness check and does not signal or terminate the process.
        synchronize = 0x00100000
        wait_timeout = 0x00000102
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(synchronize, False, int(pid))
        if not handle:
            return False
        try:
            return kernel32.WaitForSingleObject(handle, 0) == wait_timeout
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(int(pid), 0)
        return True
    except OSError:
        return False


def _probe(host: str, port: int) -> dict | None:
    base = f"http://{host}:{int(port)}"
    try:
        with urllib.request.urlopen(
            f"{base}/api/server/info", timeout=1.5
        ) as response:
            data = json.loads(response.read().decode("utf-8"))
            if isinstance(data, dict):
                nested = data.get("server")
                if data.get("app") == "LeadForge":
                    return data
                if isinstance(nested, dict) and nested.get("app") == "LeadForge":
                    return {**nested, "app": "LeadForge"}
    except Exception:  # noqa: BLE001 - any failure means "not reachable"
        pass
    try:
        with urllib.request.urlopen(f"{base}/", timeout=1.5) as response:
            text = response.read(4096).decode("utf-8", errors="ignore")
            if "LeadForge" in text:
                return {
                    "app": "LeadForge",
                    "host": host,
                    "port": int(port),
                    "url": base,
                }
    except Exception:  # noqa: BLE001
        pass
    return None


def existing_instance(host: str, port: int) -> dict | None:
    """Return a running LeadForge instance, if one owns this profile/port."""
    found = _probe(host, port)
    if found:
        found.setdefault("url", f"http://{host}:{port}")
        return found

    metadata = read_pid_file()
    old_pid = int(metadata.get("pid") or 0) if metadata else 0
    if not process_alive(old_pid):
        try:
            PID_FILE.unlink(missing_ok=True)
        except OSError:
            pass
        return None

    other_host = str(metadata.get("host") or host)
    other_port = int(metadata.get("port") or port)
    found = _probe(other_host, other_port)
    if found:
        found.setdefault("pid", old_pid)
        found.setdefault("url", f"http://{other_host}:{other_port}")
        return found

    # The old process may still be binding.  Give it a short grace period.
    deadline = time.time() + 4
    while time.time() < deadline:
        time.sleep(0.25)
        found = _probe(other_host, other_port)
        if found:
            found.setdefault("pid", old_pid)
            found.setdefault("url", f"http://{other_host}:{other_port}")
            return found
    try:
        PID_FILE.unlink(missing_ok=True)
    except OSError:
        pass
    return None


def wait_for_process_exit(pid: int, timeout: float = 25.0) -> bool:
    deadline = time.time() + max(1.0, timeout)
    while time.time() < deadline:
        if not process_alive(pid):
            return True
        time.sleep(0.2)
    return not process_alive(pid)


def wait_for_port_free(host: str, port: int, timeout: float = 20.0) -> bool:
    deadline = time.time() + max(1.0, timeout)
    while time.time() < deadline:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(0.4)
            if sock.connect_ex((host, int(port))) != 0:
                return True
        time.sleep(0.25)
    return False


def request_restart() -> dict:
    """Spawn a replacement process and shut this one down.

    The replacement waits for this PID to exit and for the port to become free,
    so the restart cannot produce two overlapping servers.
    """
    server = _STATE["server"]
    if server is None:
        return {"ok": False, "message": "Server control is not active.",
                "status": 409}
    if _STATE["restarting"]:
        return {"ok": False, "message": "A restart is already in progress.",
                "status": 409}

    _STATE["restarting"] = True
    host = _STATE["host"]
    port = int(_STATE["port"])
    pid = os.getpid()
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_path = LOG_DIR / "server.log"
    command = [
        sys.executable,
        str(BASE_DIR / "web_app.py"),
        "--host", host,
        "--port", str(port),
        "--wait-pid", str(pid),
    ]

    creationflags = 0
    start_new_session = False
    if os.name == "nt":
        creationflags = (
            getattr(subprocess, "DETACHED_PROCESS", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        )
    else:
        start_new_session = True

    log_handle = open(log_path, "a", encoding="utf-8")
    try:
        subprocess.Popen(
            command,
            cwd=str(BASE_DIR),
            stdin=subprocess.DEVNULL,
            stdout=log_handle,
            stderr=log_handle,
            close_fds=True,
            creationflags=creationflags,
            start_new_session=start_new_session,
        )
    finally:
        log_handle.close()

    def _shutdown_after_response() -> None:
        time.sleep(0.8)
        try:
            server.shutdown()
        except Exception:  # noqa: BLE001 - shutdown is best effort
            pass

    threading.Thread(
        target=_shutdown_after_response,
        name="leadforge-server-restart",
        daemon=True,
    ).start()
    return {
        "ok": True,
        "message": "Restarting LeadForge…",
        "pid": pid,
        "host": host,
        "port": port,
        "url": f"http://{host}:{port}",
    }
