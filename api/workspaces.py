"""Workspace API handlers."""
from __future__ import annotations

from api.common import RequestContext, resolve_workspace


def list_workspaces(ctx: RequestContext) -> dict:
    if ctx.conn is None:
        return {"ok": False, "error": "Database connection is unavailable"}
    resolve_workspace(ctx)
    rows = ctx.conn.execute(
        "SELECT w.id, w.name, w.slug, w.owner_name, w.owner_email, w.currency, "
        "w.timezone, w.created_at, w.updated_at, "
        "(SELECT COUNT(*) FROM accounts a WHERE a.workspace_id = w.id) AS account_count "
        "FROM workspaces w ORDER BY w.created_at ASC"
    ).fetchall()
    return {
        "ok": True,
        "workspaces": [dict(row) for row in rows],
        "current_workspace_id": ctx.workspace_id,
    }
