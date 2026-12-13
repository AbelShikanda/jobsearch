"""Contact finding, signal collection, and suppression helpers.

Public information only.  LLM output is normalized and never treated as
verified without an explicit status.  Every provider failure is returned as a
structured error rather than filled with invented data.
"""
from __future__ import annotations

import hashlib
import logging

import database
import models
import normalization
import settings_store
from llm.client import LLMClient, LLMError
from llm.prompts import (
    CONTACT_SCHEMA,
    SIGNAL_SCHEMA,
    SYSTEM_JSON,
    contact_prompt,
    signal_prompt,
)
from llm.web_search import search_web

log = logging.getLogger("leadforge.enrichment")


def _row_dict(row) -> dict:
    return dict(row) if row is not None else {}


def _confidence(value) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, min(1.0, number))


def _decode_list(value) -> list:
    parsed = normalization.json_loads(value, [])
    return parsed if isinstance(parsed, list) else []


def contact_from_payload(payload: dict) -> dict | None:
    if not isinstance(payload, dict):
        return None
    name = normalization.strip_text(payload.get("name"), 200)
    role = normalization.strip_text(payload.get("role"), 200)
    raw_email = normalization.strip_text(payload.get("email"), 320)
    email = normalization.normalize_email(raw_email)
    status = normalization.strip_text(payload.get("email_status"), 20).lower()
    if status not in models.EMAIL_STATUSES:
        status = "unknown"
    if not email:
        status = "invalid" if raw_email else "unknown"
    if not name and not email and not role:
        return None
    return {
        "name": name,
        "role": role,
        "email": email,
        "email_norm": email,
        "email_status": status,
        "phone": normalization.strip_text(payload.get("phone"), 80),
        "whatsapp": normalization.strip_text(payload.get("whatsapp"), 80),
        "linkedin_url": normalization.strip_text(payload.get("linkedin_url"), 500),
        "source": normalization.strip_text(payload.get("source"), 80) or "llm",
        "confidence": _confidence(payload.get("confidence")),
    }


def signal_from_payload(payload: dict) -> dict | None:
    if not isinstance(payload, dict):
        return None
    signal_type = normalization.strip_text(payload.get("signal_type"), 40).lower()
    if signal_type not in models.SIGNAL_TYPES:
        signal_type = "other"
    description = normalization.strip_text(payload.get("description"), 500)
    evidence = normalization.strip_text(payload.get("evidence"), 1000)
    source_url = normalization.strip_text(payload.get("source_url"), 1200)
    if not description and not evidence:
        return None
    observed_at = normalization.strip_text(payload.get("observed_at")) or normalization.utc_now_iso()
    fingerprint = hashlib.sha256(
        f"{signal_type}|{description.lower().strip()}|{source_url.strip()}".encode()
    ).hexdigest()[:24]
    return {
        "signal_type": signal_type,
        "description": description,
        "evidence": evidence,
        "source_url": source_url,
        "observed_at": observed_at,
        "confidence": _confidence(payload.get("confidence")),
        "fingerprint": fingerprint,
    }


def find_contacts(
    client: LLMClient,
    account: dict,
    *,
    website_text: str = "",
    model: str | None = None,
) -> tuple[list[dict], list[dict]]:
    errors: list[dict] = []
    if not client.available():
        return [], [{
            "provider": "openai",
            "code": "LLM_NOT_CONFIGURED",
            "message": "Add an OpenAI key to use AI contact finding.",
        }]
    try:
        result = client.structured(
            contact_prompt(account=account, website_text=website_text),
            CONTACT_SCHEMA,
            system=SYSTEM_JSON,
            model=model,
            max_tokens=1400,
            name="contacts",
        )
    except LLMError as exc:
        return [], [{
            "provider": "openai",
            "code": exc.code,
            "message": normalization.strip_text(str(exc), 300),
        }]
    contacts = []
    for item in (result.data or {}).get("contacts", []) or []:
        contact = contact_from_payload(item)
        if contact:
            contacts.append(contact)
    return contacts, errors


def collect_signals(
    client: LLMClient,
    account: dict,
    *,
    search_results: list[dict] | None = None,
    model: str | None = None,
) -> tuple[list[dict], list[dict]]:
    errors: list[dict] = []
    if not client.available():
        return [], [{
            "provider": "openai",
            "code": "LLM_NOT_CONFIGURED",
            "message": "Add an OpenAI key to use AI signal collection.",
        }]
    try:
        result = client.structured(
            signal_prompt(account=account, search_results=search_results or []),
            SIGNAL_SCHEMA,
            system=SYSTEM_JSON,
            model=model,
            max_tokens=1400,
            name="signals",
        )
    except LLMError as exc:
        return [], [{
            "provider": "openai",
            "code": exc.code,
            "message": normalization.strip_text(str(exc), 300),
        }]
    signals = []
    for item in (result.data or {}).get("signals", []) or []:
        signal = signal_from_payload(item)
        if signal:
            signals.append(signal)
    return signals, errors


