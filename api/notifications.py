"""Workspace notifications used by the topbar and settings preferences."""
from __future__ import annotations

import normalization
from api.common import (
    ApiError,
    RequestContext,
    require_workspace_entity,
    resolve_workspace,
)


def list_notifications(ctx: RequestContext) -> dict:
    workspace_id = resolve_workspace(ctx)
    try:
        limit = max(1, min(int(ctx.query_one("limit", "30")), 100))
    except ValueError:
        limit = 30
    unread_only = ctx.query_one("unread") in ("1", "true", "yes")
    where = "workspace_id = ?" + (" AND read_at IS NULL" if unread_only else "")
    rows = ctx.conn.execute(
        f"SELECT * FROM notifications WHERE {where} "
        "ORDER BY created_at DESC LIMIT ?",
        (workspace_id, limit),
    ).fetchall()
    unread = ctx.conn.execute(
        "SELECT COUNT(*) FROM notifications WHERE workspace_id = ? "
        "AND read_at IS NULL", (workspace_id,),
    ).fetchone()[0]
    return {
        "ok": True,
        "notifications": [dict(row) for row in rows],
        "unread": int(unread),
    }


def mark_read(ctx: RequestContext) -> dict:
    resolve_workspace(ctx)
    row = require_workspace_entity(ctx, "notifications", ctx.path_params["id"])
    now = normalization.utc_now_iso()
    ctx.conn.execute(
        "UPDATE notifications SET read_at = COALESCE(read_at, ?) "
        "WHERE id = ? AND workspace_id = ?",
        (now, row["id"], ctx.workspace_id),
    )
    return {"ok": True, "notification_id": row["id"], "read_at": now}


def mark_all_read(ctx: RequestContext) -> dict:
    workspace_id = resolve_workspace(ctx)
    now = normalization.utc_now_iso()
    cursor = ctx.conn.execute(
        "UPDATE notifications SET read_at = ? WHERE workspace_id = ? "
        "AND read_at IS NULL", (now, workspace_id),
    )
    return {"ok": True, "updated": int(cursor.rowcount or 0)}


def delete_notification(ctx: RequestContext) -> dict:
    resolve_workspace(ctx)
    row = require_workspace_entity(ctx, "notifications", ctx.path_params["id"])
    ctx.conn.execute(
        "DELETE FROM notifications WHERE id = ? AND workspace_id = ?",
        (row["id"], ctx.workspace_id),
    )
    return {"ok": True, "deleted": row["id"]}
