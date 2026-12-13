"""Workspace setup APIs: products, ICPs, and campaigns.

Every write is scoped to the workspace resolved from the request.  Ownership is
checked again for item routes through :func:`api.common.require_workspace_entity`.
List and detail payloads decode the JSON columns so the browser never has to
guess whether a value is a string or a list.
"""
from __future__ import annotations

import re
import sqlite3

import database
import models
import normalization
from api.common import (
    ApiError,
    RequestContext,
    optional_bool,
    optional_int,
    optional_str,
    require_object,
    require_str,
    require_workspace_entity,
    resolve_workspace,
)

ICP_LIST_FIELDS = ("categories", "locations", "signals", "disqualifiers")
CAMPAIGN_PROVIDERS = ("openai", "serper", "brightdata", "google_places", "csv")
CAMPAIGN_TERMINAL_STATUSES = ("completed", "failed", "cancelled")


def _now() -> str:
    return normalization.utc_now_iso()


def _json_list(value) -> list[str]:
    parsed = normalization.json_loads(value, [])
    if not isinstance(parsed, list):
        return []
    return [normalization.strip_text(item, 300) for item in parsed if item]


def _string_list(
    value,
    key: str,
    *,
    max_items: int = 40,
    max_len: int = 120,
) -> list[str]:
    """Accept a JSON list or a comma/newline separated textarea value."""
    if value is None or value == "":
        return []
    if isinstance(value, str):
        parts = re.split(r"[\n,]+", value)
    elif isinstance(value, (list, tuple)):
        parts = list(value)
    else:
        raise ApiError(
            400, "INVALID_FIELD", f"{key} must be a list or comma-separated text",
            {"field": key},
        )

    result: list[str] = []
    seen: set[str] = set()
    for item in parts:
        if isinstance(item, (dict, list, tuple)):
            raise ApiError(
                400, "INVALID_FIELD", f"{key} must contain text values",
                {"field": key},
            )
        text = normalization.strip_text(item, max_len)
        if not text:
            continue
        folded = text.casefold()
        if folded in seen:
            continue
        seen.add(folded)
        result.append(text)
    if len(result) > max_items:
        raise ApiError(
            400, "INVALID_FIELD",
            f"{key} must contain at most {max_items} values",
            {"field": key, "max_items": max_items},
        )
    return result


def _product_row(row: sqlite3.Row | dict) -> dict:
    data = dict(row)
    data["features"] = _json_list(data.get("features"))
    data["active"] = bool(data.get("active"))
    return data


def _icp_row(row: sqlite3.Row | dict) -> dict:
    data = dict(row)
    for field in ICP_LIST_FIELDS:
        data[field] = _json_list(data.get(field))
    data["is_default"] = bool(data.get("is_default"))
    return data


def _campaign_row(row: sqlite3.Row | dict) -> dict:
    data = dict(row)
    data["providers"] = _json_list(data.get("providers"))
    config = normalization.json_loads(data.get("config"), {})
    data["config"] = config if isinstance(config, dict) else {}
    return data


def _get_product(ctx: RequestContext, product_id: str) -> dict:
    row = require_workspace_entity(ctx, "products", product_id)
    return _product_row(row)


def _get_icp(ctx: RequestContext, icp_id: str) -> dict:
    row = require_workspace_entity(ctx, "icps", icp_id)
    return _icp_row(row)


# ── products ────────────────────────────────────────────────────────────────

def list_products(ctx: RequestContext) -> dict:
    workspace_id = resolve_workspace(ctx)
    rows = ctx.conn.execute(
        "SELECT * FROM products WHERE workspace_id = ? "
        "ORDER BY active DESC, name COLLATE NOCASE ASC",
        (workspace_id,),
    ).fetchall()
    return {"ok": True, "products": [_product_row(row) for row in rows]}


def create_product(ctx: RequestContext) -> tuple[int, dict]:
    payload = require_object(ctx.body)
    workspace_id = resolve_workspace(ctx)
    name = require_str(payload, "name", 160)
    product_type = optional_str(payload, "type", "service", 20).lower()
    if product_type not in models.PRODUCT_TYPES:
        raise ApiError(
            400, "INVALID_FIELD",
            "type must be one of: " + ", ".join(models.PRODUCT_TYPES),
            {"field": "type"},
        )
    features = _string_list(payload.get("features"), "features")
    product_id = normalization.new_id()
    now = _now()
    ctx.conn.execute(
        "INSERT INTO products (id, workspace_id, name, name_norm, type, "
        "description, features, pricing, active, created_at, updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (
            product_id,
            workspace_id,
            name,
            normalization.normalize_name(name),
            product_type,
            optional_str(payload, "description", "", 3000),
            normalization.json_dumps(features),
            optional_str(payload, "pricing", "", 500),
            1 if optional_bool(payload, "active", True) else 0,
            now,
            now,
        ),
    )
    return 201, {"ok": True, "product": _get_product(ctx, product_id)}


