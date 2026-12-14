"""Workspace CRUD, switching, and workspace-level statistics."""
from __future__ import annotations

import sqlite3

import normalization
import workspaces
from api.common import (
    ApiError,
    RequestContext,
    optional_bool,
    optional_str,
    require_object,
    require_str,
    resolve_workspace,
)


def _workspace_payload(ctx: RequestContext, row: sqlite3.Row | dict) -> dict:
    data = dict(row)
    data["is_default"] = bool(data.get("is_default"))
    data["archived"] = bool(data.get("archived_at"))
    data["stats"] = workspaces.workspace_stats(ctx.conn, data["id"])
    return data


def list_workspaces(ctx: RequestContext) -> dict:
    if ctx.conn is None:
        raise ApiError(500, "NO_DATABASE", "Database connection is unavailable")
    resolve_workspace(ctx)
    rows = workspaces.list_workspaces(ctx.conn)
    return {
        "ok": True,
        "workspaces": [_workspace_payload(ctx, row) for row in rows],
        "current_workspace_id": ctx.workspace_id,
    }


def create_workspace(ctx: RequestContext) -> tuple[int, dict]:
    payload = require_object(ctx.body)
    name = require_str(payload, "name", 120)
    try:
        row = workspaces.create_workspace(
            ctx.conn,
            name=name,
            description=optional_str(payload, "description", "", 1000),
            icon=optional_str(payload, "icon", "briefcase", 40),
            color=optional_str(payload, "color", "amber", 30),
            owner_name=optional_str(payload, "owner_name", "", 120),
            owner_email=optional_str(payload, "owner_email", "", 254),
            sender_name=optional_str(payload, "sender_name", "", 120),
            sender_email=optional_str(payload, "sender_email", "", 254),
            currency=optional_str(payload, "currency", "KES", 8),
            timezone=optional_str(payload, "timezone", "Africa/Nairobi", 80),
            default_location=optional_str(payload, "default_location", "", 180),
            is_default=optional_bool(payload, "is_default", False),
        )
    except ValueError as exc:
        raise ApiError(400, "INVALID_FIELD", str(exc)) from exc
    return 201, {"ok": True, "workspace": _workspace_payload(ctx, row)}


def get_workspace(ctx: RequestContext) -> dict:
    resolve_workspace(ctx)
    row = workspaces.get_workspace(ctx.conn, ctx.path_params["id"])
    if not row:
        raise ApiError(404, "NOT_FOUND", "Workspace not found")
    return {"ok": True, "workspace": _workspace_payload(ctx, row)}


def update_workspace(ctx: RequestContext) -> dict:
    payload = require_object(ctx.body)
    try:
        row = workspaces.update_workspace(
            ctx.conn, ctx.path_params["id"], payload
        )
    except workspaces.WorkspaceNotFound:
        raise ApiError(404, "NOT_FOUND", "Workspace not found") from None
    except ValueError as exc:
        raise ApiError(400, "INVALID_FIELD", str(exc)) from exc
    return {"ok": True, "workspace": _workspace_payload(ctx, row)}


def archive_workspace(ctx: RequestContext) -> dict:
    try:
        row = workspaces.archive_workspace(
            ctx.conn, ctx.path_params["id"], archived=True
        )
    except workspaces.WorkspaceNotFound:
        raise ApiError(404, "NOT_FOUND", "Workspace not found") from None
    except ValueError as exc:
        raise ApiError(400, "INVALID_ACTION", str(exc)) from exc
    return {"ok": True, "workspace": _workspace_payload(ctx, row)}


def restore_workspace(ctx: RequestContext) -> dict:
    try:
        row = workspaces.archive_workspace(
            ctx.conn, ctx.path_params["id"], archived=False
        )
    except workspaces.WorkspaceNotFound:
        raise ApiError(404, "NOT_FOUND", "Workspace not found") from None
    except ValueError as exc:
        raise ApiError(400, "INVALID_ACTION", str(exc)) from exc
    return {"ok": True, "workspace": _workspace_payload(ctx, row)}


def switch_workspace(ctx: RequestContext) -> dict:
    """Validate a workspace switch.  The client persists the active id."""
    payload = require_object(ctx.body) if ctx.body else {}
    requested = (
        normalization.strip_text(payload.get("workspace_id"), 100)
        or normalization.strip_text(ctx.path_params.get("id"), 100)
    )
    if not requested:
        raise ApiError(400, "MISSING_FIELD", "workspace_id is required",
                       {"field": "workspace_id"})
    try:
        workspace_id = workspaces.resolve_workspace_id(ctx.conn, requested)
    except workspaces.WorkspaceNotFound:
        raise ApiError(404, "WORKSPACE_NOT_FOUND", "Workspace not found") from None
    row = workspaces.get_workspace(ctx.conn, workspace_id)
    return {"ok": True, "workspace": _workspace_payload(ctx, row)}


def overview_stats(ctx: RequestContext) -> dict:
    resolve_workspace(ctx)
    return {
        "ok": True,
        "workspace_id": ctx.workspace_id,
        "stats": normalize_stats(workspaces.workspace_stats(ctx.conn, ctx.workspace_id)),
    }


def normalize_stats(stats: dict) -> dict:
    return {key: int(value or 0) for key, value in stats.items()}
