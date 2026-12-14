"""Shared API request/response helpers."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field

import normalization
import workspaces


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str,
                 details: dict | None = None):
        super().__init__(message)
        self.status = int(status)
        self.code = code
        self.message = message
        self.details = details or {}

    def payload(self) -> dict:
        body = {"ok": False, "error": self.message, "code": self.code}
        if self.details:
            body["details"] = self.details
        return body


@dataclass
class RequestContext:
    method: str
    path: str
    query: dict[str, list[str]] = field(default_factory=dict)
    body: dict = field(default_factory=dict)
    headers: dict = field(default_factory=dict)
    conn: sqlite3.Connection | None = None
    workspace_id: str | None = None
    path_params: dict = field(default_factory=dict)

    def query_one(self, key: str, default: str = "") -> str:
        values = self.query.get(key) or []
        return str(values[0]) if values else default


def require_object(value, name: str = "body") -> dict:
    if not isinstance(value, dict):
        raise ApiError(400, "INVALID_BODY", f"{name} must be a JSON object")
    return value


def optional_str(data: dict, key: str, default: str = "", max_len: int = 500) -> str:
    value = data.get(key, default)
    if value is None:
        return default
    if not isinstance(value, (str, int, float)):
        raise ApiError(400, "INVALID_FIELD", f"{key} must be a string",
                       {"field": key})
    return normalization.strip_text(value, max_len)


def require_str(data: dict, key: str, max_len: int = 500) -> str:
    value = optional_str(data, key, "", max_len)
    if not value:
        raise ApiError(400, "MISSING_FIELD", f"{key} is required", {"field": key})
    return value


def optional_bool(data: dict, key: str, default: bool = False) -> bool:
    value = data.get(key, default)
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        if value.lower() in ("true", "1", "yes", "on"):
            return True
        if value.lower() in ("false", "0", "no", "off"):
            return False
    raise ApiError(400, "INVALID_FIELD", f"{key} must be a boolean",
                   {"field": key})


def optional_int(data: dict, key: str, default: int, minimum: int, maximum: int) -> int:
    value = data.get(key, default)
    if isinstance(value, bool):
        raise ApiError(400, "INVALID_FIELD", f"{key} must be an integer",
                       {"field": key})
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ApiError(400, "INVALID_FIELD", f"{key} must be an integer",
                       {"field": key}) from None
    if number < minimum or number > maximum:
        raise ApiError(
            400, "INVALID_FIELD",
            f"{key} must be between {minimum} and {maximum}",
            {"field": key, "min": minimum, "max": maximum},
        )
    return number


def resolve_workspace(ctx: RequestContext) -> str:
    if ctx.conn is None:
        raise ApiError(500, "NO_DATABASE", "Database connection is unavailable")
    requested = (
        ctx.headers.get("x-workspace-id")
        or ctx.headers.get("X-Workspace-Id")
        or ctx.query_one("workspace_id")
        or (ctx.body.get("workspace_id") if isinstance(ctx.body, dict) else "")
    )
    try:
        ctx.workspace_id = workspaces.resolve_workspace_id(ctx.conn, requested)
    except workspaces.WorkspaceNotFound:
        raise ApiError(404, "WORKSPACE_NOT_FOUND", "Workspace not found") from None
    return ctx.workspace_id


def require_workspace_entity(
    ctx: RequestContext, table: str, entity_id: str
) -> sqlite3.Row:
    """Fetch a tenant-owned row and enforce workspace ownership."""
    allowed_tables = {
        "accounts", "contacts", "signals", "activities", "products", "icps",
        "campaigns", "suppressions", "skills", "workspace_documents",
        "research_jobs", "review_queue", "saved_views", "notifications",
    }
    if table not in allowed_tables:
        raise ApiError(500, "INVALID_ENTITY", "Unsupported entity")
    if ctx.conn is None:
        raise ApiError(500, "NO_DATABASE", "Database connection is unavailable")
    workspace_id = ctx.workspace_id or resolve_workspace(ctx)
    row = ctx.conn.execute(
        f"SELECT * FROM {table} WHERE id = ? AND workspace_id = ?",
        (entity_id, workspace_id),
    ).fetchone()
    if not row:
        raise ApiError(404, "NOT_FOUND", f"{table[:-1].capitalize()} not found")
    return row