def get_product(ctx: RequestContext) -> dict:
    return {"ok": True, "product": _get_product(ctx, ctx.path_params["id"])}


def update_product(ctx: RequestContext) -> dict:
    payload = require_object(ctx.body)
    current = require_workspace_entity(ctx, "products", ctx.path_params["id"])
    name = (
        require_str(payload, "name", 160)
        if "name" in payload else current["name"]
    )
    product_type = (
        optional_str(payload, "type", current["type"], 20).lower()
        if "type" in payload else current["type"]
    )
    if product_type not in models.PRODUCT_TYPES:
        raise ApiError(
            400, "INVALID_FIELD",
            "type must be one of: " + ", ".join(models.PRODUCT_TYPES),
            {"field": "type"},
        )
    features = (
        _string_list(payload.get("features"), "features")
        if "features" in payload else _json_list(current["features"])
    )
    ctx.conn.execute(
        "UPDATE products SET name = ?, name_norm = ?, type = ?, description = ?, "
        "features = ?, pricing = ?, active = ?, updated_at = ? "
        "WHERE id = ? AND workspace_id = ?",
        (
            name,
            normalization.normalize_name(name),
            product_type,
            optional_str(payload, "description", current["description"], 3000),
            normalization.json_dumps(features),
            optional_str(payload, "pricing", current["pricing"], 500),
            1 if optional_bool(payload, "active", bool(current["active"])) else 0,
            _now(),
            current["id"],
            ctx.workspace_id,
        ),
    )
    return {"ok": True, "product": _get_product(ctx, current["id"])}


def archive_product(ctx: RequestContext) -> dict:
    current = require_workspace_entity(ctx, "products", ctx.path_params["id"])
    ctx.conn.execute(
        "UPDATE products SET active = 0, updated_at = ? "
        "WHERE id = ? AND workspace_id = ?",
        (_now(), current["id"], ctx.workspace_id),
    )
    return {"ok": True, "product": _get_product(ctx, current["id"])}


# ── ideal customer profiles ─────────────────────────────────────────────────

def _icp_values(payload: dict, current: sqlite3.Row | None = None) -> dict:
    current_data = dict(current) if current is not None else {}
    name = (
        require_str(payload, "name", 160)
        if "name" in payload else normalization.strip_text(current_data.get("name"))
    )
    if not name:
        raise ApiError(400, "MISSING_FIELD", "name is required", {"field": "name"})

    values = {
        "name": name,
        "name_norm": normalization.normalize_name(name),
        "qualification_threshold": optional_int(
            payload,
            "qualification_threshold",
            int(current_data.get("qualification_threshold") or 45),
            0,
            100,
        ),
        "is_default": optional_bool(
            payload, "is_default", bool(current_data.get("is_default"))
        ),
    }
    for field in ICP_LIST_FIELDS:
        values[field] = (
            _string_list(payload.get(field), field)
            if field in payload else _json_list(current_data.get(field))
        )
    return values


def _clear_default_icp(
    ctx: RequestContext, workspace_id: str, keep_id: str | None = None
) -> None:
    if keep_id:
        ctx.conn.execute(
            "UPDATE icps SET is_default = 0, updated_at = ? "
            "WHERE workspace_id = ? AND id <> ? AND is_default = 1",
            (_now(), workspace_id, keep_id),
        )
    else:
        ctx.conn.execute(
            "UPDATE icps SET is_default = 0, updated_at = ? "
            "WHERE workspace_id = ? AND is_default = 1",
            (_now(), workspace_id),
        )


def list_icps(ctx: RequestContext) -> dict:
    workspace_id = resolve_workspace(ctx)
    rows = ctx.conn.execute(
        "SELECT i.*, (SELECT COUNT(*) FROM campaigns c "
        "WHERE c.icp_id = i.id AND c.workspace_id = i.workspace_id) AS campaign_count "
        "FROM icps i WHERE i.workspace_id = ? "
        "ORDER BY i.is_default DESC, i.name COLLATE NOCASE ASC",
        (workspace_id,),
    ).fetchall()
    return {"ok": True, "icps": [_icp_row(row) for row in rows]}


