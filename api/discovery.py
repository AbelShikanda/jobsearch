"""Discovery execution and CSV import API handlers."""
from __future__ import annotations

import discovery
import normalization
import settings_store
from api.common import (
    ApiError,
    RequestContext,
    optional_int,
    optional_str,
    require_object,
    require_workspace_entity,
    resolve_workspace,
)

MAX_CSV_CHARS = 2_000_000


def _decode_list(value) -> list:
    parsed = normalization.json_loads(value, [])
    return parsed if isinstance(parsed, list) else []


def _campaign_dict(row) -> dict:
    data = dict(row)
    data["providers"] = _decode_list(data.get("providers"))
    return data


def _icp_dict(row) -> dict | None:
    if not row:
        return None
    data = dict(row)
    for field in ("categories", "locations", "signals", "disqualifiers"):
        data[field] = _decode_list(data.get(field))
    return data


def discover_campaign(ctx: RequestContext) -> dict:
    payload = require_object(ctx.body) if ctx.body else {}
    resolve_workspace(ctx)
    campaign_row = require_workspace_entity(
        ctx, "campaigns", ctx.path_params["id"]
    )
    limit = optional_int(payload, "limit", 10, 1, 50)
    icp_row = None
    if campaign_row["icp_id"]:
        icp_row = ctx.conn.execute(
            "SELECT * FROM icps WHERE id = ? AND workspace_id = ?",
            (campaign_row["icp_id"], ctx.workspace_id),
        ).fetchone()

    settings = settings_store.load_settings()
    campaign = _campaign_dict(campaign_row)
    settings, use_llm = discovery.resolve_llm_selection(
        settings, campaign.get("providers") or []
    )
    icp = _icp_dict(icp_row)
    outcome = discovery.discover_candidates(
        campaign=campaign,
        icp=icp,
        settings=settings,
        limit=limit,
        use_llm=use_llm,
    )
    saved = discovery.upsert_candidates(
        ctx.conn,
        ctx.workspace_id,
        outcome.candidates,
        campaign_id=campaign["id"],
        activity_subject=f"Discovery run: {campaign['name']}",
    )
    return {
        "ok": True,
        "provider": outcome.provider,
        "candidates": [item.to_dict() for item in outcome.candidates],
        "errors": outcome.errors,
        **saved,
    }


def import_csv(ctx: RequestContext) -> dict:
    payload = require_object(ctx.body)
    text = payload.get("csv")
    if not isinstance(text, str) or not text.strip():
        raise ApiError(400, "INVALID_FIELD", "csv text is required", {"field": "csv"})
    if len(text) > MAX_CSV_CHARS:
        raise ApiError(
            400, "INVALID_FIELD",
            f"CSV text must be at most {MAX_CSV_CHARS} characters",
            {"field": "csv", "max_length": MAX_CSV_CHARS},
        )
    campaign_id = optional_str(payload, "campaign_id", "", 100) or None
    resolve_workspace(ctx)
    if campaign_id:
        require_workspace_entity(ctx, "campaigns", campaign_id)
    result = discovery.import_csv(
        ctx.conn,
        ctx.workspace_id,
        text,
        campaign_id=campaign_id,
    )
    return {"ok": True, **result}
