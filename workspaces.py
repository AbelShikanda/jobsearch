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


def list_workspaces(conn: sqlite3.Connection, include_archived: bool = True) -> list[dict]:
    where = "" if include_archived else "WHERE archived_at IS NULL"
    rows = conn.execute(
        "SELECT * FROM workspaces " + where + " ORDER BY is_default DESC, created_at ASC"
    ).fetchall()
    return [dict(row) for row in rows]


def _unique_slug(conn: sqlite3.Connection, desired: str) -> str:
    base = normalization.slugify(desired)
    candidate = base
    suffix = 2
    while conn.execute(
        "SELECT 1 FROM workspaces WHERE slug = ?", (candidate,)
    ).fetchone():
        candidate = f"{base}-{suffix}"
        suffix += 1
    return candidate


def create_workspace(
    conn: sqlite3.Connection,
    *,
    name: str,
    description: str = "",
    icon: str = "briefcase",
    color: str = "amber",
    owner_name: str = "",
    owner_email: str = "",
    sender_name: str = "",
    sender_email: str = "",
    currency: str = "KES",
    timezone: str = "Africa/Nairobi",
    default_location: str = "",
    is_default: bool = False,
) -> dict:
    clean_name = normalization.strip_text(name, 120)
    if not clean_name:
        raise ValueError("Workspace name is required")
    workspace_id = normalization.new_id()
    slug = _unique_slug(conn, clean_name)
    now = normalization.utc_now_iso()
    with database_transaction(conn):
        if is_default:
            conn.execute(
                "UPDATE workspaces SET is_default = 0, updated_at = ? "
                "WHERE is_default = 1",
                (now,),
            )
        conn.execute(
            "INSERT INTO workspaces (id, name, slug, owner_name, owner_email, "
            "currency, timezone, description, icon, color, sender_name, "
            "sender_email, default_location, is_default, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                workspace_id,
                clean_name,
                slug,
                normalization.strip_text(owner_name, 120),
                normalization.strip_text(owner_email, 254),
                normalization.strip_text(currency, 8) or "KES",
                normalization.strip_text(timezone, 80) or "Africa/Nairobi",
                normalization.strip_text(description, 1000),
                normalization.strip_text(icon, 40) or "briefcase",
                normalization.strip_text(color, 30) or "amber",
                normalization.strip_text(sender_name, 120),
                normalization.strip_text(sender_email, 254),
                normalization.strip_text(default_location, 180),
                1 if is_default else 0,
                now,
                now,
            ),
        )
    return dict(get_workspace(conn, workspace_id))


def update_workspace(conn: sqlite3.Connection, workspace_id: str, payload: dict) -> dict:
    current = get_workspace(conn, workspace_id)
    if not current:
        raise WorkspaceNotFound(workspace_id)
    data = dict(current)
    now = normalization.utc_now_iso()

    def value(key: str, max_len: int, default=None):
        if key not in payload:
            return data.get(key) if default is None else default
        return normalization.strip_text(payload.get(key), max_len)

    with database_transaction(conn):
        if payload.get("is_default"):
            conn.execute(
                "UPDATE workspaces SET is_default = 0, updated_at = ? "
                "WHERE is_default = 1 AND id <> ?",
                (now, workspace_id),
            )
        conn.execute(
            "UPDATE workspaces SET name = ?, owner_name = ?, owner_email = ?, "
            "currency = ?, timezone = ?, description = ?, icon = ?, color = ?, "
            "sender_name = ?, sender_email = ?, default_location = ?, "
            "is_default = ?, updated_at = ? WHERE id = ?",
            (
                value("name", 120) or data["name"],
                value("owner_name", 120),
                value("owner_email", 254),
                value("currency", 8) or "KES",
                value("timezone", 80) or "Africa/Nairobi",
                value("description", 1000),
                value("icon", 40) or "briefcase",
                value("color", 30) or "amber",
                value("sender_name", 120),
                value("sender_email", 254),
                value("default_location", 180),
                1 if payload.get("is_default", data.get("is_default")) else 0,
                now,
                workspace_id,
            ),
        )
    return dict(get_workspace(conn, workspace_id))


def archive_workspace(conn: sqlite3.Connection, workspace_id: str,
                      archived: bool = True) -> dict:
    current = get_workspace(conn, workspace_id)
    if not current:
        raise WorkspaceNotFound(workspace_id)
    if current["slug"] == DEFAULT_WORKSPACE_SLUG:
        raise ValueError("The default workspace cannot be archived")
    now = normalization.utc_now_iso()
    conn.execute(
        "UPDATE workspaces SET archived_at = ?, updated_at = ? WHERE id = ?",
        (now if archived else None, now, workspace_id),
    )
    return dict(get_workspace(conn, workspace_id))


