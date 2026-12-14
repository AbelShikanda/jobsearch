"""Workspace-scoped accounts: search, filters, pagination, bulk actions, CSV."""
from __future__ import annotations

import csv
import io
import sqlite3

import database
import discovery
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
    require_str,
    require_workspace_entity,
    resolve_workspace,
)

STAGES = ("discovered", "qualified", "contacted", "replied", "meeting", "won", "lost")
QUALIFICATION_STATUSES = ("unreviewed", "accepted", "rejected", "needs_research")
CLASSIFICATIONS = (
    "newly_discovered", "awaiting_review", "qualified", "high_priority",
    "has_verified_contacts", "needs_enrichment", "contacted", "replied",
    "meeting", "won", "lost",
)
SORT_OPTIONS = {
    "lead_desc": "a.lead_score DESC, a.name COLLATE NOCASE ASC",
    "lead_asc": "a.lead_score ASC, a.name COLLATE NOCASE ASC",
    "fit_desc": "a.fit_score DESC, a.name COLLATE NOCASE ASC",
    "intent_desc": "a.intent_score DESC, a.name COLLATE NOCASE ASC",
    "name_asc": "a.name COLLATE NOCASE ASC",
    "name_desc": "a.name COLLATE NOCASE DESC",
    "newest": "a.first_seen DESC, a.created_at DESC",
    "oldest": "a.first_seen ASC, a.created_at ASC",
    "updated": "a.updated_at DESC",
}

CLASSIFICATION_SQL = """
CASE
    WHEN a.stage = 'won' THEN 'won'
    WHEN a.stage = 'lost' THEN 'lost'
    WHEN a.stage = 'meeting' THEN 'meeting'
    WHEN a.stage = 'replied' THEN 'replied'
    WHEN a.stage = 'contacted' THEN 'contacted'
    WHEN a.stage = 'qualified' THEN 'qualified'
    WHEN a.lead_score >= 75 THEN 'high_priority'
    WHEN a.created_at >= strftime('%Y-%m-%dT%H:%M:%SZ', 'now', '-7 days')
        THEN 'newly_discovered'
    ELSE 'awaiting_review'
END
"""


def _reasons(row) -> list[str]:
    keys = row.keys() if hasattr(row, "keys") else []
    parsed = normalization.json_loads(row["reasons"] if "reasons" in keys else [], [])
    return [str(item) for item in parsed] if isinstance(parsed, list) else []


def _account_payload(row) -> dict:
    data = dict(row)
    data["reasons"] = _reasons(row)
    for field in ("qualification_status", "notes"):
        if field in data:
            data[field] = data.get(field) or ""
    if "active" in data:
        data["active"] = bool(data["active"])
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
        "verified_contact_count": ctx.conn.execute(
            "SELECT COUNT(*) FROM contacts WHERE account_id = ? AND workspace_id = ? "
            "AND email_status = 'verified'",
            (account_id, workspace_id),
        ).fetchone()[0],
        "campaign_count": ctx.conn.execute(
            "SELECT COUNT(*) FROM campaign_accounts ca "
            "JOIN campaigns c ON c.id = ca.campaign_id "
            "WHERE ca.account_id = ? AND c.workspace_id = ?",
            (account_id, workspace_id),
        ).fetchone()[0],
    }


def _primary_contact(ctx: RequestContext, account_id: str) -> dict | None:
    row = ctx.conn.execute(
        "SELECT id, name, role, email, phone, email_status, is_primary "
        "FROM contacts WHERE account_id = ? AND workspace_id = ? "
        "ORDER BY is_primary DESC, created_at ASC LIMIT 1",
        (account_id, ctx.workspace_id),
    ).fetchone()
    return dict(row) if row else None


