"""Workspace-scoped skills and capabilities."""
from __future__ import annotations

import normalization
import knowledge
from api.common import (
    ApiError,
    RequestContext,
    optional_bool,
    optional_str,
    require_object,
    require_str,
    require_workspace_entity,
    resolve_workspace,
)

PROFICIENCY = ("beginner", "intermediate", "advanced", "expert")
LIST_FIELDS = ("capabilities", "project_refs", "document_ids", "product_ids")


def _payload(row) -> dict:
    return knowledge.skill_payload(row)


def _values(payload: dict, current=None) -> dict:
    current_data = dict(current) if current is not None else {}
    name = (
        require_str(payload, "name", 160)
        if "name" in payload else normalization.strip_text(current_data.get("name"))
    )
    if not name:
        raise ApiError(400, "MISSING_FIELD", "name is required", {"field": "name"})
    proficiency = optional_str(
        payload, "proficiency", current_data.get("proficiency", "intermediate"), 30
    ).lower() or "intermediate"
    if proficiency not in PROFICIENCY:
        raise ApiError(
            400, "INVALID_FIELD",
            "proficiency must be one of: " + ", ".join(PROFICIENCY),
            {"field": "proficiency"},
        )
    values = {
        "name": name,
        "name_norm": normalization.normalize_name(name),
        "category": optional_str(payload, "category",
                                current_data.get("category", ""), 120),
        "description": optional_str(payload, "description",
                                   current_data.get("description", ""), 3000),
        "proficiency": proficiency,
        "experience": optional_str(payload, "experience",
                                  current_data.get("experience", ""), 2000),
        "active": optional_bool(payload, "active",
                                bool(current_data.get("active", True))),
    }
    for field in LIST_FIELDS:
        if field in payload:
            try:
                values[field] = knowledge.json_list(payload.get(field))
            except knowledge.KnowledgeError as exc:
                raise ApiError(400, "INVALID_FIELD", str(exc),
                               {"field": field}) from exc
        else:
            parsed = normalization.json_loads(current_data.get(field), [])
            values[field] = parsed if isinstance(parsed, list) else []
    return values


def list_skills(ctx: RequestContext) -> dict:
    workspace_id = resolve_workspace(ctx)
    query = normalization.strip_text(ctx.query_one("q"), 120)
    category = normalization.strip_text(ctx.query_one("category"), 120)
    clauses = ["workspace_id = ?"]
    values: list = [workspace_id]
    if query:
        clauses.append("(name LIKE ? OR category LIKE ? OR description LIKE ? "
                       "OR capabilities LIKE ?)")
        like = f"%{query}%"
        values.extend([like] * 4)
    if category:
        clauses.append("category = ?")
        values.append(category)
    rows = ctx.conn.execute(
        "SELECT * FROM skills WHERE " + " AND ".join(clauses) +
        " ORDER BY active DESC, category COLLATE NOCASE, name COLLATE NOCASE",
        values,
    ).fetchall()
    return {
        "ok": True,
        "skills": [_payload(row) for row in rows],
        "total": len(rows),
    }


def create_skill(ctx: RequestContext) -> tuple[int, dict]:
    payload = require_object(ctx.body)
    workspace_id = resolve_workspace(ctx)
    values = _values(payload)
    if values["name_norm"] and ctx.conn.execute(
        "SELECT 1 FROM skills WHERE workspace_id = ? AND name_norm = ?",
        (workspace_id, values["name_norm"]),
    ).fetchone():
        raise ApiError(409, "SKILL_EXISTS", "A skill with that name already exists")
    skill_id = normalization.new_id()
    now = normalization.utc_now_iso()
    ctx.conn.execute(
        "INSERT INTO skills (id, workspace_id, name, name_norm, category, "
        "description, proficiency, experience, capabilities, project_refs, "
        "document_ids, product_ids, active, created_at, updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            skill_id, workspace_id, values["name"], values["name_norm"],
            values["category"], values["description"], values["proficiency"],
            values["experience"],
            normalization.json_dumps(values["capabilities"]),
            normalization.json_dumps(values["project_refs"]),
            normalization.json_dumps(values["document_ids"]),
            normalization.json_dumps(values["product_ids"]),
            1 if values["active"] else 0, now, now,
        ),
    )
    row = require_workspace_entity(ctx, "skills", skill_id)
    return 201, {"ok": True, "skill": _payload(row)}


def get_skill(ctx: RequestContext) -> dict:
    row = require_workspace_entity(ctx, "skills", ctx.path_params["id"])
    return {"ok": True, "skill": _payload(row)}


def update_skill(ctx: RequestContext) -> dict:
    payload = require_object(ctx.body)
    current = require_workspace_entity(ctx, "skills", ctx.path_params["id"])
    values = _values(payload, current)
    if values["name_norm"] != current["name_norm"] and ctx.conn.execute(
        "SELECT 1 FROM skills WHERE workspace_id = ? AND name_norm = ? AND id <> ?",
        (ctx.workspace_id, values["name_norm"], current["id"]),
    ).fetchone():
        raise ApiError(409, "SKILL_EXISTS", "A skill with that name already exists")
    ctx.conn.execute(
        "UPDATE skills SET name = ?, name_norm = ?, category = ?, description = ?, "
        "proficiency = ?, experience = ?, capabilities = ?, project_refs = ?, "
        "document_ids = ?, product_ids = ?, active = ?, updated_at = ? "
        "WHERE id = ? AND workspace_id = ?",
        (
            values["name"], values["name_norm"], values["category"],
            values["description"], values["proficiency"], values["experience"],
            normalization.json_dumps(values["capabilities"]),
            normalization.json_dumps(values["project_refs"]),
            normalization.json_dumps(values["document_ids"]),
            normalization.json_dumps(values["product_ids"]),
            1 if values["active"] else 0, normalization.utc_now_iso(),
            current["id"], ctx.workspace_id,
        ),
    )
    return {"ok": True, "skill": _payload(
        require_workspace_entity(ctx, "skills", current["id"])
    )}


def delete_skill(ctx: RequestContext) -> dict:
    current = require_workspace_entity(ctx, "skills", ctx.path_params["id"])
    ctx.conn.execute(
        "DELETE FROM skills WHERE id = ? AND workspace_id = ?",
        (current["id"], ctx.workspace_id),
    )
    return {"ok": True, "deleted": current["id"]}
