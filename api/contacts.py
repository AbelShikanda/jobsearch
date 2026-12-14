"""Contact, signal, suppression, and account-enrichment handlers."""
from __future__ import annotations

import database
import enrichment
import models
import normalization
import settings_store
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


def list_all_contacts(ctx: RequestContext) -> dict:
    """Workspace-wide contact directory with server-side pagination."""
    workspace_id = resolve_workspace(ctx)
    query = normalization.strip_text(ctx.query_one("q"), 120)
    account_id = normalization.strip_text(ctx.query_one("account_id"), 100)
    status = normalization.strip_text(ctx.query_one("email_status"), 30)
    clauses = ["c.workspace_id = ?"]
    values: list = [workspace_id]
    if query:
        clauses.append("(c.name LIKE ? OR c.email LIKE ? OR c.role LIKE ? "
                       "OR a.name LIKE ?)")
        like = f"%{query}%"
        values.extend([like, like, like, like])
    if account_id:
        clauses.append("c.account_id = ?")
        values.append(account_id)
    if status:
        clauses.append("c.email_status = ?")
        values.append(status)
    try:
        page_size = int(ctx.query_one("page_size", "50"))
    except ValueError:
        page_size = 50
    page_size = 50 if page_size not in (25, 50, 100) else page_size
    try:
        page = max(1, int(ctx.query_one("page", "1")))
    except ValueError:
        page = 1
    where = " AND ".join(clauses)
    total = ctx.conn.execute(
        f"SELECT COUNT(*) FROM contacts c JOIN accounts a ON a.id = c.account_id "
        f"WHERE {where}", values,
    ).fetchone()[0]
    total_pages = max(1, (total + page_size - 1) // page_size)
    page = min(page, total_pages)
    rows = ctx.conn.execute(
        "SELECT c.*, a.name AS account_name, a.domain AS account_domain, "
        "a.stage AS account_stage FROM contacts c "
        "JOIN accounts a ON a.id = c.account_id "
        f"WHERE {where} ORDER BY c.created_at DESC LIMIT ? OFFSET ?",
        [*values, page_size, (page - 1) * page_size],
    ).fetchall()
    return {
        "ok": True,
        "contacts": [_contact_payload(ctx, row) for row in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
    }


def _contact_payload(ctx: RequestContext, row) -> dict:
    data = dict(row)
    match = enrichment.suppression_match(
        ctx.conn, row["workspace_id"], email=row["email"] or ""
    )
    data["suppressed"] = bool(match)
    data["suppression_reason"] = match["reason"] if match else ""
    return data


def _signal_type(payload: dict) -> str:
    value = optional_str(payload, "signal_type", "other", 40).lower()
    if value not in models.SIGNAL_TYPES:
        raise ApiError(
            400, "INVALID_FIELD",
            "signal_type must be one of: " + ", ".join(models.SIGNAL_TYPES),
            {"field": "signal_type"},
        )
    return value


def _validate_contact_email(payload: dict) -> str:
    raw = optional_str(payload, "email", "", 320)
    if not raw:
        return ""
    if not normalization.is_valid_email(raw):
        raise ApiError(400, "INVALID_FIELD", "email is not valid",
                       {"field": "email"})
    return normalization.normalize_email(raw)


def _email_status(payload: dict, current: str = "unknown") -> str:
    status = optional_str(payload, "email_status", current, 20).lower() or current
    if status not in models.EMAIL_STATUSES:
        raise ApiError(400, "INVALID_FIELD",
                       "email_status is not valid", {"field": "email_status"})
    return status


# ── contacts ────────────────────────────────────────────────────────────────

def list_contacts(ctx: RequestContext) -> dict:
    account = require_workspace_entity(ctx, "accounts", ctx.path_params["id"])
    rows = ctx.conn.execute(
        "SELECT * FROM contacts WHERE account_id = ? AND workspace_id = ? "
        "ORDER BY is_primary DESC, name COLLATE NOCASE ASC",
        (account["id"], ctx.workspace_id),
    ).fetchall()
    return {
        "ok": True,
        "contacts": [_contact_payload(ctx, row) for row in rows],
    }


def create_contact(ctx: RequestContext) -> tuple[int, dict]:
    account = require_workspace_entity(ctx, "accounts", ctx.path_params["id"])
    payload = require_object(ctx.body)
    name = optional_str(payload, "name", "", 200)
    email = _validate_contact_email(payload)
    role = optional_str(payload, "role", "", 200)
    if not name and not email and not role:
        raise ApiError(
            400, "MISSING_FIELD",
            "Provide at least a name, role, or email",
        )
    if email:
        exists = ctx.conn.execute(
            "SELECT id FROM contacts WHERE workspace_id = ? AND account_id = ? "
            "AND email_norm = ?",
            (ctx.workspace_id, account["id"], email),
        ).fetchone()
        if exists:
            raise ApiError(409, "CONTACT_EXISTS",
                           "A contact with that email already exists")
    is_primary = optional_bool(payload, "is_primary", False)
    now = normalization.utc_now_iso()
    contact_id = normalization.new_id()
    with database.transaction(ctx.conn):
        if is_primary:
            ctx.conn.execute(
                "UPDATE contacts SET is_primary = 0, updated_at = ? "
                "WHERE workspace_id = ? AND account_id = ?",
                (now, ctx.workspace_id, account["id"]),
            )
        ctx.conn.execute(
            "INSERT INTO contacts (id, workspace_id, account_id, name, role, "
            "email, email_norm, email_status, phone, whatsapp, linkedin_url, "
            "source, confidence, is_primary, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                contact_id,
                ctx.workspace_id,
                account["id"],
                name,
                role,
                email,
                email,
                _email_status(payload),
                optional_str(payload, "phone", "", 80),
                optional_str(payload, "whatsapp", "", 80),
                optional_str(payload, "linkedin_url", "", 500),
                optional_str(payload, "source", "manual", 80) or "manual",
                normalized_confidence(payload),
                1 if is_primary else 0,
                now,
                now,
            ),
        )
    row = ctx.conn.execute(
        "SELECT * FROM contacts WHERE id = ?", (contact_id,)
    ).fetchone()
    database.record_activity(
        ctx.conn, ctx.workspace_id, "contact_added",
        account_id=account["id"], contact_id=contact_id,
        subject=f"Contact added: {name or email or role or 'Unnamed contact'}",
        metadata={"email_status": row["email_status"] if row else "unknown"},
    )
    return 201, {"ok": True, "contact": _contact_payload(ctx, row)}


def normalized_confidence(payload: dict) -> float:
    value = payload.get("confidence", 1.0)
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ApiError(400, "INVALID_FIELD", "confidence must be a number",
                       {"field": "confidence"}) from None
    return max(0.0, min(1.0, number))


def get_contact(ctx: RequestContext) -> dict:
    row = require_workspace_entity(ctx, "contacts", ctx.path_params["id"])
    return {"ok": True, "contact": _contact_payload(ctx, row)}


def update_contact(ctx: RequestContext) -> dict:
    current = require_workspace_entity(ctx, "contacts", ctx.path_params["id"])
    payload = require_object(ctx.body)
    name = optional_str(payload, "name", current["name"], 200)
    role = optional_str(payload, "role", current["role"], 200)
    email = _validate_contact_email(payload) if "email" in payload else current["email"]
    if email and email != current["email_norm"]:
        exists = ctx.conn.execute(
            "SELECT id FROM contacts WHERE workspace_id = ? AND account_id = ? "
            "AND email_norm = ? AND id <> ?",
            (ctx.workspace_id, current["account_id"], email, current["id"]),
        ).fetchone()
        if exists:
            raise ApiError(409, "CONTACT_EXISTS",
                           "A contact with that email already exists")
    status = _email_status(payload, current["email_status"])
    is_primary = optional_bool(payload, "is_primary", bool(current["is_primary"]))
    now = normalization.utc_now_iso()
    with database.transaction(ctx.conn):
        if is_primary:
            ctx.conn.execute(
                "UPDATE contacts SET is_primary = 0, updated_at = ? "
                "WHERE workspace_id = ? AND account_id = ? AND id <> ?",
                (now, ctx.workspace_id, current["account_id"], current["id"]),
            )
        ctx.conn.execute(
            "UPDATE contacts SET name = ?, role = ?, email = ?, email_norm = ?, "
            "email_status = ?, phone = ?, whatsapp = ?, linkedin_url = ?, "
            "source = ?, confidence = ?, is_primary = ?, updated_at = ? "
            "WHERE id = ? AND workspace_id = ?",
            (
                name,
                role,
                email,
                normalization.normalize_email(email),
                status,
                optional_str(payload, "phone", current["phone"], 80),
                optional_str(payload, "whatsapp", current["whatsapp"], 80),
                optional_str(payload, "linkedin_url", current["linkedin_url"], 500),
                optional_str(payload, "source", current["source"], 80),
                normalized_confidence(payload) if "confidence" in payload
                else float(current["confidence"] or 0),
                1 if is_primary else 0,
                now,
                current["id"],
                ctx.workspace_id,
            ),
        )
    row = ctx.conn.execute(
        "SELECT * FROM contacts WHERE id = ?", (current["id"],)
    ).fetchone()
    return {"ok": True, "contact": _contact_payload(ctx, row)}


def delete_contact(ctx: RequestContext) -> dict:
    current = require_workspace_entity(ctx, "contacts", ctx.path_params["id"])
    ctx.conn.execute(
        "DELETE FROM contacts WHERE id = ? AND workspace_id = ?",
        (current["id"], ctx.workspace_id),
    )
    return {"ok": True, "deleted": current["id"]}


# ── signals ─────────────────────────────────────────────────────────────────

def list_signals(ctx: RequestContext) -> dict:
    account = require_workspace_entity(ctx, "accounts", ctx.path_params["id"])
    rows = ctx.conn.execute(
        "SELECT * FROM signals WHERE account_id = ? AND workspace_id = ? "
        "ORDER BY observed_at DESC",
        (account["id"], ctx.workspace_id),
    ).fetchall()
    return {"ok": True, "signals": [dict(row) for row in rows]}


def create_signal(ctx: RequestContext) -> tuple[int, dict]:
    account = require_workspace_entity(ctx, "accounts", ctx.path_params["id"])
    payload = require_object(ctx.body)
    signal_type = _signal_type(payload)
    description = optional_str(payload, "description", "", 500)
    evidence = optional_str(payload, "evidence", "", 1000)
    if not description and not evidence:
        raise ApiError(400, "MISSING_FIELD",
                       "Signal description or evidence is required")
    signal = enrichment.signal_from_payload({
        **payload,
        "signal_type": signal_type,
        "description": description,
        "evidence": evidence,
    })
    if not signal:
        raise ApiError(400, "INVALID_FIELD", "Signal is not valid")
    existing = ctx.conn.execute(
        "SELECT * FROM signals WHERE workspace_id = ? AND account_id = ? "
        "AND fingerprint = ?",
        (ctx.workspace_id, account["id"], signal["fingerprint"]),
    ).fetchone()
    if existing:
        return 200, {"ok": True, "signal": dict(existing), "existing": True}
    signal_id = normalization.new_id()
    now = normalization.utc_now_iso()
    ctx.conn.execute(
        "INSERT INTO signals (id, workspace_id, account_id, signal_type, "
        "description, evidence, source_url, observed_at, confidence, "
        "fingerprint, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (
            signal_id, ctx.workspace_id, account["id"], signal["signal_type"],
            signal["description"], signal["evidence"], signal["source_url"],
            signal["observed_at"], signal["confidence"], signal["fingerprint"],
            now,
        ),
    )
    row = ctx.conn.execute("SELECT * FROM signals WHERE id = ?", (signal_id,)).fetchone()
    database.record_activity(
        ctx.conn, ctx.workspace_id, "signal_added",
        account_id=account["id"],
        subject=f"Signal detected: {signal['signal_type']}",
        body=signal["description"][:500],
        metadata={"signal_id": signal_id, "confidence": signal["confidence"]},
    )
    return 201, {"ok": True, "signal": dict(row), "existing": False}