def _filter_state(ctx: RequestContext, workspace_id: str) -> tuple[list[str], list, dict]:
    clauses = ["a.workspace_id = ?"]
    values: list = [workspace_id]
    active: dict = {}

    def text_filter(name: str, columns: tuple[str, ...], *, like: bool = True,
                    exact: bool = False) -> None:
        value = normalization.strip_text(ctx.query_one(name), 200)
        if not value:
            return
        active[name] = value
        if exact:
            clauses.append(f"{columns[0]} = ?")
            values.append(value)
        else:
            clauses.append("(" + " OR ".join(f"{col} LIKE ?" for col in columns) + ")")
            values.extend([f"%{value}%"] * len(columns))

    text_filter("q", ("a.name", "a.domain", "a.category", "a.location", "a.description"))
    text_filter("category", ("a.category",), exact=True)
    text_filter("location", ("a.location",))
    text_filter("source", ("a.source",))
    stage = normalization.strip_text(ctx.query_one("stage"), 40).lower()
    if stage:
        if stage not in STAGES:
            raise ApiError(400, "INVALID_FIELD", "stage is not valid",
                           {"field": "stage"})
        active["stage"] = stage
        clauses.append("a.stage = ?")
        values.append(stage)
    qualification = normalization.strip_text(
        ctx.query_one("qualification"), 40
    ).lower()
    if qualification:
        if qualification not in QUALIFICATION_STATUSES:
            raise ApiError(400, "INVALID_FIELD", "qualification is not valid",
                           {"field": "qualification"})
        active["qualification"] = qualification
        clauses.append("a.qualification_status = ?")
        values.append(qualification)
    classification = normalization.strip_text(
        ctx.query_one("classification"), 50
    ).lower()
    if classification:
        if classification not in CLASSIFICATIONS:
            raise ApiError(400, "INVALID_FIELD", "classification is not valid",
                           {"field": "classification"})
        active["classification"] = classification
        if classification in STAGES:
            clauses.append("a.stage = ?")
            values.append(classification)
        elif classification == "high_priority":
            clauses.append("a.lead_score >= 75")
        elif classification == "newly_discovered":
            clauses.append(
                "a.created_at >= strftime('%Y-%m-%dT%H:%M:%SZ', 'now', '-7 days')"
            )
            clauses.append("a.stage = 'discovered'")
        elif classification == "awaiting_review":
            clauses.append("(a.qualification_status = 'unreviewed' OR "
                           "(a.stage = 'discovered' AND a.lead_score < 75))")
        elif classification == "has_verified_contacts":
            clauses.append("EXISTS (SELECT 1 FROM contacts cc WHERE "
                           "cc.account_id = a.id AND cc.workspace_id = a.workspace_id "
                           "AND cc.email_status = 'verified')")
        elif classification == "needs_enrichment":
            clauses.append("(NOT EXISTS (SELECT 1 FROM contacts cc WHERE "
                           "cc.account_id = a.id AND cc.workspace_id = a.workspace_id) "
                           "OR a.lead_score = 0)")

    def score_filter(name: str, column: str, minimum: bool) -> None:
        raw = ctx.query_one(name)
        if not raw:
            return
        try:
            value = int(raw)
        except ValueError:
            raise ApiError(400, "INVALID_FIELD", f"{name} must be an integer",
                           {"field": name}) from None
        active[name] = value
        clauses.append(f"{column} {'>=' if minimum else '<='} ?")
        values.append(max(0, min(100, value)))

    score_filter("min_lead_score", "a.lead_score", True)
    score_filter("max_lead_score", "a.lead_score", False)
    score_filter("min_fit_score", "a.fit_score", True)
    score_filter("min_intent_score", "a.intent_score", True)

    has_contacts = normalization.strip_text(ctx.query_one("has_contacts"), 10).lower()
    if has_contacts in ("yes", "no"):
        active["has_contacts"] = has_contacts
        exists = ("EXISTS (SELECT 1 FROM contacts cc WHERE cc.account_id = a.id "
                  "AND cc.workspace_id = a.workspace_id)")
        clauses.append(exists if has_contacts == "yes" else f"NOT {exists}")
    email_verified = normalization.strip_text(
        ctx.query_one("email_verified"), 10
    ).lower()
    if email_verified in ("yes", "no"):
        active["email_verified"] = email_verified
        exists = ("EXISTS (SELECT 1 FROM contacts cc WHERE cc.account_id = a.id "
                  "AND cc.workspace_id = a.workspace_id "
                  "AND cc.email_status = 'verified')")
        clauses.append(exists if email_verified == "yes" else f"NOT {exists}")

    campaign_id = normalization.strip_text(ctx.query_one("campaign_id"), 100)
    if campaign_id:
        active["campaign_id"] = campaign_id
        clauses.append(
            "EXISTS (SELECT 1 FROM campaign_accounts ca WHERE ca.account_id = a.id "
            "AND ca.campaign_id = ?)"
        )
        values.append(campaign_id)

    signal_type = normalization.strip_text(ctx.query_one("signal_type"), 40).lower()
    if signal_type:
        active["signal_type"] = signal_type
        clauses.append(
            "EXISTS (SELECT 1 FROM signals s WHERE s.account_id = a.id "
            "AND s.workspace_id = a.workspace_id AND s.signal_type = ?)"
        )
        values.append(signal_type)

    for key in ("from", "to"):
        value = normalization.strip_text(ctx.query_one(key), 40)
        if not value:
            continue
        active[key] = value
        operator = ">=" if key == "from" else "<="
        clauses.append(f"a.first_seen {operator} ?")
        values.append(value + ("T23:59:59Z" if len(value) == 10 and key == "to" else ""))

    if ctx.query_one("include_archived") not in ("1", "true", "yes"):
        clauses.append("a.archived_at IS NULL")
    return clauses, values, active