def seed_demo_icp(conn: sqlite3.Connection) -> dict | None:
    """Give the default workspace one ready-to-use ICP for campaign testing.

    This runs only from the real server startup path, never inside migrations
    or tests.  It is skipped when the workspace already has any ICP, so it
    never overwrites the user's own configuration.
    """
    workspace_id = ensure_default_workspace(conn)
    already_seeded = conn.execute(
        "SELECT 1 FROM activities WHERE workspace_id = ? AND type = 'demo_seed' "
        "LIMIT 1",
        (workspace_id,),
    ).fetchone()
    if already_seeded:
        return None
    existing = conn.execute(
        "SELECT COUNT(*) FROM icps WHERE workspace_id = ?", (workspace_id,)
    ).fetchone()[0]
    if existing:
        return None

    icp_id = normalization.new_id()
    now = normalization.utc_now_iso()
    categories = [
        "logistics", "retail", "professional services",
        "creative agency", "medical supply store",
    ]
    locations = ["Nairobi", "Mombasa", "Kisumu"]
    signals = ["hiring", "expansion", "technology adoption"]
    disqualifiers = ["recruitment agency", "competitor", "outside Kenya"]
    conn.execute(
        "INSERT INTO icps (id, workspace_id, name, name_norm, categories, "
        "locations, signals, disqualifiers, qualification_threshold, "
        "is_default, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            icp_id,
            workspace_id,
            "DEMO — Nairobi service businesses",
            normalization.normalize_name("DEMO — Nairobi service businesses"),
            normalization.json_dumps(categories),
            normalization.json_dumps(locations),
            normalization.json_dumps(signals),
            normalization.json_dumps(disqualifiers),
            45,
            1,
            now,
            now,
        ),
    )
    import database  # local import to avoid the workspaces/database cycle

    database.record_activity(
        conn,
        workspace_id,
        "demo_seed",
        subject="Demo ICP created for campaign testing",
        body=(
            "A default demo ICP was added because this workspace had none. "
            "Use it in Discover Businesses or edit it to match your market."
        ),
    )
    return {
        "id": icp_id,
        "name": "DEMO — Nairobi service businesses",
        "categories": categories,
        "locations": locations,
    }


def workspace_stats(conn: sqlite3.Connection, workspace_id: str) -> dict:
    def count(sql: str, *values) -> int:
        row = conn.execute(sql, values).fetchone()
        return int(row[0] if row else 0)

    return {
        "accounts": count(
            "SELECT COUNT(*) FROM accounts WHERE workspace_id = ?", workspace_id
        ),
        "contacts": count(
            "SELECT COUNT(*) FROM contacts WHERE workspace_id = ?", workspace_id
        ),
        "campaigns": count(
            "SELECT COUNT(*) FROM campaigns WHERE workspace_id = ?", workspace_id
        ),
        "products": count(
            "SELECT COUNT(*) FROM products WHERE workspace_id = ? AND active = 1",
            workspace_id,
        ),
        "skills": count(
            "SELECT COUNT(*) FROM skills WHERE workspace_id = ? AND active = 1",
            workspace_id,
        ),
        "documents": count(
            "SELECT COUNT(*) FROM workspace_documents WHERE workspace_id = ?",
            workspace_id,
        ),
        "icps": count(
            "SELECT COUNT(*) FROM icps WHERE workspace_id = ?", workspace_id
        ),
        "research_jobs": count(
            "SELECT COUNT(*) FROM research_jobs WHERE workspace_id = ?", workspace_id
        ),
        "awaiting_review": count(
            "SELECT COUNT(*) FROM review_queue WHERE workspace_id = ? "
            "AND status = 'pending'",
            workspace_id,
        ),
    }


def resolve_workspace_id(
    conn: sqlite3.Connection, requested: str | None = None
) -> str:
    if requested is None or normalization.strip_text(requested) == "":
        row = conn.execute(
            "SELECT id FROM workspaces WHERE is_default = 1 "
            "AND archived_at IS NULL ORDER BY updated_at DESC LIMIT 1"
        ).fetchone()
        return row[0] if row else ensure_default_workspace(conn)
    requested = normalization.strip_text(requested)
    row = conn.execute(
        "SELECT id, archived_at FROM workspaces WHERE id = ? OR slug = ?",
        (requested, requested),
    ).fetchone()
    if not row:
        raise WorkspaceNotFound(requested)
    if row["archived_at"]:
        raise WorkspaceNotFound(requested)
    return row[0]


def database_transaction(conn: sqlite3.Connection):
    """Local import wrapper so workspaces stays independent of database.py."""
    import database

    return database.transaction(conn)