def delete_signal(ctx: RequestContext) -> dict:
    current = require_workspace_entity(ctx, "signals", ctx.path_params["id"])
    ctx.conn.execute(
        "DELETE FROM signals WHERE id = ? AND workspace_id = ?",
        (current["id"], ctx.workspace_id),
    )
    return {"ok": True, "deleted": current["id"]}


# ── suppressions ────────────────────────────────────────────────────────────

def list_suppressions(ctx: RequestContext) -> dict:
    workspace_id = resolve_workspace(ctx)
    rows = ctx.conn.execute(
        "SELECT * FROM suppressions WHERE workspace_id = ? ORDER BY created_at DESC",
        (workspace_id,),
    ).fetchall()
    return {"ok": True, "suppressions": [dict(row) for row in rows]}


def create_suppression(ctx: RequestContext) -> tuple[int, dict]:
    workspace_id = resolve_workspace(ctx)
    payload = require_object(ctx.body)
    email = optional_str(payload, "email", "", 320)
    domain = optional_str(payload, "domain", "", 255)
    if email and not normalization.is_valid_email(email):
        raise ApiError(400, "INVALID_FIELD", "email is not valid",
                       {"field": "email"})
    if not email and not domain:
        raise ApiError(400, "MISSING_FIELD", "email or domain is required")
    row = enrichment.add_suppression(
        ctx.conn,
        workspace_id,
        email=email,
        domain=domain,
        reason=optional_str(payload, "reason", "", 500),
    )
    return 201, {"ok": True, "suppression": row}


