"""Workspace-scoped account reads and deterministic score endpoints."""
from __future__ import annotations

import enrichment
import normalization
import pitching
import scoring
import settings_store
from api.activities import activity_payload
from api.common import (
    ApiError,
    RequestContext,
    optional_int,
    optional_str,
    require_object,
    require_workspace_entity,
    resolve_workspace,
)


def _reasons(row) -> list[str]:
    parsed = normalization.json_loads(row["reasons"] if "reasons" in row.keys() else [], [])
    return [str(item) for item in parsed] if isinstance(parsed, list) else []


def _account_payload(row) -> dict:
    data = dict(row)
    data["reasons"] = _reasons(row)
    return data


def _account_counts(ctx: RequestContext, row) -> dict:
    account_id = row["id"]
    workspace_id = row["workspace_id"]
    return {
        "job_count": ctx.conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE account_id = ? AND workspace_id = ?",
            (account_id, workspace_id),
        ).fetchone()[0],
        "signal_count": ctx.conn.execute(
            "SELECT COUNT(*) FROM signals WHERE account_id = ? AND workspace_id = ?",
            (account_id, workspace_id),
        ).fetchone()[0],
        "contact_count": ctx.conn.execute(
            "SELECT COUNT(*) FROM contacts WHERE account_id = ? AND workspace_id = ?",
            (account_id, workspace_id),
        ).fetchone()[0],
        "campaign_count": ctx.conn.execute(
            "SELECT COUNT(*) FROM campaign_accounts ca "
            "JOIN campaigns c ON c.id = ca.campaign_id "
            "WHERE ca.account_id = ? AND c.workspace_id = ?",
            (account_id, workspace_id),
        ).fetchone()[0],
    }


def list_accounts(ctx: RequestContext) -> dict:
    workspace_id = resolve_workspace(ctx)
    search = normalization.strip_text(ctx.query_one("q"), 120)
    stage = normalization.strip_text(ctx.query_one("stage"), 40).lower()
    try:
        limit = max(1, min(int(ctx.query_one("limit", "200")), 500))
    except ValueError:
        raise ApiError(400, "INVALID_FIELD", "limit must be an integer",
                       {"field": "limit"}) from None

    clauses = ["a.workspace_id = ?"]
    values: list = [workspace_id]
    if search:
        clauses.append(
            "(a.name LIKE ? OR a.domain LIKE ? OR a.category LIKE ? "
            "OR a.location LIKE ?)"
        )
        like = f"%{search}%"
        values.extend([like, like, like, like])
    if stage:
        clauses.append("a.stage = ?")
        values.append(stage)
    where = " AND ".join(clauses)
    total = ctx.conn.execute(
        f"SELECT COUNT(*) FROM accounts a WHERE {where}", values
    ).fetchone()[0]
    rows = ctx.conn.execute(
        f"SELECT a.*, "
        f"(SELECT COUNT(*) FROM jobs j WHERE j.account_id = a.id) AS job_count, "
        f"(SELECT COUNT(*) FROM signals s WHERE s.account_id = a.id) AS signal_count, "
        f"(SELECT COUNT(*) FROM contacts c WHERE c.account_id = a.id) AS contact_count, "
        f"(SELECT COUNT(*) FROM campaign_accounts ca WHERE ca.account_id = a.id) "
        f"AS campaign_count "
        f"FROM accounts a WHERE {where} "
        f"ORDER BY a.lead_score DESC, a.name COLLATE NOCASE ASC LIMIT ?",
        [*values, limit],
    ).fetchall()
    return {
        "ok": True,
        "accounts": [_account_payload(row) for row in rows],
        "total": total,
        "limit": limit,
    }


def get_account(ctx: RequestContext) -> dict:
    row = require_workspace_entity(ctx, "accounts", ctx.path_params["id"])
    counts = _account_counts(ctx, row)
    jobs = ctx.conn.execute(
        "SELECT fingerprint, title, company, location, url, source, score, "
        "fetched_at FROM jobs WHERE account_id = ? AND workspace_id = ? "
        "ORDER BY score DESC, fetched_at DESC LIMIT 20",
        (row["id"], row["workspace_id"]),
    ).fetchall()
    signals = ctx.conn.execute(
        "SELECT * FROM signals WHERE account_id = ? AND workspace_id = ? "
        "ORDER BY observed_at DESC LIMIT 50",
        (row["id"], row["workspace_id"]),
    ).fetchall()
    contacts = ctx.conn.execute(
        "SELECT * FROM contacts WHERE account_id = ? AND workspace_id = ? "
        "ORDER BY is_primary DESC, name COLLATE NOCASE ASC",
        (row["id"], row["workspace_id"]),
    ).fetchall()
    campaigns = ctx.conn.execute(
        "SELECT c.id, c.name, c.status FROM campaigns c "
        "JOIN campaign_accounts ca ON ca.campaign_id = c.id "
        "WHERE ca.account_id = ? AND c.workspace_id = ? "
        "ORDER BY c.updated_at DESC",
        (row["id"], row["workspace_id"]),
    ).fetchall()
    activities = ctx.conn.execute(
        "SELECT * FROM activities WHERE account_id = ? AND workspace_id = ? "
        "ORDER BY created_at DESC, id DESC LIMIT 30",
        (row["id"], row["workspace_id"]),
    ).fetchall()
    contact_payloads = []
    for item in contacts:
        contact = dict(item)
        match = enrichment.suppression_match(
            ctx.conn, ctx.workspace_id, email=contact.get("email") or ""
        )
        contact["suppressed"] = bool(match)
        contact["suppression_reason"] = match["reason"] if match else ""
        contact_payloads.append(contact)
    return {
        "ok": True,
        "account": {**_account_payload(row), **counts},
        "jobs": [dict(item) for item in jobs],
        "signals": [dict(item) for item in signals],
        "contacts": contact_payloads,
        "campaigns": [dict(item) for item in campaigns],
        "pitches": pitching.latest_pitches(
            ctx.conn, ctx.workspace_id, row["id"], limit=10
        ),
        "activities": [activity_payload(item) for item in activities],
    }


