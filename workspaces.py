"""Workspace domain helpers.

LeadForge is local-first and single-user, but every tenant-owned record is
still scoped to a workspace.  The default workspace is created deterministically
so that legacy data and new data share one stable identifier.
"""
from __future__ import annotations

import sqlite3
import uuid

import config
import normalization

DEFAULT_WORKSPACE_SLUG = "default"
DEFAULT_WORKSPACE_ID = str(
    uuid.uuid5(uuid.NAMESPACE_URL, "leadforge/local/default-workspace")
)


class WorkspaceNotFound(LookupError):
    pass


def _profile() -> dict:
    try:
        return dict(getattr(config, "PROFILE", {}) or {})
    except Exception:  # pragma: no cover - defensive only
        return {}


def ensure_default_workspace(conn: sqlite3.Connection) -> str:
    row = conn.execute(
        "SELECT id FROM workspaces WHERE slug = ?",
        (DEFAULT_WORKSPACE_SLUG,),
    ).fetchone()
    if row:
        return row[0]

    now = normalization.utc_now_iso()
    profile = _profile()
    try:
        conn.execute(
            "INSERT INTO workspaces (id, name, slug, owner_name, owner_email, "
            "currency, timezone, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (
                DEFAULT_WORKSPACE_ID,
                "Default Workspace",
                DEFAULT_WORKSPACE_SLUG,
                normalization.strip_text(profile.get("name")),
                normalization.strip_text(profile.get("email")),
                "KES",
                "Africa/Nairobi",
                now,
                now,
            ),
        )
    except sqlite3.IntegrityError:
        # A concurrent first request created it first.  Reuse that row.
        row = conn.execute(
            "SELECT id FROM workspaces WHERE slug = ?",
            (DEFAULT_WORKSPACE_SLUG,),
        ).fetchone()
        if row:
            return row[0]
        raise
    return DEFAULT_WORKSPACE_ID


def get_workspace(conn: sqlite3.Connection, workspace_id: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM workspaces WHERE id = ?", (workspace_id,)
    ).fetchone()


def list_workspaces(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        "SELECT id, name, slug, owner_name, owner_email, currency, timezone, "
        "created_at, updated_at FROM workspaces ORDER BY created_at ASC"
    ).fetchall()
    return [dict(row) for row in rows]


def resolve_workspace_id(
    conn: sqlite3.Connection, requested: str | None = None
) -> str:
    if requested is None or normalization.strip_text(requested) == "":
        return ensure_default_workspace(conn)
    requested = normalization.strip_text(requested)
    row = conn.execute(
        "SELECT id FROM workspaces WHERE id = ? OR slug = ?",
        (requested, requested),
    ).fetchone()
    if not row:
        raise WorkspaceNotFound(requested)
    return row[0]
