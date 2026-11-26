#!/usr/bin/env python3
"""Stop the background JobSearch server started by the desktop shortcut."""
import os
import signal
import subprocess
import sys
from pathlib import Path

PID_FILE = Path(__file__).resolve().parent / "profile" / "server.pid"


def main() -> int:
    if not PID_FILE.exists():
        print("JobSearch does not appear to be running (no server.pid found).")
        return 0
    try:
        pid = int(PID_FILE.read_text(encoding="utf-8").strip())
        if os.name == "nt":
            result = subprocess.run(
                ["taskkill", "/PID", str(pid), "/F", "/T"],
                capture_output=True, text=True,
            )
            if result.returncode != 0:
                raise OSError(result.stderr.strip() or "taskkill failed")
        else:
            os.kill(pid, signal.SIGTERM)
        print(f"Stopped JobSearch (PID {pid}).")
    except (ValueError, ProcessLookupError, PermissionError, OSError) as exc:
        print(f"Could not stop the server: {exc}")
        print("You can also end the python process manually in Task Manager / Activity Monitor.")
    finally:
        # The server normally removes its own pid file; clear stale ones too.
        if PID_FILE.exists() and not _alive(_read_pid()):
            PID_FILE.unlink(missing_ok=True)
    return 0


def _read_pid() -> int:
    try:
        return int(PID_FILE.read_text(encoding="utf-8").strip())
    except (ValueError, OSError):
        return -1


def _alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        if os.name == "nt":
            result = subprocess.run(
                ["tasklist", "/FI", f"PID eq {pid}"], capture_output=True, text=True
            )
            return str(pid) in result.stdout
        os.kill(pid, 0)
        return True
    except OSError:
        return False


if __name__ == "__main__":
    sys.exit(main())