def create_icp(ctx: RequestContext) -> tuple[int, dict]:
    payload = require_object(ctx.body)
    workspace_id = resolve_workspace(ctx)
    values = _icp_values(payload)
    icp_id = normalization.new_id()
    now = _now()
    with database.transaction(ctx.conn):
        if values["is_default"]:
            _clear_default_icp(ctx, workspace_id)
        ctx.conn.execute(
            "INSERT INTO icps (id, workspace_id, name, name_norm, categories, "
            "locations, signals, disqualifiers, qualification_threshold, "
            "is_default, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                icp_id,
                workspace_id,
                values["name"],
                values["name_norm"],
                normalization.json_dumps(values["categories"]),
                normalization.json_dumps(values["locations"]),
                normalization.json_dumps(values["signals"]),
                normalization.json_dumps(values["disqualifiers"]),
                values["qualification_threshold"],
                1 if values["is_default"] else 0,
                now,
                now,
            ),
        )
    return 201, {"ok": True, "icp": _get_icp(ctx, icp_id)}


def get_icp(ctx: RequestContext) -> dict:
    return {"ok": True, "icp": _get_icp(ctx, ctx.path_params["id"])}


def update_icp(ctx: RequestContext) -> dict:
    payload = require_object(ctx.body)
    current = require_workspace_entity(ctx, "icps", ctx.path_params["id"])
    values = _icp_values(payload, current)
    with database.transaction(ctx.conn):
        if values["is_default"]:
            _clear_default_icp(ctx, ctx.workspace_id, current["id"])
        ctx.conn.execute(
            "UPDATE icps SET name = ?, name_norm = ?, categories = ?, "
            "locations = ?, signals = ?, disqualifiers = ?, "
            "qualification_threshold = ?, is_default = ?, updated_at = ? "
            "WHERE id = ? AND workspace_id = ?",
            (
                values["name"],
                values["name_norm"],
                normalization.json_dumps(values["categories"]),
                normalization.json_dumps(values["locations"]),
                normalization.json_dumps(values["signals"]),
                normalization.json_dumps(values["disqualifiers"]),
                values["qualification_threshold"],
                1 if values["is_default"] else 0,
                _now(),
                current["id"],
                ctx.workspace_id,
            ),
        )
    return {"ok": True, "icp": _get_icp(ctx, current["id"])}


def delete_icp(ctx: RequestContext) -> dict:
    current = require_workspace_entity(ctx, "icps", ctx.path_params["id"])
    ctx.conn.execute(
        "DELETE FROM icps WHERE id = ? AND workspace_id = ?",
        (current["id"], ctx.workspace_id),
    )
    return {"ok": True, "deleted": current["id"]}


# ── campaigns ───────────────────────────────────────────────────────────────

def _validate_campaign_status(value: str) -> str:
    status = normalization.strip_text(value, 30).lower()
    if status not in models.CAMPAIGN_STATUSES:
        raise ApiError(
            400, "INVALID_FIELD",
            "status must be one of: " + ", ".join(models.CAMPAIGN_STATUSES),
            {"field": "status"},
        )
    return status


def _campaign_icp_id(
    ctx: RequestContext, payload: dict, current: sqlite3.Row | None = None
) -> str | None:
    if "icp_id" not in payload:
        return current["icp_id"] if current else None
    raw = normalization.strip_text(payload.get("icp_id"))
    if not raw:
        return None
    row = require_workspace_entity(ctx, "icps", raw)
    return row["id"]


def _campaign_providers(value) -> list[str]:
    providers = [item.lower() for item in _string_list(value, "providers")]
    bad = [item for item in providers if item not in CAMPAIGN_PROVIDERS]
    if bad:
        raise ApiError(
            400, "INVALID_FIELD",
            "providers contains unsupported values: " + ", ".join(bad),
            {"field": "providers", "allowed": list(CAMPAIGN_PROVIDERS)},
        )
    return providers


def _campaign_get_row(ctx: RequestContext, campaign_id: str) -> sqlite3.Row:
    return require_workspace_entity(ctx, "campaigns", campaign_id)


