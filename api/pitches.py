"""Pitch draft API handlers. Drafts only; no channel sends here."""
from __future__ import annotations

import knowledge
import pitching
import settings_store
from api.common import (
    ApiError,
    RequestContext,
    optional_str,
    require_object,
    require_workspace_entity,
    resolve_workspace,
)


def _account(ctx: RequestContext):
    return require_workspace_entity(ctx, "accounts", ctx.path_params["id"])


def _selected_product(ctx: RequestContext, payload: dict):
    product_id = optional_str(payload, "product_id", "", 100)
    if product_id:
        return require_workspace_entity(ctx, "products", product_id)
    return ctx.conn.execute(
        "SELECT * FROM products WHERE workspace_id = ? AND active = 1 "
        "ORDER BY updated_at DESC LIMIT 1",
        (ctx.workspace_id,),
    ).fetchone()


def list_pitches(ctx: RequestContext) -> dict:
    account = _account(ctx)
    return {
        "ok": True,
        "pitches": pitching.latest_pitches(
            ctx.conn, ctx.workspace_id, account["id"], limit=1
        ),
    }


def generate(ctx: RequestContext) -> tuple[int, dict]:
    account = _account(ctx)
    payload = require_object(ctx.body) if ctx.body else {}
    style = optional_str(payload, "style", "product_offer", 30).lower()
    if style not in pitching.STYLES:
        raise ApiError(
            400, "INVALID_FIELD",
            "style must be product_offer or custom_build",
            {"field": "style"},
        )
    product = _selected_product(ctx, payload)
    signals = ctx.conn.execute(
        "SELECT * FROM signals WHERE account_id = ? AND workspace_id = ? "
        "ORDER BY observed_at DESC LIMIT 20",
        (account["id"], ctx.workspace_id),
    ).fetchall()
    settings = settings_store.load_settings()
    workspace = ctx.conn.execute(
        "SELECT sender_name, sender_email FROM workspaces WHERE id = ?",
        (ctx.workspace_id,),
    ).fetchone()
    sender = {
        "name": (workspace["sender_name"] if workspace else "") or settings.get("sender_name", ""),
        "email": (workspace["sender_email"] if workspace else "") or settings.get("sender_email", ""),
    }
    account_text = " ".join(
        str(account[field] or "")
        for field in ("name", "category", "location", "description")
        if field in account.keys()
    )
    evidence = knowledge.retrieval_context(
        ctx.conn, ctx.workspace_id, account_text, max_chars=3000
    )
    draft = pitching.generate_pitch(
        account=account,
        product=product,
        signals=signals,
        sender=sender,
        style=style,
        settings=settings,
        knowledge_context=evidence.get("context", ""),
    )
    campaign_id = optional_str(payload, "campaign_id", "", 100) or None
    if campaign_id:
        require_workspace_entity(ctx, "campaigns", campaign_id)
    saved = pitching.persist_pitch(
        ctx.conn,
        ctx.workspace_id,
        account["id"],
        draft,
        campaign_id=campaign_id,
    )
    return 201, {"ok": True, "pitch": saved, "draft_only": True}


def get_pitch(ctx: RequestContext) -> dict:
    resolve_workspace(ctx)
    row = ctx.conn.execute(
        "SELECT * FROM activities WHERE id = ? AND workspace_id = ? "
        "AND type = 'pitch_draft'",
        (ctx.path_params["id"], ctx.workspace_id),
    ).fetchone()
    if not row:
        raise ApiError(404, "NOT_FOUND", "Pitch draft not found")
    return {"ok": True, "pitch": pitching.pitch_activity(row)}