def _selected_icp(ctx: RequestContext, payload: dict):
    icp_id = optional_str(payload, "icp_id", "", 100)
    if icp_id:
        return require_workspace_entity(ctx, "icps", icp_id)
    return ctx.conn.execute(
        "SELECT * FROM icps WHERE workspace_id = ? AND is_default = 1 "
        "ORDER BY updated_at DESC LIMIT 1",
        (ctx.workspace_id,),
    ).fetchone()


def _campaign_icp(ctx: RequestContext, campaign_id: str):
    campaign = require_workspace_entity(ctx, "campaigns", campaign_id)
    if not campaign["icp_id"]:
        return None
    return ctx.conn.execute(
        "SELECT * FROM icps WHERE id = ? AND workspace_id = ?",
        (campaign["icp_id"], ctx.workspace_id),
    ).fetchone()


def score_one(ctx: RequestContext) -> dict:
    payload = require_object(ctx.body) if ctx.body else {}
    row = require_workspace_entity(ctx, "accounts", ctx.path_params["id"])
    icp = _selected_icp(ctx, payload) if payload else None
    if payload and "icp_id" not in payload:
        icp = None  # let the scorer load the default
    result = scoring.score_account_by_id(
        ctx.conn,
        ctx.workspace_id,
        row["id"],
        icp=icp,
        settings=settings_store.load_settings(),
    )
    if not result:
        raise ApiError(404, "NOT_FOUND", "Account not found")
    return {
        "ok": True,
        **result,
        "account": _account_payload(
            ctx.conn.execute(
                "SELECT * FROM accounts WHERE id = ? AND workspace_id = ?",
                (row["id"], ctx.workspace_id),
            ).fetchone()
        ),
    }


def _account_ids_for_score(ctx: RequestContext, payload: dict) -> list[str]:
    campaign_id = optional_str(payload, "campaign_id", "", 100)
    if campaign_id:
        require_workspace_entity(ctx, "campaigns", campaign_id)
        rows = ctx.conn.execute(
            "SELECT ca.account_id FROM campaign_accounts ca "
            "JOIN campaigns c ON c.id = ca.campaign_id "
            "WHERE ca.campaign_id = ? AND c.workspace_id = ?",
            (campaign_id, ctx.workspace_id),
        ).fetchall()
        return [row[0] for row in rows]
    requested = payload.get("account_ids")
    if requested is not None:
        if not isinstance(requested, list):
            raise ApiError(400, "INVALID_FIELD", "account_ids must be a list",
                           {"field": "account_ids"})
        ids = [normalization.strip_text(item, 100) for item in requested if item]
        rows = ctx.conn.execute(
            "SELECT id FROM accounts WHERE workspace_id = ? AND id IN "
            f"({','.join('?' for _ in ids)})",
            (ctx.workspace_id, *ids),
        ).fetchall() if ids else []
        return [row[0] for row in rows]
    rows = ctx.conn.execute(
        "SELECT id FROM accounts WHERE workspace_id = ?", (ctx.workspace_id,)
    ).fetchall()
    return [row[0] for row in rows]


def score_many(ctx: RequestContext) -> dict:
    payload = require_object(ctx.body) if ctx.body else {}
    resolve_workspace(ctx)
    campaign_id = optional_str(payload, "campaign_id", "", 100)
    if campaign_id and "icp_id" not in payload:
        icp = _campaign_icp(ctx, campaign_id)
    else:
        icp = _selected_icp(ctx, payload)
    ids = _account_ids_for_score(ctx, payload)
    settings = settings_store.load_settings()
    scored = 0
    qualified = 0
    results = []
    for account_id in ids:
        result = scoring.score_account_by_id(
            ctx.conn,
            ctx.workspace_id,
            account_id,
            icp=icp,
            settings=settings,
        )
        if result:
            scored += 1
            qualified += 1 if result["qualified"] else 0
            if len(results) < 100:
                results.append({
                    "account_id": account_id,
                    "lead_score": result["lead_score"],
                    "fit_score": result["fit_score"],
                    "intent_score": result["intent_score"],
                    "qualified": result["qualified"],
                    "threshold": result["threshold"],
                })
    return {
        "ok": True,
        "scored": scored,
        "qualified": qualified,
        "results": results,
    }
