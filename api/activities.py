"""Pipeline stage, follow-up, and activity timeline handlers."""
from __future__ import annotations

import database
import enrichment
import models
import normalization
from api.common import (
    ApiError,
    RequestContext,
    optional_str,
    require_object,
    require_workspace_entity,
)


def activity_payload(row) -> dict:
    data = dict(row)
    metadata = normalization.json_loads(data.get("metadata"), {})
    data["metadata"] = metadata if isinstance(metadata, dict) else {}
    return data


def _account(ctx: RequestContext):
    return require_workspace_entity(ctx, "accounts", ctx.path_params["id"])


def _primary_or_any_contact(ctx: RequestContext, account_id: str):
    primary = ctx.conn.execute(
        "SELECT * FROM contacts WHERE workspace_id = ? AND account_id = ? "
        "AND is_primary = 1 LIMIT 1",
        (ctx.workspace_id, account_id),
    ).fetchone()
    if primary:
        return primary
    return ctx.conn.execute(
        "SELECT * FROM contacts WHERE workspace_id = ? AND account_id = ? "
        "AND email <> '' ORDER BY created_at ASC LIMIT 1",
        (ctx.workspace_id, account_id),
    ).fetchone()


def _suppression_for_account(ctx: RequestContext, account_id: str):
    contact = _primary_or_any_contact(ctx, account_id)
    if not contact:
        return None, None
    match = enrichment.suppression_match(
        ctx.conn, ctx.workspace_id, email=contact["email"] or ""
    )
    return contact, match


def list_activities(ctx: RequestContext) -> dict:
    account = _account(ctx)
    rows = ctx.conn.execute(
        "SELECT * FROM activities WHERE workspace_id = ? AND account_id = ? "
        "ORDER BY created_at DESC, id DESC LIMIT 100",
        (ctx.workspace_id, account["id"]),
    ).fetchall()
    return {"ok": True, "activities": [activity_payload(row) for row in rows]}


def create_note(ctx: RequestContext) -> tuple[int, dict]:
    account = _account(ctx)
    payload = require_object(ctx.body)
    activity_type = optional_str(payload, "type", "note", 60) or "note"
    subject = optional_str(payload, "subject", "", 300)
    body = optional_str(payload, "body", "", 4000)
    if not subject and not body:
        raise ApiError(400, "MISSING_FIELD",
                       "subject or body is required")
    metadata = payload.get("metadata") or {}
    if not isinstance(metadata, dict):
        raise ApiError(400, "INVALID_FIELD", "metadata must be an object")
    activity_id = database.record_activity(
        ctx.conn,
        ctx.workspace_id,
        activity_type,
        account_id=account["id"],
        subject=subject,
        body=body,
        metadata=metadata,
    )
    ctx.conn.execute(
        "UPDATE accounts SET last_touch = ?, updated_at = ? "
        "WHERE id = ? AND workspace_id = ?",
        (normalization.utc_now_iso(), normalization.utc_now_iso(),
         account["id"], ctx.workspace_id),
    )
    row = ctx.conn.execute(
        "SELECT * FROM activities WHERE id = ?", (activity_id,)
    ).fetchone()
    return 201, {"ok": True, "activity": activity_payload(row)}


def update_stage(ctx: RequestContext) -> dict:
    account = _account(ctx)
    payload = require_object(ctx.body)
    stage = optional_str(payload, "stage", "", 40).lower()
    if stage not in models.STAGES:
        raise ApiError(
            400, "INVALID_FIELD",
            "stage must be one of: " + ", ".join(models.STAGES),
            {"field": "stage"},
        )
    contact = None
    suppression = None
    if stage in ("contacted", "replied", "meeting", "won"):
        contact, suppression = _suppression_for_account(ctx, account["id"])
        if suppression:
            reason = suppression["reason"] or "on the suppression list"
            email = contact["email"] if contact else "the primary contact"
            raise ApiError(
                409, "SUPPRESSED",
                f"Cannot mark this lead as {stage}: {email} is suppressed ({reason}).",
            )
    note = optional_str(payload, "note", "", 2000)
    next_follow_up = (
        optional_str(payload, "next_follow_up", "", 40) or None
        if "next_follow_up" in payload else account["next_follow_up"]
    )
    now = normalization.utc_now_iso()
    touched = now if stage in ("contacted", "replied", "meeting", "won", "lost") else account["last_touch"]
    ctx.conn.execute(
        "UPDATE accounts SET stage = ?, last_touch = ?, next_follow_up = ?, "
        "updated_at = ? WHERE id = ? AND workspace_id = ?",
        (stage, touched, next_follow_up, now, account["id"], ctx.workspace_id),
    )
    subject = f"Stage: {account['stage']} -> {stage}"
    database.record_activity(
        ctx.conn,
        ctx.workspace_id,
        "stage_change",
        account_id=account["id"],
        subject=subject,
        body=note,
        metadata={
            "from": account["stage"],
            "to": stage,
            "next_follow_up": next_follow_up,
        },
    )
    row = ctx.conn.execute(
        "SELECT * FROM accounts WHERE id = ? AND workspace_id = ?",
        (account["id"], ctx.workspace_id),
    ).fetchone()
    return {"ok": True, "account": dict(row) if row else {}}


def set_follow_up(ctx: RequestContext) -> dict:
    account = _account(ctx)
    payload = require_object(ctx.body)
    follow_up = optional_str(payload, "next_follow_up", "", 40) or None
    note = optional_str(payload, "note", "", 1000)
    now = normalization.utc_now_iso()
    ctx.conn.execute(
        "UPDATE accounts SET next_follow_up = ?, updated_at = ? "
        "WHERE id = ? AND workspace_id = ?",
        (follow_up, now, account["id"], ctx.workspace_id),
    )
    database.record_activity(
        ctx.conn,
        ctx.workspace_id,
        "follow_up",
        account_id=account["id"],
        subject=f"Follow-up set: {follow_up or 'cleared'}",
        body=note,
        metadata={"next_follow_up": follow_up},
    )
    row = ctx.conn.execute(
        "SELECT * FROM accounts WHERE id = ? AND workspace_id = ?",
        (account["id"], ctx.workspace_id),
    ).fetchone()
    return {"ok": True, "account": dict(row) if row else {}}