def _campaign_detail(ctx: RequestContext, campaign_id: str) -> dict:
    row = ctx.conn.execute(
        "SELECT c.*, i.name AS icp_name FROM campaigns c "
        "LEFT JOIN icps i ON i.id = c.icp_id "
        "WHERE c.id = ? AND c.workspace_id = ?",
        (campaign_id, ctx.workspace_id),
    ).fetchone()
    if not row:
        raise ApiError(404, "NOT_FOUND", "Campaign not found")
    return _campaign_row(row)


def _timestamps_for_status(
    status: str, started_at: str | None, finished_at: str | None, now: str
) -> tuple[str | None, str | None]:
    started = started_at
    finished = finished_at
    if status == "running" and not started:
        started = now
    if status in CAMPAIGN_TERMINAL_STATUSES:
        finished = finished or now
    else:
        finished = None
    return started, finished


def list_campaigns(ctx: RequestContext) -> dict:
    workspace_id = resolve_workspace(ctx)
    rows = ctx.conn.execute(
        "SELECT c.*, i.name AS icp_name FROM campaigns c "
        "LEFT JOIN icps i ON i.id = c.icp_id "
        "WHERE c.workspace_id = ? ORDER BY c.created_at DESC",
        (workspace_id,),
    ).fetchall()
    return {"ok": True, "campaigns": [_campaign_row(row) for row in rows]}


def create_campaign(ctx: RequestContext) -> tuple[int, dict]:
    payload = require_object(ctx.body)
    workspace_id = resolve_workspace(ctx)
    name = require_str(payload, "name", 160)
    icp_id = _campaign_icp_id(ctx, payload)
    status = _validate_campaign_status(
        optional_str(payload, "status", "draft", 30)
    )
    target_count = optional_int(payload, "target_count", 0, 0, 100000)
    providers = _campaign_providers(payload.get("providers", []))
    campaign_id = normalization.new_id()
    now = _now()
    started_at, finished_at = _timestamps_for_status(status, None, None, now)
    ctx.conn.execute(
        "INSERT INTO campaigns (id, workspace_id, icp_id, name, status, "
        "target_count, providers, config, started_at, finished_at, error, "
        "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            campaign_id,
            workspace_id,
            icp_id,
            name,
            status,
            target_count,
            normalization.json_dumps(providers),
            "{}",
            started_at,
            finished_at,
            "",
            now,
            now,
        ),
    )
    return 201, {"ok": True, "campaign": _campaign_detail(ctx, campaign_id)}


def get_campaign(ctx: RequestContext) -> dict:
    resolve_workspace(ctx)
    return {"ok": True, "campaign": _campaign_detail(ctx, ctx.path_params["id"])}


def update_campaign(ctx: RequestContext) -> dict:
    payload = require_object(ctx.body)
    current = _campaign_get_row(ctx, ctx.path_params["id"])
    name = (
        require_str(payload, "name", 160)
        if "name" in payload else current["name"]
    )
    icp_id = _campaign_icp_id(ctx, payload, current)
    status = (
        _validate_campaign_status(optional_str(payload, "status", current["status"], 30))
        if "status" in payload else current["status"]
    )
    target_count = optional_int(
        payload, "target_count", int(current["target_count"] or 0), 0, 100000
    )
    providers = (
        _campaign_providers(payload.get("providers"))
        if "providers" in payload else _json_list(current["providers"])
    )
    now = _now()
    started_at, finished_at = _timestamps_for_status(
        status, current["started_at"], current["finished_at"], now
    )
    ctx.conn.execute(
        "UPDATE campaigns SET icp_id = ?, name = ?, status = ?, target_count = ?, "
        "providers = ?, started_at = ?, finished_at = ?, updated_at = ? "
        "WHERE id = ? AND workspace_id = ?",
        (
            icp_id,
            name,
            status,
            target_count,
            normalization.json_dumps(providers),
            started_at,
            finished_at,
            now,
            current["id"],
            ctx.workspace_id,
        ),
    )
    return {"ok": True, "campaign": _campaign_detail(ctx, current["id"])}


def delete_campaign(ctx: RequestContext) -> dict:
    current = _campaign_get_row(ctx, ctx.path_params["id"])
    if current["status"] == "running":
        raise ApiError(
            409, "CAMPAIGN_RUNNING",
            "Pause or cancel the campaign before deleting it.",
        )
    ctx.conn.execute(
        "DELETE FROM campaigns WHERE id = ? AND workspace_id = ?",
        (current["id"], ctx.workspace_id),
    )
    return {"ok": True, "deleted": current["id"]}
