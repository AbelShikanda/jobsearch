"""Draft pitch generation and persistence.

Pitches are drafts only.  OpenAI is the primary writer; the deterministic
PLAYBOOK-backed fallback keeps the five required sections available when no key
is configured.  Nothing here sends email, SMS, WhatsApp, or LinkedIn messages.
"""
from __future__ import annotations

import logging

import normalization
import settings_store
from llm.client import LLMClient, LLMError
from llm.fallbacks import fallback_pitch
from llm.prompts import PITCH_SCHEMA, SYSTEM_JSON, pitch_prompt

log = logging.getLogger("leadforge.pitching")

STYLES = ("product_offer", "custom_build")
SECTIONS = (
    "hook", "identified business pain", "proposed solution",
    "value or proof", "clear call to action",
)


def _row_dict(row) -> dict:
    return dict(row) if row is not None else {}


def _product_dict(product) -> dict | None:
    if not product:
        return None
    data = _row_dict(product)
    features = normalization.json_loads(data.get("features"), [])
    data["features"] = features if isinstance(features, list) else []
    return data


def _signals_list(signals) -> list[dict]:
    output = []
    for signal in signals or []:
        item = _row_dict(signal)
        if item.get("description") or item.get("evidence"):
            output.append({
                "signal_type": item.get("signal_type", "other"),
                "description": item.get("description", ""),
                "evidence": item.get("evidence", ""),
                "source_url": item.get("source_url", ""),
                "observed_at": item.get("observed_at", ""),
                "confidence": item.get("confidence", 0),
            })
    return output


def _valid_pitch(payload, style: str) -> bool:
    if not isinstance(payload, dict):
        return False
    if payload.get("style") not in STYLES or payload.get("style") != style:
        return False
    for field in ("subject", "email_body", "sms", "whatsapp", "linkedin"):
        if not isinstance(payload.get(field), str) or not payload[field].strip():
            return False
    body = payload["email_body"].casefold()
    if not all(marker in body for marker in SECTIONS):
        return False
    if not isinstance(payload.get("evidence_used"), list):
        return False
    return True


def generate_pitch(
    *,
    account,
    product=None,
    signals=None,
    sender=None,
    style: str = "product_offer",
    settings: dict | None = None,
    client: LLMClient | None = None,
    knowledge_context: str = "",
) -> dict:
    style = style if style in STYLES else "product_offer"
    account_data = _row_dict(account)
    product_data = _product_dict(product)
    signal_data = _signals_list(signals)
    sender = sender or {}
    settings = settings or settings_store.load_settings()
    errors: list[dict] = []
    client = client or LLMClient(settings=settings)

    if client.available():
        try:
            result = client.structured(
                pitch_prompt(
                    style=style,
                    account=account_data,
                    product=product_data,
                    signals=signal_data,
                    sender=sender,
                    knowledge_context=knowledge_context,
                ),
                PITCH_SCHEMA,
                system=SYSTEM_JSON,
                model=settings.get("pitch_model"),
                max_tokens=int(settings.get("llm_max_tokens") or 8000),
                temperature=float(settings.get("llm_temperature", 0.35)),
                name="pitch",
            )
            payload = result.data or {}
            if _valid_pitch(payload, style):
                return {
                    "style": style,
                    "subject": payload["subject"],
                    "email_body": payload["email_body"],
                    "sms": payload["sms"],
                    "whatsapp": payload["whatsapp"],
                    "linkedin": payload["linkedin"],
                    "evidence_used": payload["evidence_used"],
                    "fallback": False,
                    "provider": "openai",
                    "errors": errors,
                    "product_id": product_data.get("id") if product_data else None,
                }
            errors.append({
                "provider": "openai",
                "code": "INVALID_PITCH",
                "message": "OpenAI returned a draft missing a required section or channel.",
            })
        except LLMError as exc:
            errors.append({
                "provider": "openai",
                "code": exc.code,
                "message": normalization.strip_text(str(exc), 300),
            })
    else:
        errors.append({
            "provider": "openai",
            "code": "LLM_NOT_CONFIGURED",
            "message": "Add an OpenAI key to generate pitches with AI; the PLAYBOOK fallback was used.",
        })

    draft = fallback_pitch(
        style=style,
        account=account_data,
        product=product_data,
        signals=signal_data,
        sender=sender,
    )
    draft.update({
        "provider": "fallback",
        "errors": errors,
        "product_id": product_data.get("id") if product_data else None,
    })
    return draft


