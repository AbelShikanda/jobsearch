#!/usr/bin/env python3
"""Update LeadForge version references for semantic-release.

Usage:
    python scripts/set_app_version.py 2.2.0

The release workflow runs this through @semantic-release/exec before the release
commit is created. Pass ``--root`` to test against another directory.
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

SEMVER_RE = re.compile(
    r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$"
)
LABEL_RE = re.compile(
    r"\bLeadForge \d+\.\d+(?:\.\d+)?"
    r"(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?\b"
)
CONFIG_RE = re.compile(r'(?m)^APP_VERSION = "[^"]*"$')


def _replace(path: Path, pattern: re.Pattern[str], replacement: str) -> int:
    text = path.read_text(encoding="utf-8")
    updated, count = pattern.subn(replacement, text)
    if count:
        path.write_text(updated, encoding="utf-8")
    return count


def update_version(root: str | Path, version: str) -> dict[str, int]:
    """Update config.py plus public version labels under ``root``."""
    clean = str(version).strip().lstrip("v")
    if not SEMVER_RE.match(clean):
        raise ValueError(f"Invalid semantic version: {version!r}")

    root_path = Path(root)
    config_path = root_path / "config.py"
    if not config_path.exists():
        raise ValueError(f"config.py not found under {root_path}")

    config_count = _replace(
        config_path, CONFIG_RE, f'APP_VERSION = "{clean}"'
    )
    if config_count != 1:
        raise ValueError(
            f"Expected exactly one APP_VERSION line in {config_path}, found {config_count}"
        )

    updated: dict[str, int] = {"config.py": config_count}
    for relative in ("README.md", "site/index.html"):
        path = root_path / relative
        if not path.exists():
            continue
        count = _replace(path, LABEL_RE, f"LeadForge {clean}")
        if count:
            updated[relative] = count
    return updated


def main() -> int:
    parser = argparse.ArgumentParser(description="Update LeadForge version references")
    parser.add_argument("version", help="New semantic version, e.g. 2.2.0")
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="Repository root (defaults to the parent of scripts/)",
    )
    args = parser.parse_args()
    try:
        updated = update_version(args.root, args.version)
    except ValueError as exc:
        parser.error(str(exc))
    print(f"LeadForge version set to {args.version.lstrip('v')}:")
    for name, count in updated.items():
        print(f"  {name}: {count} reference(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