def _list_query(ctx: RequestContext, workspace_id: str) -> tuple[str, list, dict]:
    clauses, values, active = _filter_state(ctx, workspace_id)
    return " AND ".join(clauses), values, active


def _paginate(ctx: RequestContext, total: int) -> tuple[int, int, int]:
    try:
        page_size = int(ctx.query_one("page_size", "25"))
    except ValueError:
        page_size = 25
    page_size = 25 if page_size not in (25, 50, 100) else page_size
    try:
        page = max(1, int(ctx.query_one("page", "1")))
    except ValueError:
        page = 1
    total_pages = max(1, (total + page_size - 1) // page_size)
    page = min(page, total_pages)
    return page, page_size, total_pages


def list_accounts(ctx: RequestContext) -> dict:
    workspace_id = resolve_workspace(ctx)
    where, values, active = _list_query(ctx, workspace_id)
    total = ctx.conn.execute(
        f"SELECT COUNT(*) FROM accounts a WHERE {where}", values
    ).fetchone()[0]

    # Legacy clients pass limit without a page.  They receive a bounded list
    # with the same pagination metadata.
    legacy_limit = None
    if not ctx.query_one("page") and ctx.query_one("limit"):
        try:
            legacy_limit = max(1, min(int(ctx.query_one("limit")), 1000))
        except ValueError:
            legacy_limit = None
    page, page_size, total_pages = _paginate(ctx, total)
    if legacy_limit is not None:
        page, page_size = 1, legacy_limit
        total_pages = max(1, (total + page_size - 1) // page_size)

    sort = normalization.strip_text(ctx.query_one("sort"), 40)
    order = SORT_OPTIONS.get(sort, SORT_OPTIONS["lead_desc"])
    offset = (page - 1) * page_size
    rows = ctx.conn.execute(
        f"SELECT a.*, {CLASSIFICATION_SQL} AS classification, "
        "(SELECT COUNT(*) FROM jobs j WHERE j.account_id = a.id "
        " AND j.workspace_id = a.workspace_id) AS job_count, "
        "(SELECT COUNT(*) FROM signals s WHERE s.account_id = a.id "
        " AND s.workspace_id = a.workspace_id) AS signal_count, "
        "(SELECT COUNT(*) FROM contacts c WHERE c.account_id = a.id "
        " AND c.workspace_id = a.workspace_id) AS contact_count, "
        "(SELECT COUNT(*) FROM contacts c WHERE c.account_id = a.id "
        " AND c.workspace_id = a.workspace_id AND c.email_status = 'verified') "
        " AS verified_contact_count, "
        "(SELECT COUNT(*) FROM campaign_accounts ca WHERE ca.account_id = a.id) "
        " AS campaign_count, "
        "(SELECT COALESCE(NULLIF(c.name, ''), c.email, c.role) FROM contacts c "
        " WHERE c.account_id = a.id AND c.workspace_id = a.workspace_id "
        " ORDER BY c.is_primary DESC, c.created_at ASC LIMIT 1) AS primary_contact_name, "
        "(SELECT c.email FROM contacts c WHERE c.account_id = a.id "
        " AND c.workspace_id = a.workspace_id ORDER BY c.is_primary DESC, "
        " c.created_at ASC LIMIT 1) AS primary_contact_email "
        f"FROM accounts a WHERE {where} ORDER BY {order} LIMIT ? OFFSET ?",
        [*values, page_size, offset],
    ).fetchall()
    return {
        "ok": True,
        "accounts": [_account_payload(row) for row in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
        "active_filters": active,
        "sort": sort or "lead_desc",
        "classifications": list(CLASSIFICATIONS),
    }


def account_facets(ctx: RequestContext) -> dict:
    workspace_id = resolve_workspace(ctx)

    def values(column: str, label: str) -> list[dict]:
        rows = ctx.conn.execute(
            f"SELECT COALESCE(NULLIF({column}, ''), '') AS value, COUNT(*) AS count "
            f"FROM accounts WHERE workspace_id = ? AND archived_at IS NULL "
            f"GROUP BY {column} ORDER BY count DESC, value COLLATE NOCASE LIMIT 200",
            (workspace_id,),
        ).fetchall()
        return [
            {"value": row["value"], "label": row["value"] or f"No {label}",
             "count": int(row["count"])}
            for row in rows
        ]

    stages = ctx.conn.execute(
        "SELECT stage AS value, COUNT(*) AS count FROM accounts "
        "WHERE workspace_id = ? AND archived_at IS NULL GROUP BY stage",
        (workspace_id,),
    ).fetchall()
    return {
        "ok": True,
        "categories": values("category", "category"),
        "locations": values("location", "location"),
        "sources": values("source", "source"),
        "stages": [{"value": row["value"], "label": row["value"].title(),
                    "count": int(row["count"])} for row in stages],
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
        "SELECT c.id, c.name, c.status, c.created_at, ca.added_at "
        "FROM campaigns c JOIN campaign_accounts ca ON ca.campaign_id = c.id "
        "WHERE ca.account_id = ? AND c.workspace_id = ? "
        "ORDER BY c.updated_at DESC",
        (row["id"], row["workspace_id"]),
    ).fetchall()
    activities = ctx.conn.execute(
        "SELECT * FROM activities WHERE account_id = ? AND workspace_id = ? "
        "ORDER BY created_at DESC, id DESC LIMIT 40",
        (row["id"], row["workspace_id"]),
    ).fetchall()
    review_history = ctx.conn.execute(
        "SELECT id, research_job_id, status, confidence, lead_score, "
        "rejection_reason, created_at, reviewed_at FROM review_queue "
        "WHERE workspace_id = ? AND (promoted_account_id = ? OR "
        "json_extract(candidate_data, '$.existing_account_id') = ?) "
        "ORDER BY created_at DESC LIMIT 20",
        (ctx.workspace_id, row["id"], row["id"]),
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
        "account": {
            **_account_payload(row),
            **counts,
            "primary_contact": _primary_contact(ctx, row["id"]),
            "classification": ctx.conn.execute(
                f"SELECT {CLASSIFICATION_SQL} FROM accounts a WHERE a.id = ?",
                (row["id"],),
            ).fetchone()[0],
        },
        "jobs": [dict(item) for item in jobs],
        "signals": [dict(item) for item in signals],
        "contacts": contact_payloads,
        "campaigns": [dict(item) for item in campaigns],
        "pitches": pitching.latest_pitches(
            ctx.conn, ctx.workspace_id, row["id"], limit=1
        ),
        "activities": [activity_payload(item) for item in activities],
        "review_history": [dict(item) for item in review_history],
    }


def create_account(ctx: RequestContext) -> tuple[int, dict]:
    payload = require_object(ctx.body)
    workspace_id = resolve_workspace(ctx)
    candidate = discovery.Candidate(
        name=require_str(payload, "name", 220),
        website=optional_str(payload, "website", "", 1200),
        category=optional_str(payload, "category", "", 120),
        location=optional_str(payload, "location", "", 180),
        description=optional_str(payload, "description", "", 1200),
        source="manual",
        source_url=optional_str(payload, "source_url", "", 1200),
        confidence=0.8,
    )
    result = discovery.upsert_candidates(
        ctx.conn, workspace_id, [candidate],
        activity_subject="Manual account added",
    )
    account_id = result["account_ids"][0] if result["account_ids"] else None
    if not account_id:
        raise ApiError(400, "INVALID_ACCOUNT", "Account could not be created")
    account = require_workspace_entity(ctx, "accounts", account_id)
    return 201, {
        "ok": True,
        "created": result["created"],
        "existing": result["existing"],
        "account": _account_payload(account),
    }


def update_account(ctx: RequestContext) -> dict:
    payload = require_object(ctx.body)
    current = require_workspace_entity(ctx, "accounts", ctx.path_params["id"])
    name = (
        require_str(payload, "name", 220) if "name" in payload
        else current["name"]
    )
    domain = optional_str(payload, "domain", current["domain"], 255)
    domain_norm = normalization.normalize_domain(domain or current["source_url"])
    location = optional_str(payload, "location", current["location"], 180)
    qualification = optional_str(
        payload, "qualification_status", current["qualification_status"], 40
    ).lower()
    if qualification not in QUALIFICATION_STATUSES:
        raise ApiError(
            400, "INVALID_FIELD",
            "qualification_status must be one of: " +
            ", ".join(QUALIFICATION_STATUSES),
            {"field": "qualification_status"},
        )
    now = normalization.utc_now_iso()
    ctx.conn.execute(
        "UPDATE accounts SET name = ?, name_norm = ?, domain = ?, domain_norm = ?, "
        "category = ?, location = ?, location_norm = ?, description = ?, notes = ?, "
        "qualification_status = ?, source_url = ?, updated_at = ? "
        "WHERE id = ? AND workspace_id = ?",
        (
            name,
            normalization.normalize_name(name),
            domain,
            domain_norm,
            optional_str(payload, "category", current["category"], 120),
            location,
            normalization.normalize_location(location),
            optional_str(payload, "description", current["description"], 3000),
            optional_str(payload, "notes", current["notes"], 5000),
            qualification,
            optional_str(payload, "source_url", current["source_url"], 1200),
            now,
            current["id"],
            ctx.workspace_id,
        ),
    )
    database.record_activity(
        ctx.conn, ctx.workspace_id, "account_updated",
        account_id=current["id"], subject="Account information edited",
        metadata={"qualification_status": qualification},
    )
    row = require_workspace_entity(ctx, "accounts", current["id"])
    return {"ok": True, "account": _account_payload(row)}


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


def _bulk_ids(ctx: RequestContext, payload: dict) -> list[str]:
    ids = payload.get("account_ids")
    if not isinstance(ids, list) or not ids:
        raise ApiError(400, "MISSING_FIELD", "account_ids must be a non-empty list",
                       {"field": "account_ids"})
    clean = [normalization.strip_text(item, 100) for item in ids if item]
    if not clean:
        raise ApiError(400, "MISSING_FIELD", "account_ids must be a non-empty list",
                       {"field": "account_ids"})
    rows = ctx.conn.execute(
        "SELECT id FROM accounts WHERE workspace_id = ? AND id IN "
        f"({','.join('?' for _ in clean)})",
        (ctx.workspace_id, *clean),
    ).fetchall()
    return [row[0] for row in rows]


def bulk_accounts(ctx: RequestContext) -> dict:
    payload = require_object(ctx.body)
    resolve_workspace(ctx)
    operation = optional_str(payload, "operation", "", 40).lower()
    ids = _bulk_ids(ctx, payload)
    updated = 0
    skipped: list[dict] = []
    now = normalization.utc_now_iso()

    if operation == "stage":
        stage = optional_str(payload, "stage", "", 40).lower()
        if stage not in STAGES:
            raise ApiError(400, "INVALID_FIELD", "stage is not valid",
                           {"field": "stage"})
        with database.transaction(ctx.conn):
            for account_id in ids:
                row = ctx.conn.execute(
                    "SELECT * FROM accounts WHERE id = ? AND workspace_id = ?",
                    (account_id, ctx.workspace_id),
                ).fetchone()
                if not row:
                    continue
                if stage in ("contacted", "replied", "meeting", "won"):
                    contact = ctx.conn.execute(
                        "SELECT email FROM contacts WHERE account_id = ? "
                        "AND workspace_id = ? AND email <> '' ORDER BY "
                        "is_primary DESC, created_at ASC LIMIT 1",
                        (account_id, ctx.workspace_id),
                    ).fetchone()
                    if contact:
                        match = enrichment.suppression_match(
                            ctx.conn, ctx.workspace_id, email=contact["email"]
                        )
                        if match:
                            skipped.append({
                                "account_id": account_id,
                                "reason": "Suppressed contact",
                            })
                            continue
                ctx.conn.execute(
                    "UPDATE accounts SET stage = ?, last_touch = ?, updated_at = ? "
                    "WHERE id = ? AND workspace_id = ?",
                    (stage, now if stage != "discovered" else row["last_touch"],
                     now, account_id, ctx.workspace_id),
                )
                database.record_activity(
                    ctx.conn, ctx.workspace_id, "stage_change",
                    account_id=account_id,
                    subject=f"Bulk stage update: {row['stage']} -> {stage}",
                    metadata={"from": row["stage"], "to": stage, "bulk": True},
                )
                updated += 1
    elif operation == "qualification":
        status = optional_str(payload, "qualification_status", "", 40).lower()
        if status not in QUALIFICATION_STATUSES:
            raise ApiError(400, "INVALID_FIELD",
                           "qualification_status is not valid",
                           {"field": "qualification_status"})
        with database.transaction(ctx.conn):
            for account_id in ids:
                ctx.conn.execute(
                    "UPDATE accounts SET qualification_status = ?, updated_at = ? "
                    "WHERE id = ? AND workspace_id = ?",
                    (status, now, account_id, ctx.workspace_id),
                )
                database.record_activity(
                    ctx.conn, ctx.workspace_id, "qualification_change",
                    account_id=account_id,
                    subject=f"Bulk qualification: {status}",
                    metadata={"qualification_status": status},
                )
                updated += 1
    elif operation == "campaign":
        campaign_id = optional_str(payload, "campaign_id", "", 100)
        if not campaign_id:
            raise ApiError(400, "MISSING_FIELD", "campaign_id is required",
                           {"field": "campaign_id"})
        require_workspace_entity(ctx, "campaigns", campaign_id)
        with database.transaction(ctx.conn):
            for account_id in ids:
                ctx.conn.execute(
                    "INSERT OR IGNORE INTO campaign_accounts "
                    "(campaign_id, account_id, added_at) VALUES (?,?,?)",
                    (campaign_id, account_id, now),
                )
                updated += 1
    elif operation == "delete":
        with database.transaction(ctx.conn):
            for account_id in ids:
                ctx.conn.execute(
                    "DELETE FROM accounts WHERE id = ? AND workspace_id = ?",
                    (account_id, ctx.workspace_id),
                )
                updated += 1
    elif operation == "rescore":
        icp = _selected_icp(ctx, payload)
        settings = settings_store.load_settings()
        for account_id in ids:
            result = scoring.score_account_by_id(
                ctx.conn, ctx.workspace_id, account_id, icp=icp, settings=settings
            )
            if result:
                updated += 1
    else:
        raise ApiError(
            400, "INVALID_OPERATION",
            "operation must be stage, qualification, campaign, rescore, or delete",
        )
    return {
        "ok": True,
        "operation": operation,
        "updated": updated,
        "skipped": skipped,
        "requested": len(ids),
    }


def export_accounts(ctx: RequestContext) -> dict:
    workspace_id = resolve_workspace(ctx)
    where, values, active = _list_query(ctx, workspace_id)
    rows = ctx.conn.execute(
        f"SELECT a.*, {CLASSIFICATION_SQL} AS classification "
        f"FROM accounts a WHERE {where} ORDER BY a.lead_score DESC LIMIT 10000",
        values,
    ).fetchall()
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow([
        "name", "domain", "website", "industry", "location", "description",
        "lead_score", "fit_score", "intent_score", "stage", "classification",
        "qualification_status", "primary_contact_name", "primary_contact_email",
        "contact_count", "signal_count", "campaign_count", "source",
        "date_discovered", "last_updated", "notes",
    ])
    for row in rows:
        primary = _primary_contact(ctx, row["id"])
        writer.writerow([
            row["name"], row["domain"],
            f"https://{row['domain']}" if row["domain"] else row["source_url"],
            row["category"], row["location"], row["description"],
            row["lead_score"], row["fit_score"], row["intent_score"],
            row["stage"], row["classification"], row["qualification_status"],
            (primary or {}).get("name", ""), (primary or {}).get("email", ""),
            ctx.conn.execute(
                "SELECT COUNT(*) FROM contacts WHERE account_id = ? AND "
                "workspace_id = ?", (row["id"], workspace_id),
            ).fetchone()[0],
            ctx.conn.execute(
                "SELECT COUNT(*) FROM signals WHERE account_id = ? AND "
                "workspace_id = ?", (row["id"], workspace_id),
            ).fetchone()[0],
            ctx.conn.execute(
                "SELECT COUNT(*) FROM campaign_accounts WHERE account_id = ?",
                (row["id"],),
            ).fetchone()[0],
            row["source"], row["first_seen"], row["updated_at"],
            row["notes"] if "notes" in row.keys() else "",
        ])
    return {
        "ok": True,
        "csv": stream.getvalue(),
        "filename": "leadforge-accounts-export.csv",
        "rows": len(rows),
        "active_filters": active,
    }


# ── saved views ─────────────────────────────────────────────────────────────

def list_saved_views(ctx: RequestContext) -> dict:
    workspace_id = resolve_workspace(ctx)
    entity_type = normalization.strip_text(
        ctx.query_one("entity_type", "accounts"), 40
    ) or "accounts"
    rows = ctx.conn.execute(
        "SELECT * FROM saved_views WHERE workspace_id = ? AND entity_type = ? "
        "ORDER BY name COLLATE NOCASE",
        (workspace_id, entity_type),
    ).fetchall()
    views = []
    for row in rows:
        data = dict(row)
        data["filters"] = normalization.json_loads(data.get("filters"), {})
        data["sort_config"] = normalization.json_loads(data.get("sort_config"), {})
        views.append(data)
    return {"ok": True, "saved_views": views}


def create_saved_view(ctx: RequestContext) -> tuple[int, dict]:
    payload = require_object(ctx.body)
    workspace_id = resolve_workspace(ctx)
    name = require_str(payload, "name", 120)
    entity_type = optional_str(payload, "entity_type", "accounts", 40) or "accounts"
    if entity_type != "accounts":
        raise ApiError(400, "INVALID_FIELD", "Only accounts views are supported",
                       {"field": "entity_type"})
    filters = payload.get("filters") or {}
    sort_config = payload.get("sort_config") or {}
    if not isinstance(filters, dict) or not isinstance(sort_config, dict):
        raise ApiError(400, "INVALID_FIELD", "filters and sort_config must be objects")
    view_id = normalization.new_id()
    now = normalization.utc_now_iso()
    ctx.conn.execute(
        "INSERT INTO saved_views (id, workspace_id, name, entity_type, filters, "
        "sort_config, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
        (view_id, workspace_id, name, entity_type,
         normalization.json_dumps(filters), normalization.json_dumps(sort_config),
         now, now),
    )
    return 201, {"ok": True, "saved_view": _saved_view(ctx, view_id)}


def _saved_view(ctx: RequestContext, view_id: str) -> dict:
    row = require_workspace_entity(ctx, "saved_views", view_id)
    data = dict(row)
    data["filters"] = normalization.json_loads(data.get("filters"), {})
    data["sort_config"] = normalization.json_loads(data.get("sort_config"), {})
    return data


def update_saved_view(ctx: RequestContext) -> dict:
    payload = require_object(ctx.body)
    current = require_workspace_entity(ctx, "saved_views", ctx.path_params["id"])
    name = require_str(payload, "name", 120) if "name" in payload else current["name"]
    filters = payload.get("filters", normalization.json_loads(current["filters"], {}))
    sort_config = payload.get(
        "sort_config", normalization.json_loads(current["sort_config"], {})
    )
    if not isinstance(filters, dict) or not isinstance(sort_config, dict):
        raise ApiError(400, "INVALID_FIELD", "filters and sort_config must be objects")
    ctx.conn.execute(
        "UPDATE saved_views SET name = ?, filters = ?, sort_config = ?, "
        "updated_at = ? WHERE id = ? AND workspace_id = ?",
        (name, normalization.json_dumps(filters),
         normalization.json_dumps(sort_config), normalization.utc_now_iso(),
         current["id"], ctx.workspace_id),
    )
    return {"ok": True, "saved_view": _saved_view(ctx, current["id"])}


def delete_saved_view(ctx: RequestContext) -> dict:
    current = require_workspace_entity(ctx, "saved_views", ctx.path_params["id"])
    ctx.conn.execute(
        "DELETE FROM saved_views WHERE id = ? AND workspace_id = ?",
        (current["id"], ctx.workspace_id),
    )
    return {"ok": True, "deleted": current["id"]}
