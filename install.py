#!/usr/bin/env python3
"""
Cross-platform installer for LeadForge (Windows / macOS / Linux).

    python install.py

Creates the virtual environment, installs dependencies and the scraper browser,
then asks whether to add a branded LeadForge shortcut. The shortcut starts the
server in the background, opens the local app, and shows no command window.
The web app also prompts to install the PWA to the desktop/taskbar or Home
Screen the first time it is opened in a supported browser.

Non-interactive flags (useful for CI / testing):
    python install.py --yes --no-shortcut --skip-browser
    python install.py --shortcut-only --yes
"""
from __future__ import annotations

import argparse
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / "venv"
IS_WINDOWS = os.name == "nt"
PYTHON = VENV / ("Scripts/python.exe" if IS_WINDOWS else "bin/python")
PYTHONW = VENV / "Scripts/pythonw.exe" if IS_WINDOWS else PYTHON
SERVER = ROOT / "web_app.py"
ICON_DIR = ROOT / "web" / "assets" / "icons"
ICON_ICO = ICON_DIR / "leadforge.ico"
ICON_PNG = ICON_DIR / "leadforge-512.png"
ICON_ICNS = ICON_DIR / "leadforge.icns"
LEGACY_NAMES = (
    "JobSearch.vbs",
    "JobSearch.lnk",
    "JobSearch.app",
    "JobSearch.command",
    "JobSearch.desktop",
)


def app_version() -> str:
    try:
        text = (ROOT / "config.py").read_text(encoding="utf-8")
    except OSError:
        return "1.0.0"
    match = re.search(r'^APP_VERSION = "([^"]+)"', text, re.MULTILINE)
    return match.group(1) if match else "1.0.0"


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


def _remove_path(path: Path) -> None:
    try:
        if path.is_dir():
            shutil.rmtree(path)
        elif path.exists():
            path.unlink()
    except OSError:
        pass


def remove_legacy_shortcuts(desktop: Path) -> None:
    """Remove the old JobSearch launcher so only LeadForge remains."""
    for name in LEGACY_NAMES:
        _remove_path(desktop / name)
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        if appdata:
            programs = Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
            for name in LEGACY_NAMES:
                _remove_path(programs / name)
    elif sys.platform.startswith("linux"):
        _remove_path(Path.home() / ".local" / "share" / "applications" / "JobSearch.desktop")


def _ps_quote(value: str) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def _windows_shortcut(shortcut_path: Path, target: Path, arguments: str) -> None:
    script = (
        "$ws = New-Object -ComObject WScript.Shell\n"
        f"$s = $ws.CreateShortcut({_ps_quote(str(shortcut_path))})\n"
        f"$s.TargetPath = {_ps_quote(str(target))}\n"
        f"$s.Arguments = {_ps_quote(arguments)}\n"
        f"$s.WorkingDirectory = {_ps_quote(str(ROOT))}\n"
        f"$s.IconLocation = {_ps_quote(str(ICON_ICO) + ',0')}\n"
        f"$s.Description = {_ps_quote('LeadForge ' + app_version() + ' - local sales intelligence')}\n"
        "$s.WindowStyle = 7\n"
        "$s.Save()\n"
    )
    with tempfile.NamedTemporaryFile("w", suffix=".ps1", delete=False, encoding="utf-8") as fh:
        fh.write(script)
        source = Path(fh.name)
    try:
        run(
            [
                "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-File", str(source),
            ]
        )
    finally:
        source.unlink(missing_ok=True)