# ── persistence ─────────────────────────────────────────────────────────────

def _contact_exists(conn, workspace_id: str, account_id: str, email: str):
    if not email:
        return None
    return conn.execute(
        "SELECT * FROM contacts WHERE workspace_id = ? AND account_id = ? "
        "AND email_norm = ?",
        (workspace_id, account_id, email),
    ).fetchone()


def upsert_contacts(
    conn, workspace_id: str, account_id: str, contacts: list[dict]
) -> dict:
    now = normalization.utc_now_iso()
    created = 0
    updated = 0
    has_primary = conn.execute(
        "SELECT 1 FROM contacts WHERE workspace_id = ? AND account_id = ? "
        "AND is_primary = 1 LIMIT 1",
        (workspace_id, account_id),
    ).fetchone() is not None
    with database.transaction(conn):
        for item in contacts:
            email = normalization.normalize_email(item.get("email"))
            existing = _contact_exists(conn, workspace_id, account_id, email)
            if existing:
                updates = []
                values = []
                for field in ("name", "role", "phone", "whatsapp", "linkedin_url"):
                    if not existing[field] and item.get(field):
                        updates.append(f"{field} = ?")
                        values.append(item[field])
                if existing["email_status"] in ("unknown", "unverified") and item.get("email_status") in (
                    "verified", "inferred"
                ):
                    updates.append("email_status = ?")
                    values.append(item["email_status"])
                if _confidence(item.get("confidence")) > float(existing["confidence"] or 0):
                    updates.append("confidence = ?")
                    values.append(_confidence(item.get("confidence")))
                if updates:
                    updates.append("updated_at = ?")
                    values.append(now)
                    values.append(existing["id"])
                    conn.execute(
                        f"UPDATE contacts SET {', '.join(updates)} WHERE id = ?",
                        values,
                    )
                updated += 1
                continue

            contact_id = normalization.new_id()
            primary = 0 if has_primary else 1
            if primary:
                has_primary = True
            conn.execute(
                "INSERT INTO contacts (id, workspace_id, account_id, name, role, "
                "email, email_norm, email_status, phone, whatsapp, linkedin_url, "
                "source, confidence, is_primary, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    contact_id,
                    workspace_id,
                    account_id,
                    item.get("name", ""),
                    item.get("role", ""),
                    item.get("email", ""),
                    item.get("email_norm", email),
                    item.get("email_status", "unknown"),
                    item.get("phone", ""),
                    item.get("whatsapp", ""),
                    item.get("linkedin_url", ""),
                    item.get("source", ""),
                    _confidence(item.get("confidence")),
                    primary,
                    now,
                    now,
                ),
            )
            created += 1
    return {"created": created, "updated": updated}


def upsert_signals(
    conn, workspace_id: str, account_id: str, signals: list[dict]
) -> dict:
    now = normalization.utc_now_iso()
    created = 0
    existing = 0
    with database.transaction(conn):
        for item in signals:
            fingerprint = item.get("fingerprint")
            if not fingerprint:
                normalized = signal_from_payload(item)
                if not normalized:
                    continue
                item = normalized
                fingerprint = item["fingerprint"]
            row = conn.execute(
                "SELECT id FROM signals WHERE workspace_id = ? AND account_id = ? "
                "AND fingerprint = ?",
                (workspace_id, account_id, fingerprint),
            ).fetchone()
            if row:
                existing += 1
                continue
            conn.execute(
                "INSERT INTO signals (id, workspace_id, account_id, signal_type, "
                "description, evidence, source_url, observed_at, confidence, "
                "fingerprint, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    normalization.new_id(),
                    workspace_id,
                    account_id,
                    item.get("signal_type", "other"),
                    item.get("description", ""),
                    item.get("evidence", ""),
                    item.get("source_url", ""),
                    item.get("observed_at") or now,
                    _confidence(item.get("confidence")),
                    fingerprint,
                    now,
                ),
            )
            created += 1
    return {"created": created, "existing": existing}


# ── suppression ─────────────────────────────────────────────────────────────

