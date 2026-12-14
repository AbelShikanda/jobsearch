"""Persist the last-seen app version and notify workspaces after upgrades.

The server records the running version at startup.  When ``config.APP_VERSION``
differs from the previously recorded version, LeadForge inserts a notification
into each active workspace.  The UI only offers the update in Settings; nothing
is reloaded, activated, or discarded without the user choosing it.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import config
import normalization

BASE_DIR = Path(__file__).resolve().parent
STATE_PATH = BASE_DIR / "profile" / "app_version.json"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def read_state() -> dict:
    try:
        raw = STATE_PATH.read_text(encoding="utf-8")
    except OSError:
        return {}
    try:
        data = json.loads(raw)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def write_state(state: dict) -> None:
    try:
        STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        STATE_PATH.write_text(
            json.dumps(state, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    except OSError:
        # Version history must never prevent the server from starting.
        pass


def _notify_workspaces(conn, previous: str, current: str) -> int:
    now = normalization.utc_now_iso()
    rows = conn.execute(
        "SELECT id FROM workspaces WHERE archived_at IS NULL ORDER BY created_at"
    ).fetchall()
    created = 0
    title = f"LeadForge upgraded to {current}"
    body = (
        f"LeadForge was upgraded from {previous} to {current} on startup. "
        "Open Settings → App & Updates to apply the update when you are ready."
    )
    for row in rows:
        try:
            conn.execute(
                "INSERT INTO notifications "
                "(id, workspace_id, type, title, body, link, created_at) "
                "VALUES (?,?,?,?,?,?,?)",
                (
                    normalization.new_id(),
                    row["id"],
                    "app_update",
                    title,
                    body,
                    "/settings?section=app",
                    now,
                ),
            )
            created += 1
        except Exception:  # noqa: BLE001 - notification is best effort
            continue
    if created:
        try:
            conn.commit()
        except Exception:  # noqa: BLE001
            pass
    return created


def record_startup(conn) -> dict:
    """Record the running version and notify active workspaces on change."""
    current = str(config.APP_VERSION or "").strip()
    state = read_state()
    previous = str(state.get("version") or "").strip()
    upgraded = bool(previous and current and previous != current)
    notifications_created = 0
    if upgraded and str(state.get("notified_version") or "") != current:
        notifications_created = _notify_workspaces(conn, previous, current)
    now = _utc_now()
    new_state = {
        "version": current,
        "previous_version": previous or current,
        "notified_version": (
            current
            if upgraded and (
                notifications_created > 0
                or str(state.get("notified_version") or "") == current
            )
            else str(state.get("notified_version") or "")
        ),
        "startup_upgraded": upgraded,
        "upgraded_at": now if upgraded else str(state.get("upgraded_at") or ""),
        "recorded_at": now,
    }
    write_state(new_state)
    return {**new_state, "notifications_created": notifications_created}


def info() -> dict:
    state = read_state()
    return {
        "version": config.APP_VERSION,
        "previous_version": str(state.get("previous_version") or ""),
        "notified_version": str(state.get("notified_version") or ""),
        "startup_upgraded": bool(state.get("startup_upgraded")),
        "upgraded_at": str(state.get("upgraded_at") or ""),
        "recorded_at": str(state.get("recorded_at") or ""),
    }