def persist_pitch(
    conn,
    workspace_id: str,
    account_id: str,
    draft: dict,
    *,
    campaign_id: str | None = None,
) -> dict:
    import database

    metadata = {
        "style": draft.get("style", "product_offer"),
        "subject": draft.get("subject", ""),
        "email_body": draft.get("email_body", ""),
        "sms": draft.get("sms", ""),
        "whatsapp": draft.get("whatsapp", ""),
        "linkedin": draft.get("linkedin", ""),
        "evidence_used": draft.get("evidence_used", []),
        "fallback": bool(draft.get("fallback")),
        "provider": draft.get("provider", ""),
        "product_id": draft.get("product_id"),
        "errors": draft.get("errors", []),
    }
    subject = normalization.strip_text(draft.get("subject"), 300)
    body = normalization.strip_text(draft.get("email_body"), 20000)
    existing = conn.execute(
        "SELECT id FROM activities WHERE workspace_id = ? AND account_id = ? "
        "AND type = 'pitch_draft' ORDER BY created_at DESC, id DESC",
        (workspace_id, account_id),
    ).fetchall()
    if existing:
        # Regenerating replaces the active draft instead of appending another
        # pitch card on every click.  Older duplicates from earlier versions
        # are removed so the account keeps a single current draft.
        activity_id = existing[0]["id"]
        conn.execute(
            "UPDATE activities SET campaign_id = ?, subject = ?, body = ?, "
            "metadata = ?, created_at = ? WHERE id = ?",
            (
                campaign_id, subject, body, normalization.json_dumps(metadata),
                normalization.utc_now_iso(), activity_id,
            ),
        )
        stale_ids = [row["id"] for row in existing[1:]]
        if stale_ids:
            placeholders = ",".join("?" for _ in stale_ids)
            conn.execute(
                f"DELETE FROM activities WHERE id IN ({placeholders})",
                tuple(stale_ids),
            )
    else:
        activity_id = database.record_activity(
            conn,
            workspace_id,
            "pitch_draft",
            account_id=account_id,
            campaign_id=campaign_id,
            subject=subject,
            body=body,
            metadata=metadata,
        )
    row = conn.execute(
        "SELECT * FROM activities WHERE id = ?", (activity_id,)
    ).fetchone()
    return pitch_activity(row)


def pitch_activity(row) -> dict:
    if not row:
        return {}
    data = dict(row)
    metadata = normalization.json_loads(data.get("metadata"), {})
    data["metadata"] = metadata if isinstance(metadata, dict) else {}
    data.update({
        "style": data["metadata"].get("style", "product_offer"),
        "subject": data["metadata"].get("subject", data.get("subject", "")),
        "email_body": data["metadata"].get("email_body", data.get("body", "")),
        "sms": data["metadata"].get("sms", ""),
        "whatsapp": data["metadata"].get("whatsapp", ""),
        "linkedin": data["metadata"].get("linkedin", ""),
        "evidence_used": data["metadata"].get("evidence_used", []),
        "fallback": data["metadata"].get("fallback", False),
        "provider": data["metadata"].get("provider", ""),
        "product_id": data["metadata"].get("product_id"),
        "errors": data["metadata"].get("errors", []),
    })
    return data


def latest_pitches(conn, workspace_id: str, account_id: str, limit: int = 10) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM activities WHERE workspace_id = ? AND account_id = ? "
        "AND type = 'pitch_draft' ORDER BY created_at DESC, id DESC LIMIT ?",
        (workspace_id, account_id, max(1, min(int(limit), 50))),
    ).fetchall()
    return [pitch_activity(row) for row in rows]


def dedupe_pitch_drafts(conn) -> int:
    """Keep only the newest pitch draft per account.

    Earlier versions appended a new activity on every generate, which left
    multiple cards for the same account.  Regeneration now updates in place;
    this cleanup removes the historical extras once at startup.
    """
    rows = conn.execute(
        "SELECT workspace_id, account_id FROM activities "
        "WHERE type = 'pitch_draft' AND account_id IS NOT NULL "
        "GROUP BY workspace_id, account_id HAVING COUNT(*) > 1"
    ).fetchall()
    deleted = 0
    for row in rows:
        ids = conn.execute(
            "SELECT id FROM activities WHERE workspace_id = ? AND account_id = ? "
            "AND type = 'pitch_draft' ORDER BY created_at DESC, id DESC",
            (row["workspace_id"], row["account_id"]),
        ).fetchall()
        stale_ids = [item["id"] for item in ids[1:]]
        if not stale_ids:
            continue
        placeholders = ",".join("?" for _ in stale_ids)
        conn.execute(
            f"DELETE FROM activities WHERE id IN ({placeholders})",
            tuple(stale_ids),
        )
        deleted += len(stale_ids)
    if deleted:
        conn.commit()
    return deleted