def suppression_match(
    conn, workspace_id: str, *, email: str = "", domain: str = ""
):
    email_norm = normalization.normalize_email(email)
    domain_norm = normalization.normalize_domain(domain)
    if email_norm and not domain_norm:
        domain_norm = normalization.email_domain(email_norm)
    clauses = []
    values = [workspace_id]
    if email_norm:
        clauses.append("email_norm = ?")
        values.append(email_norm)
    if domain_norm:
        clauses.append("domain_norm = ?")
        values.append(domain_norm)
    if not clauses:
        return None
    row = conn.execute(
        f"SELECT * FROM suppressions WHERE workspace_id = ? AND ("
        f"{' OR '.join(clauses)}) ORDER BY created_at DESC LIMIT 1",
        values,
    ).fetchone()
    return row


def add_suppression(
    conn, workspace_id: str, *, email: str = "", domain: str = "", reason: str = ""
):
    email_norm = normalization.normalize_email(email)
    domain_norm = normalization.normalize_domain(domain)
    if email_norm and not domain_norm:
        domain_norm = normalization.email_domain(email_norm)
    if not email_norm and not domain_norm:
        raise ValueError("email or domain is required")
    existing = conn.execute(
        "SELECT * FROM suppressions WHERE workspace_id = ? AND "
        "((email_norm <> '' AND email_norm = ?) OR "
        "(domain_norm <> '' AND domain_norm = ?)) LIMIT 1",
        (workspace_id, email_norm, domain_norm),
    ).fetchone()
    if existing:
        return dict(existing)
    suppression_id = normalization.new_id()
    now = normalization.utc_now_iso()
    conn.execute(
        "INSERT INTO suppressions (id, workspace_id, email_norm, domain_norm, "
        "reason, created_at) VALUES (?,?,?,?,?,?)",
        (suppression_id, workspace_id, email_norm, domain_norm,
         normalization.strip_text(reason, 500), now),
    )
    row = conn.execute(
        "SELECT * FROM suppressions WHERE id = ?", (suppression_id,)
    ).fetchone()
    return dict(row) if row else {}


def enrich_account(
    conn,
    workspace_id: str,
    account,
    *,
    settings: dict | None = None,
    client: LLMClient | None = None,
    search_fn=None,
) -> dict:
    account_data = _row_dict(account)
    settings = settings or settings_store.load_settings()
    client = client or LLMClient(settings=settings)
    errors: list[dict] = []
    contacts: list[dict] = []
    signals: list[dict] = []
    search_results: list[dict] = []

    if settings.get("enable_contact_finder", True):
        found, contact_errors = find_contacts(
            client,
            account_data,
            website_text=account_data.get("description", ""),
            model=settings.get("enrichment_model"),
        )
        contacts.extend(found)
        errors.extend(contact_errors)

    if settings.get("enable_signal_collector", True):
        query = " ".join(
            part for part in (
                account_data.get("name"),
                account_data.get("location"),
                "news hiring expansion",
            ) if part
        )
        search_fn = search_fn or search_web
        try:
            response = search_fn(
                query,
                limit=8,
                providers=settings.get("fallback_chain"),
                settings=settings,
            )
            errors.extend(getattr(response, "errors", []) or [])
            search_results = [
                result.to_dict() for result in (getattr(response, "results", []) or [])
            ]
        except Exception as exc:  # noqa: BLE001
            log.warning("Signal search failed: %s", exc)
            errors.append({
                "provider": "web_search",
                "code": "SEARCH_FAILED",
                "message": normalization.strip_text(str(exc), 300),
            })
        found, signal_errors = collect_signals(
            client,
            account_data,
            search_results=search_results,
            model=settings.get("enrichment_model"),
        )
        signals.extend(found)
        errors.extend(signal_errors)

    contact_result = upsert_contacts(
        conn, workspace_id, account_data["id"], contacts
    )
    signal_result = upsert_signals(
        conn, workspace_id, account_data["id"], signals
    )
    database.record_activity(
        conn,
        workspace_id,
        "enrichment",
        account_id=account_data["id"],
        subject=f"Enrichment: {account_data.get('name', 'account')}",
        metadata={
            "contacts_created": contact_result["created"],
            "contacts_updated": contact_result["updated"],
            "signals_created": signal_result["created"],
            "signals_existing": signal_result["existing"],
            "errors": len(errors),
        },
    )
    return {
        "contacts": contact_result,
        "signals": signal_result,
        "errors": errors,
        "contacts_found": len(contacts),
        "signals_found": len(signals),
        "search_results": len(search_results),
    }
