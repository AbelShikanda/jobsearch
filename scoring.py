"""Deterministic fit/intent scoring for LeadForge accounts.

The score is intentionally explainable.  Every number is derived from stored
data: ICP matching, account completeness, documented signals, and linked legacy
jobs.  No LLM is consulted here.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

import normalization
import settings_store

log = logging.getLogger("leadforge.scoring")

DEFAULT_THRESHOLD = 45
DEFAULT_FIT_WEIGHT = 0.6
DEFAULT_INTENT_WEIGHT = 0.4
DEFAULT_FRESHNESS_DAYS = 90
SIGNAL_WEIGHT_DEFAULTS = {
    "hiring": 30,
    "expansion": 20,
    "technology": 25,
    "news": 15,
    "procurement": 20,
    "operational": 18,
    "other": 10,
}


def _as_list(value) -> list[str]:
    if isinstance(value, (list, tuple)):
        return [normalization.strip_text(item, 200) for item in value if item]
    parsed = normalization.json_loads(value, [])
    if isinstance(parsed, list):
        return [normalization.strip_text(item, 200) for item in parsed if item]
    return []


def _row_to_dict(row) -> dict:
    return dict(row) if row is not None else {}


def _parse_time(value) -> datetime | None:
    text = normalization.strip_text(value)
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _freshness(value, days: int, now: datetime) -> float:
    observed = _parse_time(value)
    if not observed:
        return 0.5
    age_days = max(0, (now - observed).total_seconds() / 86400)
    if age_days <= 14:
        return 1.0
    if age_days <= 30:
        return 0.85
    if age_days <= max(days, 1):
        return 0.6
    return 0.25


def _contains_any(text: str, terms: list[str]) -> str | None:
    lowered = text.casefold()
    for term in terms:
        needle = normalization.strip_text(term, 160).casefold()
        if needle and needle in lowered:
            return term
    return None


def _confidence(value) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, min(1.0, number))


def _icp_data(icp) -> dict:
    if not icp:
        return {}
    data = _row_to_dict(icp)
    for key in ("categories", "locations", "signals", "disqualifiers"):
        data[key] = _as_list(data.get(key))
    return data


def score_account(
    account,
    *,
    icp=None,
    signals: list | None = None,
    job_count: int = 0,
    job_scores: list | None = None,
    settings: dict | None = None,
    now: datetime | None = None,
    capability_matches: dict | None = None,
) -> dict:
    """Return fit/intent/lead scores and human-readable reasons."""
    account = _row_to_dict(account)
    icp = _icp_data(icp)
    settings = settings or settings_store.load_settings()
    now = now or datetime.now(timezone.utc)
    signals = signals or []

    name = normalization.strip_text(account.get("name"))
    category = normalization.strip_text(account.get("category"))
    location = normalization.strip_text(account.get("location"))
    description = normalization.strip_text(account.get("description"))
    domain = normalization.strip_text(account.get("domain"))
    confidence = _confidence(account.get("confidence"))
    text = " ".join((name, category, location, description)).strip()

    reasons: list[str] = []
    fit = 0.0
    intent = 0.0
    disqualified = None
    disqualifiers = icp.get("disqualifiers") or []
    matched_disqualifier = _contains_any(text, disqualifiers) if disqualifiers else None

    if matched_disqualifier:
        disqualified = matched_disqualifier
        reasons.append(f"Disqualified by ICP rule: {matched_disqualifier}")
    else:
        categories = icp.get("categories") or []
        if icp:
            if categories:
                match = _contains_any(text, categories)
                if match:
                    fit += 40
                    reasons.append(f"Category matches ICP: {match}")
                else:
                    reasons.append("No category match for the ICP categories")
            else:
                fit += 20
            locations = icp.get("locations") or []
            if locations:
                match = _contains_any(" ".join((location, description)), locations)
                if match:
                    fit += 25
                    reasons.append(f"Location matches ICP: {match}")
                else:
                    reasons.append("No location match for the ICP locations")
            else:
                fit += 10
        else:
            fit += 40
            reasons.append("No ICP assigned; baseline fit used")

        if domain:
            fit += 10
            reasons.append("Business has a website domain")
        if len(description) >= 20:
            fit += 10
            reasons.append("Business description is present")
        if confidence > 0:
            fit += round(confidence * 10)
            reasons.append(f"Discovery confidence: {confidence:.2f}")

        if capability_matches:
            matched_skills = capability_matches.get("skills") or []
            matched_products = capability_matches.get("products") or []
            if matched_skills or matched_products:
                fit += min(10, (len(matched_skills) + len(matched_products)) * 2)
                names = [item.get("name", "") for item in
                         (matched_skills + matched_products)[:3] if item.get("name")]
                if names:
                    reasons.append(
                        "Capability match: " + ", ".join(names)
                    )

        # Intent: documented signals first, then linked legacy job evidence.
        signal_cap = 70
        freshness_days = int(settings.get("signal_freshness_days", DEFAULT_FRESHNESS_DAYS))
        signal_reasons = 0
        for signal in signals:
            item = _row_to_dict(signal)
            signal_type = normalization.strip_text(item.get("signal_type"), 40).lower() or "other"
            weight_key = f"signal_weight_{signal_type}"
            weight = float(
                settings.get(weight_key, SIGNAL_WEIGHT_DEFAULTS.get(
                    signal_type, SIGNAL_WEIGHT_DEFAULTS["other"]
                ))
            )
            conf = _confidence(item.get("confidence")) or 0.5
            fresh = _freshness(item.get("observed_at"), freshness_days, now)
            contribution = weight * conf * fresh
            if contribution > 0:
                intent += contribution
                if signal_reasons < 8:
                    reason_text = normalization.strip_text(item.get("description"), 160)
                    detail = f"{signal_type} signal"
                    if reason_text:
                        detail += f": {reason_text}"
                    reasons.append(
                        f"{detail} (confidence {conf:.2f}, freshness {fresh:.2f})"
                    )
                    signal_reasons += 1

        jobs = max(0, int(job_count or 0))
        if jobs:
            intent += min(45.0, jobs * 15.0)
            reasons.append(
                f"{jobs} linked job record{'s' if jobs != 1 else ''} provide buying-intent evidence"
            )
        scores = [int(value or 0) for value in (job_scores or [])]
        if scores:
            best = max(scores)
            if best > 0:
                intent += min(15.0, best * 0.2)
                reasons.append(f"Best legacy job score: {best}")

        if not signals and not jobs:
            reasons.append("No buying signals or linked jobs yet")

        if intent > signal_cap:
            intent = signal_cap

    fit_score = normalization.clamp(fit)
    intent_score = normalization.clamp(intent)
    fit_weight = float(settings.get("fit_weight", DEFAULT_FIT_WEIGHT))
    intent_weight = float(settings.get("intent_weight", DEFAULT_INTENT_WEIGHT))
    lead_score = normalization.clamp(
        round(fit_score * fit_weight + intent_score * intent_weight)
    )
    if disqualified:
        lead_score = 0
        intent_score = 0

    raw_threshold = icp.get("qualification_threshold")
    if raw_threshold is None:
        raw_threshold = settings.get("qualification_threshold")
    if raw_threshold is None:
        raw_threshold = DEFAULT_THRESHOLD
    threshold = max(0, min(100, int(raw_threshold)))
    qualified = lead_score >= threshold and not disqualified
    reasons.append(
        f"Lead score {lead_score} {'meets' if qualified else 'is below'} "
        f"threshold {threshold}"
    )
    return {
        "fit_score": fit_score,
        "intent_score": intent_score,
        "lead_score": lead_score,
        "threshold": threshold,
        "qualified": qualified,
        "disqualified": bool(disqualified),
        "disqualifier": disqualified,
        "reasons": reasons,
        "fit_weight": fit_weight,
        "intent_weight": intent_weight,
        "job_count": max(0, int(job_count or 0)),
        "signal_count": len(signals),
    }


def load_account_context(
    conn, workspace_id: str, account_id: str
) -> dict | None:
    account = conn.execute(
        "SELECT * FROM accounts WHERE id = ? AND workspace_id = ?",
        (account_id, workspace_id),
    ).fetchone()
    if not account:
        return None
    signals = conn.execute(
        "SELECT * FROM signals WHERE account_id = ? AND workspace_id = ? "
        "ORDER BY observed_at DESC",
        (account_id, workspace_id),
    ).fetchall()
    jobs = conn.execute(
        "SELECT score FROM jobs WHERE account_id = ? AND workspace_id = ?",
        (account_id, workspace_id),
    ).fetchall()
    icp = conn.execute(
        "SELECT * FROM icps WHERE workspace_id = ? AND is_default = 1 "
        "ORDER BY updated_at DESC LIMIT 1",
        (workspace_id,),
    ).fetchone()
    return {
        "account": account,
        "signals": signals,
        "job_count": len(jobs),
        "job_scores": [row["score"] for row in jobs],
        "icp": icp,
    }


def apply_score(conn, account_row, result: dict) -> dict:
    """Persist a score result and return the updated account payload."""
    data = dict(account_row)
    current_stage = data.get("stage") or "discovered"
    stage = current_stage
    if current_stage in ("discovered", "qualified"):
        stage = "qualified" if result["qualified"] else "discovered"
    reasons = result["reasons"]
    conn.execute(
        "UPDATE accounts SET fit_score = ?, intent_score = ?, lead_score = ?, "
        "reasons = ?, stage = ?, updated_at = ? "
        "WHERE id = ? AND workspace_id = ?",
        (
            result["fit_score"],
            result["intent_score"],
            result["lead_score"],
            normalization.json_dumps(reasons),
            stage,
            normalization.utc_now_iso(),
            data["id"],
            data["workspace_id"],
        ),
    )
    updated = conn.execute(
        "SELECT * FROM accounts WHERE id = ? AND workspace_id = ?",
        (data["id"], data["workspace_id"]),
    ).fetchone()
    return dict(updated) if updated else data


def score_account_by_id(
    conn,
    workspace_id: str,
    account_id: str,
    *,
    icp=None,
    settings: dict | None = None,
) -> dict | None:
    context = load_account_context(conn, workspace_id, account_id)
    if not context:
        return None
    result = score_account(
        context["account"],
        icp=icp if icp is not None else context["icp"],
        signals=context["signals"],
        job_count=context["job_count"],
        job_scores=context["job_scores"],
        settings=settings,
    )
    apply_score(conn, context["account"], result)
    return {**result, "account_id": account_id}