def create_shortcut() -> Path:
    """Create a branded LeadForge launcher that hides the console."""
    step("LeadForge desktop shortcut")
    desktop = desktop_dir()
    remove_legacy_shortcuts(desktop)

    if sys.platform == "win32":
        target = desktop / "LeadForge.lnk"
        launcher = PYTHONW if PYTHONW.exists() else PYTHON
        arguments = f'"{SERVER}" --open'
        _windows_shortcut(target, launcher, arguments)
        appdata = os.environ.get("APPDATA")
        if appdata:
            programs = Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
            if programs.exists():
                try:
                    _windows_shortcut(programs / "LeadForge.lnk", launcher, arguments)
                except Exception:  # noqa: BLE001 - Start Menu is a convenience
                    pass
        print(f"  Created {target}  (LeadForge icon, double-click to start)")

    elif sys.platform == "darwin":
        target = desktop / "LeadForge.app"
        contents = target / "Contents"
        macos_dir = contents / "MacOS"
        resources = contents / "Resources"
        macos_dir.mkdir(parents=True, exist_ok=True)
        resources.mkdir(parents=True, exist_ok=True)
        executable = macos_dir / "LeadForge"
        executable.write_text(
            f'#!/bin/zsh\ncd "{ROOT}"\nexec "{PYTHON}" "{SERVER}" --open\n',
            encoding="utf-8",
        )
        executable.chmod(0o755)
        version = app_version()
        plist = f'''<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>LeadForge</string>
  <key>CFBundleDisplayName</key><string>LeadForge</string>
  <key>CFBundleIdentifier</key><string>com.leadforge.local</string>
  <key>CFBundleExecutable</key><string>LeadForge</string>
  <key>CFBundleIconFile</key><string>leadforge</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleVersion</key><string>{version}</string>
  <key>CFBundleShortVersionString</key><string>{version}</string>
  <key>LSMinimumSystemVersion</key><string>10.13</string>
</dict>
</plist>
'''
        (contents / "Info.plist").write_text(plist, encoding="utf-8")
        if ICON_ICNS.exists():
            shutil.copyfile(ICON_ICNS, resources / "leadforge.icns")
        print(f"  Created {target}  (LeadForge icon, double-click to start)")

    else:
        target = desktop / "LeadForge.desktop"
        content = (
            "[Desktop Entry]\n"
            "Version=1.0\n"
            "Type=Application\n"
            "Name=LeadForge\n"
            f"Comment=LeadForge {app_version()} - local sales intelligence\n"
            f"Exec=\"{PYTHON}\" \"{SERVER}\" --open\n"
            f"Path={ROOT}\n"
            f"Icon={ICON_PNG}\n"
            "Terminal=false\n"
            "Categories=Office;Development;\n"
            "StartupWMClass=LeadForge\n"
        )
        target.write_text(content, encoding="utf-8")
        target.chmod(0o755)
        apps_dir = Path.home() / ".local" / "share" / "applications"
        if apps_dir.exists():
            try:
                menu_target = apps_dir / "leadforge.desktop"
                menu_target.write_text(content, encoding="utf-8")
                menu_target.chmod(0o755)
            except OSError:
                pass
        try:
            subprocess.run(
                ["gio", "set", str(target), "metadata::trusted", "true"],
                capture_output=True, timeout=5,
            )
        except (OSError, subprocess.SubprocessError):
            pass
        print(f"  Created {target}  (LeadForge icon, double-click to start)")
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
    parser = argparse.ArgumentParser(description="Install LeadForge")
    parser.add_argument("--yes", action="store_true", help="accept the shortcut prompt")
    parser.add_argument("--no-shortcut", action="store_true", help="skip the shortcut prompt")
    parser.add_argument("--skip-browser", action="store_true", help="skip Chromium download")
    parser.add_argument(
        "--shortcut-only",
        action="store_true",
        help="only create/update the LeadForge shortcut (skip venv and dependencies)",
    )
    args = parser.parse_args()
    print(f"\nLeadForge installer - {platform.system()} {platform.release()}")
    print(f"Project: {ROOT}\n")

    if not args.shortcut_only:
        ensure_venv()
        install_dependencies(args.skip_browser)

    if args.no_shortcut:
        print("\nSkipping desktop shortcut (--no-shortcut).")
    elif args.yes or ask("Add the LeadForge launcher to your Desktop?", True):
        try:
            create_shortcut()
            print("  Tip: the first browser launch prompts to install LeadForge as an app for your taskbar/Home Screen.")
            print("  You can also install or update the app from Settings > App & Updates.")
        except Exception as exc:  # noqa: BLE001 - installer should never hard-fail here
            print(f"  ! Could not create shortcut: {exc}")
            print(f"  You can still start it with: \"{PYTHON}\" \"{SERVER}\" --open")
    else:
        print("\nNo shortcut created.")

    step("Done")
    print("  Start:  LeadForge desktop shortcut, or double-click the installed PWA")
    print("  Browser opens automatically at http://127.0.0.1:8000")
    print("  Stop:   python stop_server.py")
    print("  Update: Settings > App & Updates (only applied when you choose)\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
