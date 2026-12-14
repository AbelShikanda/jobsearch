"""Research jobs, extraction, review queue, and validated promotion.

AI Configuration supplies provider settings; this module uses those providers
to conduct research.  Provider output is never written directly into
``accounts``.  It is extracted, deduplicated, scored, matched against workspace
skills/products/knowledge, and placed in ``review_queue``.  Only an explicit
accept/promote action creates or enriches an account.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time

import database
import discovery
import knowledge
import normalization
import scoring
import settings_store
from api.common import (
    ApiError,
    RequestContext,
    optional_bool,
    optional_int,
    optional_str,
    require_object,
    require_str,
    require_workspace_entity,
    resolve_workspace,
)

log = logging.getLogger("leadforge.intelligence")

PROVIDERS = (
    "openai", "opencode", "opencode_go", "serper", "brightdata",
    "google_places", "csv",
)
SIGNAL_KEYWORDS = {
    "hiring": ("hiring", "vacancy", "careers", "job opening", "recruit"),
    "expansion": ("expansion", "new branch", "opening", "expanding", "growth"),
    "technology": ("digital", "automation", "software", "system", "platform",
                   "cloud", "integration", "technology"),
    "news": ("announced", "launch", "award", "partnership", "news"),
    "procurement": ("procurement", "tender", "rfp", "supplier", "purchase"),
    "operational": ("operations", "efficiency", "workflow", "process"),
}
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")


def _now() -> str:
    return normalization.utc_now_iso()


def _json(value, fallback):
    parsed = normalization.json_loads(value, fallback)
    return parsed if isinstance(parsed, type(fallback)) else fallback


def _job_payload(row) -> dict:
    data = dict(row)
    data["config"] = _json(data.get("config"), {})
    return data


def _merge_reasons(*groups) -> list[str]:
    output: list[str] = []
    seen: set[str] = set()
    for group in groups:
        if isinstance(group, str):
            group = normalization.json_loads(group, [])
        if not isinstance(group, (list, tuple)):
            continue
        for value in group:
            text = str(value or "").strip()
            if text and text not in seen:
                seen.add(text)
                output.append(text)
    return output


def _review_payload(row) -> dict:
    data = dict(row)
    for field, fallback in (
        ("candidate_data", {}), ("extracted_data", {}), ("matched_skills", []),
        ("matched_products", []), ("matched_documents", []), ("reasons", []),
        ("evidence", []),
    ):
        data[field] = _json(data.get(field), fallback)

    candidate = data.get("candidate_data") or {}
    match_text = " ".join([
        str(candidate.get("name") or ""),
        str(candidate.get("category") or ""),
        str(candidate.get("location") or ""),
        str(candidate.get("description") or ""),
    ]).strip()
    # Legacy review rows stored one row per matching chunk.  Group them here so
    # old and new review payloads both show one document with every excerpt.
    data["matched_documents"] = knowledge.group_document_matches(
        data.get("matched_documents") or [], match_text
    )
    for field in ("matched_skills", "matched_products"):
        for item in data.get(field) or []:
            if not isinstance(item, dict):
                continue
            if "match_percent" not in item:
                score = item.get("score")
                if isinstance(score, (int, float)) and 0 < score <= 1:
                    item["match_percent"] = max(1, min(100, round(score * 100)))
    reasons = [
        reason for reason in (data.get("reasons") or [])
        if not str(reason).startswith((
            "Skill match:", "Product/service match:", "Knowledge evidence:",
        ))
    ]
    for item in data.get("matched_skills") or []:
        reasons.append(
            f"Skill match: {item.get('name')} "
            f"({item.get('match_percent', 0)}% — "
            f"{', '.join((item.get('matched_terms') or [])[:4])})"
        )
    for item in data.get("matched_products") or []:
        reasons.append(
            f"Product/service match: {item.get('name')} "
            f"({item.get('match_percent', 0)}% — "
            f"{', '.join((item.get('matched_terms') or [])[:4])})"
        )
    for item in data["matched_documents"]:
        excerpt_count = item.get("match_count") or 1
        reasons.append(
            f"Knowledge evidence: {item['filename']} "
            f"({item.get('match_percent', 0)}% — "
            f"{', '.join((item.get('matched_terms') or [])[:4])}; "
            f"{excerpt_count} matching excerpt"
            f"{'s' if excerpt_count != 1 else ''})"
        )
    data["reasons"] = reasons
    return data


def _provider_list(value) -> list[str]:
    if value in (None, ""):
        return []
    if isinstance(value, str):
        items = re.split(r"[\n,]+", value)
    elif isinstance(value, (list, tuple)):
        items = list(value)
    else:
        raise ApiError(400, "INVALID_FIELD", "providers must be a list")
    providers = [str(item).strip().lower() for item in items if str(item).strip()]
    bad = [item for item in providers if item not in PROVIDERS]
    if bad:
        raise ApiError(400, "INVALID_FIELD",
                       "Unsupported provider(s): " + ", ".join(bad),
                       {"field": "providers", "allowed": list(PROVIDERS)})
    return list(dict.fromkeys(providers))


def _string_list(value, max_items: int = 30) -> list[str]:
    if value in (None, ""):
        return []
    if isinstance(value, str):
        items = re.split(r"[\n,]+", value)
    elif isinstance(value, (list, tuple)):
        items = list(value)
    else:
        raise ApiError(400, "INVALID_FIELD", "Expected a list of text values")
    output = []
    for item in items:
        text = normalization.strip_text(item, 200)
        if text and text not in output:
            output.append(text)
    return output[:max_items]


def _extract_signals(text: str) -> list[dict]:
    lowered = (text or "").casefold()
    output: list[dict] = []
    for signal_type, words in SIGNAL_KEYWORDS.items():
        matched = next((word for word in words if word in lowered), "")
        if matched:
            output.append({
                "signal_type": signal_type,
                "description": f"Public text mentions '{matched}'",
                "evidence": normalization.strip_text(text, 500),
                "confidence": 0.55,
            })
    return output[:6]


def _contacts_from_text(text: str) -> list[dict]:
    output = []
    for email in EMAIL_RE.findall(text or "")[:8]:
        normalized = normalization.normalize_email(email)
        if normalized and not any(item["email"] == normalized for item in output):
            output.append({"email": normalized, "name": "", "role": "",
                           "source": "research_extraction"})
    return output


def _settle(conn, job_id: str) -> str:
    """Return the current control status, waiting while a job is paused."""
    while True:
        row = conn.execute(
            "SELECT status FROM research_jobs WHERE id = ?", (job_id,)
        ).fetchone()
        status = row["status"] if row else "cancelled"
        if status == "paused":
            time.sleep(0.6)
            continue
        return status


def _update_job(conn, job_id: str, **fields) -> None:
    if not fields:
        return
    fields["updated_at"] = _now()
    assignments = ", ".join(f"{key} = ?" for key in fields)
    conn.execute(
        f"UPDATE research_jobs SET {assignments} WHERE id = ?",
        (*fields.values(), job_id),
    )


def _notify(conn, workspace_id: str, *, type: str, title: str,
            body: str = "", link: str = "") -> None:
    settings = settings_store.load_settings()
    flag = {
        "campaign_complete": "notify_campaign_complete",
        "research_failure": "notify_research_failure",
        "new_qualified": "notify_new_qualified",
        "follow_up": "notify_follow_up",
    }.get(type)
    if flag and not settings.get(flag, True):
        return
    conn.execute(
        "INSERT INTO notifications (id, workspace_id, type, title, body, link, "
        "read_at, created_at) VALUES (?,?,?,?,?,?,?,?)",
        (normalization.new_id(), workspace_id, type, title[:200], body[:2000],
         link[:500], None, _now()),
    )


def _existing_account(conn, workspace_id: str, candidate: discovery.Candidate):
    domain = normalization.normalize_domain(candidate.website or candidate.source_url)
    name_norm = normalization.normalize_name(candidate.name)
    location_norm = normalization.normalize_location(candidate.location)
    if domain:
        return conn.execute(
            "SELECT id, name FROM accounts WHERE workspace_id = ? "
            "AND domain_norm = ?", (workspace_id, domain),
        ).fetchone()
    return conn.execute(
        "SELECT id, name FROM accounts WHERE workspace_id = ? AND domain_norm = '' "
        "AND name_norm = ? AND location_norm = ?",
        (workspace_id, name_norm, location_norm),
    ).fetchone()


def _unique_campaign_name(conn, workspace_id: str, desired: str) -> tuple[str, str]:
    base = normalization.strip_text(desired, 160) or "Research campaign"
    index = 1
    candidate = base
    while True:
        name_norm = normalization.normalize_name(candidate) or normalization.slugify(
            candidate, "campaign"
        )
        exists = conn.execute(
            "SELECT 1 FROM campaigns WHERE workspace_id = ? AND name_norm = ?",
            (workspace_id, name_norm),
        ).fetchone()
        if not exists:
            return candidate, name_norm
        index += 1
        candidate = f"{base} ({index})"


def _create_job(conn, workspace_id: str, payload: dict) -> dict:
    campaign_id = optional_str(payload, "campaign_id", "", 100) or None
    icp_id = optional_str(payload, "icp_id", "", 100) or None
    if campaign_id:
        campaign = conn.execute(
            "SELECT * FROM campaigns WHERE id = ? AND workspace_id = ?",
            (campaign_id, workspace_id),
        ).fetchone()
        if not campaign:
            raise ApiError(404, "NOT_FOUND", "Campaign not found")
        if not icp_id and campaign["icp_id"]:
            icp_id = campaign["icp_id"]
    if icp_id:
        icp = conn.execute(
            "SELECT * FROM icps WHERE id = ? AND workspace_id = ?",
            (icp_id, workspace_id),
        ).fetchone()
        if not icp:
            raise ApiError(404, "NOT_FOUND", "Ideal customer profile not found")
    category = optional_str(payload, "category", "", 160)
    location = optional_str(payload, "location", "", 180)
    keywords = optional_str(payload, "keywords", "", 500)
    providers = _provider_list(payload.get("providers"))
    signals = _string_list(payload.get("signals"))
    exclusions = _string_list(payload.get("exclusions"))
    limit = optional_int(payload, "limit", 10, 1, 50)
    name = optional_str(payload, "name", "", 160)
    if not name:
        label = category or location or "Business"
        name = f"{label} discovery"

    if not campaign_id:
        campaign_id = normalization.new_id()
        settings = settings_store.load_settings()
        campaign_providers = providers or list(settings.get("fallback_chain") or [])
        now = _now()
        name, name_norm = _unique_campaign_name(conn, workspace_id, name)
        conn.execute(
            "INSERT INTO campaigns (id, workspace_id, icp_id, name, name_norm, "
            "status, target_count, providers, config, summary, started_at, "
            "finished_at, error, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                campaign_id, workspace_id, icp_id, name, name_norm, "running",
                limit, normalization.json_dumps(campaign_providers),
                normalization.json_dumps({
                    "category": category, "location": location,
                    "keywords": keywords, "signals": signals,
                    "exclusions": exclusions,
                }),
                "{}", now, None, "", now, now,
            ),
        )
    else:
        conn.execute(
            "UPDATE campaigns SET status = 'running', started_at = COALESCE("
            "started_at, ?), finished_at = NULL, updated_at = ? "
            "WHERE id = ? AND workspace_id = ?",
            (_now(), _now(), campaign_id, workspace_id),
        )

    job_id = normalization.new_id()
    now = _now()
    config = {
        "category": category,
        "location": location,
        "keywords": keywords,
        "providers": providers,
        "signals": signals,
        "exclusions": exclusions,
        "limit": limit,
    }
    conn.execute(
        "INSERT INTO research_jobs (id, workspace_id, campaign_id, icp_id, name, "
        "status, provider, query, config, progress, stage, stage_label, "
        "total_found, created_count, duplicate_count, error, started_at, "
        "completed_at, created_at, updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (job_id, workspace_id, campaign_id, icp_id, name, "queued", "", "",
         normalization.json_dumps(config), 0, "queued", "Queued",
         0, 0, 0, "", None, None, now, now),
    )
    row = conn.execute(
        "SELECT * FROM research_jobs WHERE id = ?", (job_id,)
    ).fetchone()
    return _job_payload(row)


def start_research(ctx: RequestContext) -> tuple[int, dict]:
    payload = require_object(ctx.body)
    workspace_id = resolve_workspace(ctx)
    job = _create_job(ctx.conn, workspace_id, payload)
    _notify(ctx.conn, workspace_id, type="info",
            title=f"Research started: {job['name']}",
            body="The intelligence engine is searching configured providers.",
            link=f"/intelligence?job={job['id']}")
    thread = threading.Thread(
        target=run_research_job, args=(job["id"],), daemon=True,
        name=f"leadforge-research-{job['id'][:8]}",
    )
    thread.start()
    return 201, {"ok": True, "job": job}


def run_research_job(job_id: str) -> None:
    """Background worker.  Every stage updates persisted progress."""
    conn = database.connect()
    try:
        job = conn.execute(
            "SELECT * FROM research_jobs WHERE id = ?", (job_id,)
        ).fetchone()
        if not job:
            return
        if job["status"] == "cancelled":
            return
        workspace_id = job["workspace_id"]
        config = _json(job["config"], {})
        campaign = conn.execute(
            "SELECT * FROM campaigns WHERE id = ? AND workspace_id = ?",
            (job["campaign_id"], workspace_id),
        ).fetchone() if job["campaign_id"] else None
        icp = conn.execute(
            "SELECT * FROM icps WHERE id = ? AND workspace_id = ?",
            (job["icp_id"], workspace_id),
        ).fetchone() if job["icp_id"] else None

        _update_job(conn, job_id, status="running", started_at=_now(),
                    progress=5, stage="research_initiated",
                    stage_label="Research initiated")
        if _settle(conn, job_id) == "cancelled":
            _update_job(conn, job_id, status="cancelled", completed_at=_now())
            return

        category = normalization.strip_text(config.get("category")) or (
            (_json(icp["categories"], []) if icp else []) or [""]
        )[0]
        location = normalization.strip_text(config.get("location")) or (
            (_json(icp["locations"], []) if icp else []) or [""]
        )[0]
        keywords = normalization.strip_text(config.get("keywords"))
        providers = config.get("providers") or []
        if not providers and campaign:
            providers = normalization.json_loads(campaign["providers"], [])
            if not isinstance(providers, list):
                providers = []
        query = f"{category or 'businesses'} in {location or 'Kenya'}".strip()
        if keywords:
            query += f" {keywords}"
        _update_job(conn, job_id, query=query, progress=10,
                    stage="searching_sources",
                    stage_label="Searching configured sources")
        if _settle(conn, job_id) == "cancelled":
            _update_job(conn, job_id, status="cancelled",
                        completed_at=_now())
            return

        pseudo_campaign = {
            "id": job["campaign_id"],
            "name": job["name"],
            "providers": providers,
            "config": {"category": category, "location": location,
                       "keywords": keywords},
        }
        pseudo_icp = dict(icp) if icp else {}
        pseudo_icp["categories"] = [category] if category else []
        pseudo_icp["locations"] = [location] if location else []
        pseudo_icp["disqualifiers"] = list(config.get("exclusions") or [])
        pseudo_icp["signals"] = list(config.get("signals") or [])
        settings = settings_store.load_settings()
        settings, use_llm = discovery.resolve_llm_selection(settings, providers)
        if use_llm:
            _update_job(
                conn, job_id, progress=15, stage="ai_research",
                stage_label="AI provider is researching (can take up to 2 minutes)",
            )
        outcome = discovery.discover_candidates(
            campaign=pseudo_campaign,
            icp=pseudo_icp,
            settings=settings,
            limit=int(config.get("limit") or 10),
            use_llm=use_llm,
        )
        if _settle(conn, job_id) == "cancelled":
            _update_job(conn, job_id, status="cancelled", completed_at=_now())
            return

        candidates = outcome.candidates
        error_details = "; ".join(
            f"{item.get('provider') or 'provider'}: {item.get('message') or item.get('code')}"
            for item in outcome.errors[:6]
        )[:1800]
        _update_job(conn, job_id, provider=outcome.provider,
                    progress=38, stage="businesses_identified",
                    stage_label=f"{len(candidates)} businesses identified",
                    total_found=len(candidates),
                    error=error_details)
        if not candidates:
            message = "No usable businesses were returned by the configured providers."
            if error_details:
                message += f" Details: {error_details}"
            message = message[:2000]
            _update_job(conn, job_id, status="failed", progress=100,
                        stage="failed", stage_label="No results",
                        error=message, completed_at=_now())
            if campaign:
                conn.execute(
                    "UPDATE campaigns SET status = 'failed', error = ?, "
                    "finished_at = ?, updated_at = ? WHERE id = ?",
                    (message, _now(), _now(), campaign["id"]),
                )
            _notify(conn, workspace_id, type="research_failure",
                    title=f"Research failed: {job['name']}", body=message,
                    link=f"/intelligence?job={job_id}")
            return

        # Stage 3/4: dedupe and knowledge matching.
        _update_job(conn, job_id, progress=52, stage="duplicates_removed",
                    stage_label="Checking for duplicate records")
        prepared: list[dict] = []
        duplicates = 0
        for candidate in candidates:
            existing = _existing_account(conn, workspace_id, candidate)
            if existing:
                duplicates += 1
            prepared.append({"candidate": candidate, "existing": existing})
        _update_job(conn, job_id, duplicate_count=duplicates, progress=58,
                    stage_label=f"{duplicates} duplicate records identified")

        _update_job(conn, job_id, progress=66, stage="websites_investigated",
                    stage_label="Investigating evidence and websites")
        review_ids: list[str] = []
        created_pending = 0
        for item in prepared:
            if _settle(conn, job_id) == "cancelled":
                _update_job(conn, job_id, status="cancelled",
                            completed_at=_now())
                return
            candidate: discovery.Candidate = item["candidate"]
            existing = item["existing"]
            text = " ".join([
                candidate.name, candidate.category, candidate.location,
                candidate.description,
            ]).strip()
            matches = knowledge.match_capabilities(conn, workspace_id, text)
            signals = _extract_signals(candidate.description)
            contacts = _contacts_from_text(candidate.description)
            pseudo_account = {
                "name": candidate.name,
                "category": candidate.category,
                "location": candidate.location,
                "description": candidate.description,
                "domain": normalization.normalize_domain(
                    candidate.website or candidate.source_url
                ),
                "confidence": candidate.confidence,
            }
            score_result = scoring.score_account(
                pseudo_account,
                icp=pseudo_icp or None,
                signals=signals,
                job_count=0,
                settings=settings,
                capability_matches=matches,
            )
            reasons = list(score_result["reasons"]) + list(matches["reasons"])
            if existing:
                reasons.insert(0, f"Existing account: {existing['name']}")
            evidence = []
            for url in [*candidate.evidence_urls, candidate.source_url]:
                url = normalization.strip_text(url, 1200)
                if url and url not in evidence:
                    evidence.append(url)
            candidate_data = {
                **candidate.to_dict(),
                "duplicate": bool(existing),
                "existing_account_id": existing["id"] if existing else None,
                "signals": signals,
                "contacts": contacts,
                "query": query,
            }
            extracted_data = {
                "name": candidate.name,
                "website": candidate.website,
                "domain": pseudo_account["domain"],
                "industry": candidate.category,
                "location": candidate.location,
                "description": candidate.description,
                "source": outcome.provider,
                "source_url": candidate.source_url,
                "potential_needs": [item["description"] for item in signals],
                "hiring_information": [
                    item["description"] for item in signals
                    if item["signal_type"] == "hiring"
                ],
                "expansion_information": [
                    item["description"] for item in signals
                    if item["signal_type"] == "expansion"
                ],
                "contacts": contacts,
                "evidence_urls": evidence,
            }
            review_id = normalization.new_id()
            now = _now()
            conn.execute(
                "INSERT INTO review_queue (id, workspace_id, research_job_id, "
                "campaign_id, candidate_data, extracted_data, confidence, "
                "fit_score, intent_score, lead_score, status, matched_skills, "
                "matched_products, matched_documents, reasons, evidence, "
                "rejection_reason, reviewed_at, promoted_account_id, "
                "created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    review_id, workspace_id, job_id, job["campaign_id"],
                    normalization.json_dumps(candidate_data),
                    normalization.json_dumps(extracted_data),
                    float(candidate.confidence), score_result["fit_score"],
                    score_result["intent_score"], score_result["lead_score"],
                    "duplicate" if existing else "pending",
                    normalization.json_dumps(matches["skills"]),
                    normalization.json_dumps(matches["products"]),
                    normalization.json_dumps(matches["documents"]),
                    normalization.json_dumps(reasons),
                    normalization.json_dumps(evidence),
                    "", None, None, now, now,
                ),
            )
            review_ids.append(review_id)
            created_pending += 0 if existing else 1
            for url in evidence[:12]:
                conn.execute(
                    "INSERT INTO research_sources (id, research_job_id, "
                    "workspace_id, url, title, source_type, extracted_content, "
                    "observed_at) VALUES (?,?,?,?,?,?,?,?)",
                    (normalization.new_id(), job_id, workspace_id, url,
                     candidate.name, candidate.source or outcome.provider,
                     normalization.json_dumps(candidate_data),
                     now),
                )

        _update_job(conn, job_id, progress=78, stage="contacts_discovered",
                    stage_label="Contact and signal evidence extracted")
        _update_job(conn, job_id, progress=90, stage="scoring_completed",
                    stage_label="Qualification and scoring completed",
                    created_count=created_pending)
        _update_job(conn, job_id, status="completed", progress=100,
                    stage="awaiting_review",
                    stage_label="Results awaiting review", completed_at=_now())
        if campaign:
            conn.execute(
                "UPDATE campaigns SET status = 'completed', finished_at = ?, "
                "summary = ?, updated_at = ? WHERE id = ?",
                (_now(), normalization.json_dumps({
                    "found": len(candidates),
                    "duplicates": duplicates,
                    "awaiting_review": created_pending,
                    "provider": outcome.provider,
                }), _now(), campaign["id"]),
            )
        database.record_activity(
            conn, workspace_id, "campaign_completed",
            campaign_id=job["campaign_id"],
            subject=f"Campaign completed: {job['name']}",
            body=(f"{len(candidates)} businesses found; {created_pending} awaiting "
                  f"review; {duplicates} duplicates."),
            metadata={"research_job_id": job_id, "provider": outcome.provider},
        )
        _notify(conn, workspace_id, type="campaign_complete",
                title=f"Research complete: {job['name']}",
                body=(f"{len(candidates)} businesses found; {created_pending} "
                      f"awaiting review, {duplicates} duplicates."),
                link=f"/review?job={job_id}")
    except Exception as exc:  # noqa: BLE001 - worker must always settle state
        log.exception("Research job %s failed", job_id)
        try:
            conn.execute(
                "UPDATE research_jobs SET status = 'failed', progress = 100, "
                "stage = 'failed', stage_label = 'Research failed', error = ?, "
                "completed_at = ?, updated_at = ? WHERE id = ?",
                (normalization.strip_text(str(exc), 2000), _now(), _now(), job_id),
            )
            row = conn.execute(
                "SELECT workspace_id, name FROM research_jobs WHERE id = ?",
                (job_id,),
            ).fetchone()
            if row:
                _notify(conn, row["workspace_id"], type="research_failure",
                        title=f"Research failed: {row['name']}",
                        body=str(exc), link=f"/intelligence?job={job_id}")
        except Exception:  # pragma: no cover - best effort
            log.exception("Could not persist research failure")
    finally:
        conn.close()


def list_research_jobs(ctx: RequestContext) -> dict:
    workspace_id = resolve_workspace(ctx)
    status = normalization.strip_text(ctx.query_one("status"), 30)
    clauses = ["r.workspace_id = ?"]
    values: list = [workspace_id]
    if status:
        clauses.append("r.status = ?")
        values.append(status)
    rows = ctx.conn.execute(
        "SELECT r.*, c.name AS campaign_name FROM research_jobs r "
        "LEFT JOIN campaigns c ON c.id = r.campaign_id WHERE " +
        " AND ".join(clauses) + " ORDER BY r.created_at DESC LIMIT 100",
        values,
    ).fetchall()
    return {"ok": True, "jobs": [_job_payload(row) for row in rows]}


def get_research_job(ctx: RequestContext) -> dict:
    resolve_workspace(ctx)
    row = ctx.conn.execute(
        "SELECT r.*, c.name AS campaign_name FROM research_jobs r "
        "LEFT JOIN campaigns c ON c.id = r.campaign_id "
        "WHERE r.id = ? AND r.workspace_id = ?",
        (ctx.path_params["id"], ctx.workspace_id),
    ).fetchone()
    if not row:
        raise ApiError(404, "NOT_FOUND", "Research job not found")
    sources = ctx.conn.execute(
        "SELECT * FROM research_sources WHERE research_job_id = ? "
        "AND workspace_id = ? ORDER BY observed_at DESC LIMIT 200",
        (row["id"], ctx.workspace_id),
    ).fetchall()
    reviews = ctx.conn.execute(
        "SELECT * FROM review_queue WHERE research_job_id = ? AND "
        "workspace_id = ? ORDER BY created_at DESC",
        (row["id"], ctx.workspace_id),
    ).fetchall()
    return {
        "ok": True,
        "job": _job_payload(row),
        "sources": [dict(source) for source in sources],
        "reviews": [_review_payload(review) for review in reviews],
    }


def _control(ctx: RequestContext, status: str) -> dict:
    current = require_workspace_entity(
        ctx, "research_jobs", ctx.path_params["id"]
    )
    allowed = {
        "paused": ("queued", "running"),
        "running": ("paused",),
        "cancelled": ("queued", "running", "paused"),
    }.get(status, ())
    if current["status"] not in allowed:
        raise ApiError(
            409, "INVALID_JOB_STATE",
            f"Cannot change a {current['status']} job to {status}.",
            {"from": current["status"], "to": status},
        )
    ctx.conn.execute(
        "UPDATE research_jobs SET status = ?, updated_at = ? "
        "WHERE id = ? AND workspace_id = ?",
        (status, _now(), current["id"], ctx.workspace_id),
    )
    if current["campaign_id"] and status in ("paused", "running", "cancelled"):
        campaign_status = "cancelled" if status == "cancelled" else status
        ctx.conn.execute(
            "UPDATE campaigns SET status = ?, updated_at = ? "
            "WHERE id = ? AND workspace_id = ?",
            (campaign_status, _now(), current["campaign_id"], ctx.workspace_id),
        )
    row = ctx.conn.execute(
        "SELECT * FROM research_jobs WHERE id = ? AND workspace_id = ?",
        (current["id"], ctx.workspace_id),
    ).fetchone()
    return {"ok": True, "job": _job_payload(row)}


def pause_research(ctx: RequestContext) -> dict:
    return _control(ctx, "paused")


def resume_research(ctx: RequestContext) -> dict:
    return _control(ctx, "running")


def cancel_research(ctx: RequestContext) -> dict:
    return _control(ctx, "cancelled")


def list_reviews(ctx: RequestContext) -> dict:
    workspace_id = resolve_workspace(ctx)
    status = normalization.strip_text(ctx.query_one("status", "pending"), 40)
    job_id = normalization.strip_text(ctx.query_one("job_id"), 100)
    campaign_id = normalization.strip_text(ctx.query_one("campaign_id"), 100)
    query = normalization.strip_text(ctx.query_one("q"), 120)
    clauses = ["workspace_id = ?"]
    values: list = [workspace_id]
    if status and status != "all":
        clauses.append("status = ?")
        values.append(status)
    if job_id:
        clauses.append("research_job_id = ?")
        values.append(job_id)
    if campaign_id:
        clauses.append("campaign_id = ?")
        values.append(campaign_id)
    if query:
        clauses.append("(candidate_data LIKE ? OR reasons LIKE ?)")
        values.extend([f"%{query}%", f"%{query}%"])
    rows = ctx.conn.execute(
        "SELECT * FROM review_queue WHERE " + " AND ".join(clauses) +
        " ORDER BY created_at DESC LIMIT 200",
        values,
    ).fetchall()
    return {"ok": True, "reviews": [_review_payload(row) for row in rows]}


def get_review(ctx: RequestContext) -> dict:
    row = require_workspace_entity(ctx, "review_queue", ctx.path_params["id"])
    return {"ok": True, "review": _review_payload(row)}


def _review_row(ctx: RequestContext) -> dict:
    row = require_workspace_entity(ctx, "review_queue", ctx.path_params["id"])
    return _review_payload(row)


def _promote(ctx: RequestContext, review: dict) -> dict:
    candidate_data = review["candidate_data"]
    if not isinstance(candidate_data, dict):
        raise ApiError(400, "INVALID_REVIEW", "Review data is missing")
    existing_account_id = candidate_data.get("existing_account_id")
    campaign_id = review.get("campaign_id")
    if existing_account_id:
        account = ctx.conn.execute(
            "SELECT * FROM accounts WHERE id = ? AND workspace_id = ?",
            (existing_account_id, ctx.workspace_id),
        ).fetchone()
        if not account:
            existing_account_id = None
    if not existing_account_id:
        candidate = discovery.Candidate(
            name=normalization.strip_text(candidate_data.get("name"), 220),
            website=normalization.strip_text(candidate_data.get("website"), 1200),
            category=normalization.strip_text(candidate_data.get("category"), 120),
            location=normalization.strip_text(candidate_data.get("location"), 180),
            description=normalization.strip_text(candidate_data.get("description"), 1200),
            source=normalization.strip_text(candidate_data.get("source"), 60) or "research",
            source_url=normalization.strip_text(candidate_data.get("source_url"), 1200),
            confidence=float(review.get("confidence") or 0.5),
            evidence_urls=list(candidate_data.get("evidence_urls") or []),
        )
        result = discovery.upsert_candidates(
            ctx.conn, ctx.workspace_id, [candidate], campaign_id=campaign_id,
            activity_subject="Research finding accepted",
        )
        account_id = result["account_ids"][0] if result["account_ids"] else None
    else:
        account_id = existing_account_id
        if campaign_id:
            ctx.conn.execute(
                "INSERT OR IGNORE INTO campaign_accounts "
                "(campaign_id, account_id, added_at) VALUES (?,?,?)",
                (campaign_id, account_id, _now()),
            )
    if not account_id:
        raise ApiError(400, "PROMOTION_FAILED", "Account could not be created")
    # Promotion must carry the reviewed assessment onto the account.  The
    # discovery upsert creates accounts with zero scores; without this handoff
    # the reviewed lead score and its reasons disappear from Accounts & Results.
    account_row = ctx.conn.execute(
        "SELECT * FROM accounts WHERE id = ? AND workspace_id = ?",
        (account_id, ctx.workspace_id),
    ).fetchone()
    if account_row:
        account_reasons = normalization.json_loads(account_row["reasons"], [])
        merged_reasons = _merge_reasons(
            account_reasons, review.get("reasons") or []
        )
        fit_score = max(
            int(account_row["fit_score"] or 0), int(review.get("fit_score") or 0)
        )
        intent_score = max(
            int(account_row["intent_score"] or 0), int(review.get("intent_score") or 0)
        )
        lead_score = max(
            int(account_row["lead_score"] or 0), int(review.get("lead_score") or 0)
        )
        if (
            fit_score != int(account_row["fit_score"] or 0)
            or intent_score != int(account_row["intent_score"] or 0)
            or lead_score != int(account_row["lead_score"] or 0)
            or merged_reasons != account_reasons
        ):
            ctx.conn.execute(
                "UPDATE accounts SET fit_score = ?, intent_score = ?, lead_score = ?, "
                "reasons = ?, updated_at = ? WHERE id = ? AND workspace_id = ?",
                (
                    fit_score, intent_score, lead_score,
                    normalization.json_dumps(merged_reasons), _now(),
                    account_id, ctx.workspace_id,
                ),
            )
    qualification = "accepted"
    ctx.conn.execute(
        "UPDATE accounts SET qualification_status = ?, updated_at = ? "
        "WHERE id = ? AND workspace_id = ?",
        (qualification, _now(), account_id, ctx.workspace_id),
    )
    threshold = settings_store.load_settings().get("qualification_threshold", 45)
    if review.get("campaign_id"):
        campaign = ctx.conn.execute(
            "SELECT icp_id FROM campaigns WHERE id = ? AND workspace_id = ?",
            (review["campaign_id"], ctx.workspace_id),
        ).fetchone()
        if campaign and campaign["icp_id"]:
            icp = ctx.conn.execute(
                "SELECT qualification_threshold FROM icps WHERE id = ? "
                "AND workspace_id = ?",
                (campaign["icp_id"], ctx.workspace_id),
            ).fetchone()
            if icp and icp["qualification_threshold"] is not None:
                threshold = icp["qualification_threshold"]
    current = ctx.conn.execute(
        "SELECT stage FROM accounts WHERE id = ? AND workspace_id = ?",
        (account_id, ctx.workspace_id),
    ).fetchone()
    if (current and current["stage"] == "discovered"
            and int(review.get("lead_score") or 0) >= int(threshold)):
        ctx.conn.execute(
            "UPDATE accounts SET stage = 'qualified', updated_at = ? "
            "WHERE id = ? AND workspace_id = ?",
            (_now(), account_id, ctx.workspace_id),
        )
    # Contacts extracted by the research stage are real evidence, not guesses.
    for contact in candidate_data.get("contacts") or []:
        email = normalization.normalize_email(contact.get("email") or "")
        if not email:
            continue
        if ctx.conn.execute(
            "SELECT 1 FROM contacts WHERE workspace_id = ? AND account_id = ? "
            "AND email_norm = ?",
            (ctx.workspace_id, account_id, email),
        ).fetchone():
            continue
        ctx.conn.execute(
            "INSERT INTO contacts (id, workspace_id, account_id, name, role, "
            "email, email_norm, email_status, phone, whatsapp, linkedin_url, "
            "source, confidence, is_primary, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (normalization.new_id(), ctx.workspace_id, account_id,
             normalization.strip_text(contact.get("name"), 200),
             normalization.strip_text(contact.get("role"), 200), email, email,
             "unverified", "", "", "", "research_extraction", 0.55, 0,
             _now(), _now()),
        )
    # Signals backed by extracted text are stored as evidence.
    for signal in candidate_data.get("signals") or []:
        from enrichment import signal_from_payload
        payload = signal_from_payload({
            "signal_type": signal.get("signal_type"),
            "description": signal.get("description"),
            "evidence": signal.get("evidence"),
            "source_url": candidate_data.get("source_url"),
            "confidence": signal.get("confidence", 0.55),
        })
        if not payload:
            continue
        if ctx.conn.execute(
            "SELECT 1 FROM signals WHERE workspace_id = ? AND account_id = ? "
            "AND fingerprint = ?",
            (ctx.workspace_id, account_id, payload["fingerprint"]),
        ).fetchone():
            continue
        ctx.conn.execute(
            "INSERT INTO signals (id, workspace_id, account_id, signal_type, "
            "description, evidence, source_url, observed_at, confidence, "
            "fingerprint, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (normalization.new_id(), ctx.workspace_id, account_id,
             payload["signal_type"], payload["description"], payload["evidence"],
             payload["source_url"], payload["observed_at"], payload["confidence"],
             payload["fingerprint"], _now()),
        )
    ctx.conn.execute(
        "UPDATE review_queue SET status = 'accepted', promoted_account_id = ?, "
        "reviewed_at = ?, updated_at = ? WHERE id = ? AND workspace_id = ?",
        (account_id, _now(), _now(), review["id"], ctx.workspace_id),
    )
    database.record_activity(
        ctx.conn, ctx.workspace_id, "research_promoted",
        account_id=account_id, campaign_id=campaign_id,
        subject="Research finding accepted and promoted",
        metadata={"review_id": review["id"],
                  "research_job_id": review.get("research_job_id"),
                  "lead_score": review.get("lead_score")},
    )
    if int(review.get("lead_score") or 0) >= int(threshold):
        _notify(ctx.conn, ctx.workspace_id, type="new_qualified",
                title="New qualified opportunity",
                body=f"Lead score {review.get('lead_score')} passed the qualification threshold.",
                link=f"/accounts/{account_id}")
    row = ctx.conn.execute(
        "SELECT * FROM accounts WHERE id = ? AND workspace_id = ?",
        (account_id, ctx.workspace_id),
    ).fetchone()
    return dict(row) if row else {}


def accept_review(ctx: RequestContext) -> dict:
    review = _review_row(ctx)
    account = _promote(ctx, review)
    return {"ok": True, "review_id": review["id"], "account": account}


def repair_promoted_account_scores(conn) -> int:
    """Restore scores/reasons for accounts promoted before the handoff fix.

    Older promotions created a zero-scored account through discovery and never
    copied the review assessment.  Repair only accounts whose lead score is
    still zero and which have an accepted review with a positive score, so
    manually edited or already-correct accounts are left alone.
    """
    rows = conn.execute(
        "SELECT a.id AS account_id, a.fit_score AS account_fit_score, "
        "a.intent_score AS account_intent_score, a.lead_score AS account_lead_score, "
        "a.reasons AS account_reasons, r.* "
        "FROM accounts a JOIN review_queue r "
        "ON r.promoted_account_id = a.id "
        "WHERE r.status = 'accepted' "
        "AND a.workspace_id = r.workspace_id "
        "AND COALESCE(a.lead_score, 0) = 0 "
        "AND COALESCE(r.lead_score, 0) > 0 "
        "ORDER BY r.reviewed_at DESC, r.created_at DESC"
    ).fetchall()
    groups: dict[str, dict] = {}
    for row in rows:
        account_id = row["account_id"]
        group = groups.get(account_id)
        if group is None:
            group = {
                "fit_score": int(row["account_fit_score"] or 0),
                "intent_score": int(row["account_intent_score"] or 0),
                "lead_score": int(row["account_lead_score"] or 0),
                "reasons": normalization.json_loads(row["account_reasons"], []),
            }
            groups[account_id] = group
        review = _review_payload(row)
        group["fit_score"] = max(
            group["fit_score"], int(review.get("fit_score") or 0)
        )
        group["intent_score"] = max(
            group["intent_score"], int(review.get("intent_score") or 0)
        )
        group["lead_score"] = max(
            group["lead_score"], int(review.get("lead_score") or 0)
        )
        group["reasons"] = _merge_reasons(
            group["reasons"], review.get("reasons") or []
        )

    repaired = 0
    for account_id, group in groups.items():
        if group["lead_score"] <= 0:
            continue
        conn.execute(
            "UPDATE accounts SET fit_score = ?, intent_score = ?, lead_score = ?, "
            "reasons = ?, updated_at = ? WHERE id = ?",
            (
                group["fit_score"], group["intent_score"], group["lead_score"],
                normalization.json_dumps(group["reasons"]), _now(), account_id,
            ),
        )
        repaired += 1
    if repaired:
        conn.commit()
    return repaired


def reject_review(ctx: RequestContext) -> dict:
    payload = require_object(ctx.body) if ctx.body else {}
    review = _review_row(ctx)
    reason = optional_str(payload, "reason", "Rejected by reviewer", 1000)
    ctx.conn.execute(
        "UPDATE review_queue SET status = 'rejected', rejection_reason = ?, "
        "reviewed_at = ?, updated_at = ? WHERE id = ? AND workspace_id = ?",
        (reason, _now(), _now(), review["id"], ctx.workspace_id),
    )
    return {"ok": True, "review_id": review["id"], "status": "rejected"}


def mark_duplicate_review(ctx: RequestContext) -> dict:
    payload = require_object(ctx.body) if ctx.body else {}
    review = _review_row(ctx)
    candidate = review["candidate_data"]
    existing_id = optional_str(payload, "account_id", "", 100)
    if existing_id:
        row = require_workspace_entity(ctx, "accounts", existing_id)
        existing_id = row["id"]
    elif isinstance(candidate, dict):
        existing_id = candidate.get("existing_account_id") or ""
    ctx.conn.execute(
        "UPDATE review_queue SET status = 'duplicate', "
        "rejection_reason = ?, reviewed_at = ?, updated_at = ?, "
        "promoted_account_id = COALESCE(?, promoted_account_id) "
        "WHERE id = ? AND workspace_id = ?",
        ("Marked as a duplicate", _now(), _now(), existing_id or None,
         review["id"], ctx.workspace_id),
    )
    return {"ok": True, "review_id": review["id"], "status": "duplicate"}


def edit_review(ctx: RequestContext) -> dict:
    payload = require_object(ctx.body)
    review = _review_row(ctx)
    candidate = dict(review["candidate_data"]) if isinstance(review["candidate_data"], dict) else {}
    for field in ("name", "website", "category", "location", "description",
                  "source", "source_url"):
        if field in payload:
            candidate[field] = optional_str(payload, field, candidate.get(field, ""), 1200)
    if "contacts" in payload:
        contacts = payload.get("contacts")
        if not isinstance(contacts, list):
            raise ApiError(400, "INVALID_FIELD", "contacts must be a list")
        candidate["contacts"] = [
            {
                "name": normalization.strip_text(item.get("name"), 200),
                "role": normalization.strip_text(item.get("role"), 200),
                "email": normalization.normalize_email(item.get("email") or ""),
                "source": "manual_review",
            }
            for item in contacts if isinstance(item, dict)
        ]
    if "signals" in payload:
        signals = payload.get("signals")
        if not isinstance(signals, list):
            raise ApiError(400, "INVALID_FIELD", "signals must be a list")
        candidate["signals"] = signals
    score = scoring.score_account(
        {
            "name": candidate.get("name"), "category": candidate.get("category"),
            "location": candidate.get("location"),
            "description": candidate.get("description"),
            "domain": candidate.get("website"),
            "confidence": review.get("confidence"),
        },
        icp=None,
        signals=candidate.get("signals") or [],
        settings=settings_store.load_settings(),
    )
    ctx.conn.execute(
        "UPDATE review_queue SET candidate_data = ?, confidence = ?, "
        "fit_score = ?, intent_score = ?, lead_score = ?, reasons = ?, "
        "updated_at = ? WHERE id = ? AND workspace_id = ?",
        (normalization.json_dumps(candidate), float(review.get("confidence") or 0.5),
         score["fit_score"], score["intent_score"], score["lead_score"],
         normalization.json_dumps(score["reasons"]), _now(), review["id"],
         ctx.workspace_id),
    )
    row = require_workspace_entity(ctx, "review_queue", review["id"])
    return {"ok": True, "review": _review_payload(row)}


def request_more_research(ctx: RequestContext) -> dict:
    payload = require_object(ctx.body) if ctx.body else {}
    review = _review_row(ctx)
    ctx.conn.execute(
        "UPDATE review_queue SET status = 'more_research', updated_at = ? "
        "WHERE id = ? AND workspace_id = ?",
        (_now(), review["id"], ctx.workspace_id),
    )
    candidate = review["candidate_data"]
    job = ctx.conn.execute(
        "SELECT * FROM research_jobs WHERE id = ? AND workspace_id = ?",
        (review.get("research_job_id"), ctx.workspace_id),
    ).fetchone()
    config = _json(job["config"], {}) if job else {}
    config["keywords"] = " ".join(filter(None, [
        normalization.strip_text(candidate.get("name") if isinstance(candidate, dict) else "", 220),
        normalization.strip_text(payload.get("keywords"), 300),
    ]))
    config["limit"] = max(1, min(int(payload.get("limit", 5) or 5), 25))
    new_job = _create_job(ctx.conn, ctx.workspace_id, {
        "name": f"More research: {(candidate or {}).get('name', 'finding')}",
        "icp_id": (job["icp_id"] if job else "") or "",
        "campaign_id": review.get("campaign_id") or "",
        **config,
    })
    thread = threading.Thread(target=run_research_job, args=(new_job["id"],),
                              daemon=True)
    thread.start()
    return 201, {"ok": True, "job": new_job, "review_id": review["id"]}


def campaign_progress(ctx: RequestContext) -> dict:
    campaign = require_workspace_entity(ctx, "campaigns", ctx.path_params["id"])
    job = ctx.conn.execute(
        "SELECT * FROM research_jobs WHERE campaign_id = ? AND workspace_id = ? "
        "ORDER BY created_at DESC LIMIT 1",
        (campaign["id"], ctx.workspace_id),
    ).fetchone()
    review_count = ctx.conn.execute(
        "SELECT COUNT(*) FROM review_queue WHERE campaign_id = ? "
        "AND workspace_id = ? AND status = 'pending'",
        (campaign["id"], ctx.workspace_id),
    ).fetchone()[0]
    return {
        "ok": True,
        "campaign_id": campaign["id"],
        "campaign_status": campaign["status"],
        "job": _job_payload(job) if job else None,
        "pending_review": int(review_count),
    }


def intelligence_status(ctx: RequestContext) -> dict:
    workspace_id = resolve_workspace(ctx)
    def count(sql: str, *values) -> int:
        return int(ctx.conn.execute(sql, values).fetchone()[0] or 0)
    jobs = ctx.conn.execute(
        "SELECT status, COUNT(*) AS count FROM research_jobs "
        "WHERE workspace_id = ? GROUP BY status", (workspace_id,),
    ).fetchall()
    review = ctx.conn.execute(
        "SELECT status, COUNT(*) AS count FROM review_queue "
        "WHERE workspace_id = ? GROUP BY status", (workspace_id,),
    ).fetchall()
    providers = settings_store.provider_statuses()
    usage = ctx.conn.execute(
        "SELECT COALESCE(NULLIF(provider, ''), 'none') AS provider, "
        "COUNT(*) AS jobs FROM research_jobs WHERE workspace_id = ? "
        "GROUP BY provider ORDER BY jobs DESC", (workspace_id,),
    ).fetchall()
    recent = ctx.conn.execute(
        "SELECT r.*, c.name AS campaign_name FROM research_jobs r "
        "LEFT JOIN campaigns c ON c.id = r.campaign_id "
        "WHERE r.workspace_id = ? ORDER BY r.created_at DESC LIMIT 10",
        (workspace_id,),
    ).fetchall()
    sources = ctx.conn.execute(
        "SELECT s.*, j.name AS job_name FROM research_sources s "
        "JOIN research_jobs j ON j.id = s.research_job_id "
        "WHERE s.workspace_id = ? ORDER BY s.observed_at DESC LIMIT 12",
        (workspace_id,),
    ).fetchall()
    return {
        "ok": True,
        "workspace_id": workspace_id,
        "providers": providers,
        "configured_providers": [key for key, item in providers.items()
                                 if item["configured"]],
        "job_counts": {row["status"]: int(row["count"]) for row in jobs},
        "review_counts": {row["status"]: int(row["count"]) for row in review},
        "provider_usage": [dict(row) for row in usage],
        "active_jobs": count(
            "SELECT COUNT(*) FROM research_jobs WHERE workspace_id = ? "
            "AND status IN ('queued', 'running', 'paused')", workspace_id),
        "pending_review": count(
            "SELECT COUNT(*) FROM review_queue WHERE workspace_id = ? "
            "AND status = 'pending'", workspace_id),
        "failed_jobs": count(
            "SELECT COUNT(*) FROM research_jobs WHERE workspace_id = ? "
            "AND status = 'failed'", workspace_id),
        "recent_jobs": [_job_payload(row) for row in recent],
        "recent_sources": [dict(row) for row in sources],
    }


def recover_stale_jobs() -> int:
    """Mark jobs interrupted by a server restart as failed, honestly."""
    try:
        conn = database.connect()
    except Exception:  # pragma: no cover - server may still be initialising
        return 0
    try:
        rows = conn.execute(
            "SELECT id FROM research_jobs WHERE status IN ('running', 'queued')"
        ).fetchall()
        if not rows:
            return 0
        now = _now()
        for row in rows:
            conn.execute(
                "UPDATE research_jobs SET status = 'failed', progress = 100, "
                "stage = 'failed', stage_label = 'Interrupted by server restart', "
                "error = 'The server stopped before this research job completed.', "
                "completed_at = ?, updated_at = ? WHERE id = ?",
                (now, now, row["id"]),
            )
        return len(rows)
    finally:
        conn.close()
