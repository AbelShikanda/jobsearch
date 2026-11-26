#!/usr/bin/env python3
"""
Cross-platform installer for JobSearch (Windows / macOS / Linux).

    python install.py

Creates the virtual environment, installs dependencies and the scraper browser,
then asks whether to add a desktop shortcut. The shortcut starts the server in
the background, opens the browser, and shows no command window.

Non-interactive flags (useful for CI / testing):
    python install.py --yes --no-shortcut --skip-browser
"""
from __future__ import annotations

import argparse
import os
import platform
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / "venv"
IS_WINDOWS = os.name == "nt"
PYTHON = VENV / ("Scripts/python.exe" if IS_WINDOWS else "bin/python")
SERVER = ROOT / "web_app.py"


def run(cmd: list[str], *, check: bool = True) -> None:
    print("  +", " ".join(str(c) for c in cmd))
    subprocess.check_call([str(c) for c in cmd], cwd=ROOT) if check else subprocess.call(
        [str(c) for c in cmd], cwd=ROOT
    )


def step(title: str) -> None:
    print(f"\n==> {title}")


def ensure_venv() -> None:
    step("Virtual environment")
    if PYTHON.exists():
        print("  Already exists — skipping.")
        return
    print(f"  Creating {VENV}")
    run([sys.executable, "-m", "venv", str(VENV)])


def install_dependencies(skip_browser: bool) -> None:
    step("Dependencies")
    run([PYTHON, "-m", "pip", "install", "-r", str(ROOT / "requirements.txt")])

    if skip_browser:
        print("  Skipping Chromium download (--skip-browser).")
        return
    step("Scraper browser (Chromium)")
    try:
        run([PYTHON, "-m", "playwright", "install", "chromium"])
    except subprocess.CalledProcessError:
        print("  ! Chromium download failed. On Linux you may also need:")
        print(f"    sudo {PYTHON} -m playwright install-deps")


def desktop_dir() -> Path:
    candidates: list[Path] = []
    if sys.platform == "win32":
        for base in (os.environ.get("USERPROFILE"), str(Path.home())):
            if base:
                candidates += [Path(base) / "Desktop", Path(base) / "OneDrive" / "Desktop"]
    elif sys.platform == "darwin":
        candidates = [Path.home() / "Desktop"]
    else:
        try:
            out = subprocess.run(
                ["xdg-user-dir", "DESKTOP"], capture_output=True, text=True, timeout=5
            )
            if out.returncode == 0 and out.stdout.strip():
                candidates.append(Path(out.stdout.strip()))
        except (OSError, subprocess.SubprocessError):
            pass
        candidates.append(Path.home() / "Desktop")

    for path in candidates:
        if path.exists():
            return path
    target = candidates[-1]
    target.mkdir(parents=True, exist_ok=True)
    return target


def create_shortcut() -> Path:
    """Create a background launcher that hides the console on every OS."""
    step("Desktop shortcut")
    desktop = desktop_dir()

    if sys.platform == "win32":
        target = desktop / "JobSearch.vbs"
        # Window style 0 hides the console window entirely.
        script = (
            "Set sh = CreateObject(\"WScript.Shell\")\n"
            f"sh.CurrentDirectory = \"{ROOT}\"\n"
            f"sh.Run \"\"\"{PYTHON}\"\" \"\"{SERVER}\"\" --open\", 0, False\n"
        )
        target.write_text(script, encoding="utf-8")
        print(f"  Created {target}  (double-click to start)")

    elif sys.platform == "darwin":
        target = desktop / "JobSearch.app"
        with tempfile.NamedTemporaryFile("w", suffix=".applescript", delete=False) as fh:
            fh.write(
                'on run\n'
                f'\tdo shell script "cd " & quoted form of "{ROOT}" & " && nohup " '
                f'& quoted form of "{PYTHON}" & " " & quoted form of "{SERVER}" '
                '& " --open >/dev/null 2>&1 &"\n'
                'end run\n'
            )
            source = Path(fh.name)
        try:
            run(["osacompile", "-o", str(target), str(source)])
        except (OSError, subprocess.CalledProcessError):
            print("  ! osacompile failed; falling back to a .command launcher")
            target = desktop / "JobSearch.command"
            target.write_text(
                f'#!/bin/zsh\ncd "{ROOT}"\n"{PYTHON}" "{SERVER}" --open\n',
                encoding="utf-8",
            )
            target.chmod(0o755)
        finally:
            source.unlink(missing_ok=True)
        print(f"  Created {target}  (double-click to start)")

    else:
        target = desktop / "JobSearch.desktop"
        target.write_text(
            "[Desktop Entry]\n"
            "Version=1.0\n"
            "Type=Application\n"
            "Name=JobSearch\n"
            "Comment=Local job search dashboard\n"
            f"Exec=\"{PYTHON}\" \"{SERVER}\" --open\n"
            f"Path={ROOT}\n"
            "Terminal=false\n"
            "Categories=Development;\n",
            encoding="utf-8",
        )
        target.chmod(0o755)
        try:
            subprocess.run(
                ["gio", "set", str(target), "metadata::trusted", "true"],
                capture_output=True, timeout=5,
            )
        except (OSError, subprocess.SubprocessError):
            pass
        print(f"  Created {target}  (double-click to start)")
    return target


def ask(question: str, default_yes: bool = True) -> bool:
    suffix = "[Y/n]" if default_yes else "[y/N]"
    try:
        answer = input(f"{question} {suffix}: ").strip().lower()
    except EOFError:
        answer = ""
    if not answer:
        return default_yes
    return answer in ("y", "yes")


def main() -> int:
    parser = argparse.ArgumentParser(description="Install JobSearch")
    parser.add_argument("--yes", action="store_true", help="accept the shortcut prompt")
    parser.add_argument("--no-shortcut", action="store_true", help="skip the shortcut prompt")
    parser.add_argument("--skip-browser", action="store_true", help="skip Chromium download")
    args = parser.parse_args()

    print(f"\nJobSearch installer — {platform.system()} {platform.release()}")
    print(f"Project: {ROOT}\n")

    ensure_venv()
    install_dependencies(args.skip_browser)

    if args.no_shortcut:
        print("\nSkipping desktop shortcut (--no-shortcut).")
    elif args.yes or ask("Create a desktop shortcut that starts JobSearch?", True):
        try:
            create_shortcut()
        except Exception as exc:  # noqa: BLE001 - installer should never hard-fail here
            print(f"  ! Could not create shortcut: {exc}")
            print(f"  You can still start it with: \"{PYTHON}\" \"{SERVER}\" --open")
    else:
        print("\nNo shortcut created.")

    step("Done")
    print("  Start:  double-click the desktop shortcut")
    print("  Browser opens automatically at http://127.0.0.1:8000")
    print("  Stop:   python stop_server.py")
    print("  First launch asks you to complete Setup profile.\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