def delete_suppression(ctx: RequestContext) -> dict:
    current = require_workspace_entity(ctx, "suppressions", ctx.path_params["id"])
    ctx.conn.execute(
        "DELETE FROM suppressions WHERE id = ? AND workspace_id = ?",
        (current["id"], ctx.workspace_id),
    )
    return {"ok": True, "deleted": current["id"]}


def check_suppression(ctx: RequestContext) -> dict:
    resolve_workspace(ctx)
    payload = require_object(ctx.body)
    email = optional_str(payload, "email", "", 320)
    domain = optional_str(payload, "domain", "", 255)
    if email and not normalization.is_valid_email(email):
        raise ApiError(400, "INVALID_FIELD", "email is not valid",
                       {"field": "email"})
    if not email and not domain:
        raise ApiError(400, "MISSING_FIELD", "email or domain is required")
    row = enrichment.suppression_match(
        ctx.conn, ctx.workspace_id, email=email, domain=domain
    )
    return {"ok": True, "suppressed": bool(row),
            "suppression": dict(row) if row else None}


# ── enrichment ──────────────────────────────────────────────────────────────

def enrich(ctx: RequestContext) -> dict:
    account = require_workspace_entity(ctx, "accounts", ctx.path_params["id"])
    result = enrichment.enrich_account(
        ctx.conn,
        ctx.workspace_id,
        account,
        settings=settings_store.load_settings(),
    )
    return {"ok": True, **result}
