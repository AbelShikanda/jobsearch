"""Account discovery and manual CSV import.

The engine is deliberately conservative.  The LLM is asked for real businesses
with evidence URLs; web-search fallbacks are treated as lower-confidence
business candidates; CSV rows are treated as user-supplied records.  Nothing is
invented when a provider is unavailable.
"""
from __future__ import annotations

import csv
import io
import logging
import sqlite3
from dataclasses import dataclass, field
from typing import Callable, Iterable

import database
import normalization
import settings_store
from llm.client import LLMClient, LLMError
from llm.prompts import DISCOVERY_SCHEMA, SYSTEM_JSON, discovery_prompt
from llm.web_search import search_web

log = logging.getLogger("leadforge.discovery")

JUNK_HOST_PARTS = (
    "linkedin.", "facebook.", "instagram.", "twitter.", "x.com", "youtube.",
    "wikipedia.", "tripadvisor.", "yellowpages.", "foursquare.", "crunchbase.",
    "glassdoor.", "indeed.", "upwork.", "github.", "medium.", "reddit.",
)
JUNK_TITLE_PARTS = (
    "top ", "best ", "list of", "directory", "companies in", "businesses in",
    "jobs in", "careers at", "wikipedia", "facebook", "linkedin",
)
AI_PROVIDERS = ("openai", "opencode", "opencode_go")


def resolve_llm_selection(
    settings: dict, providers: list[str] | None
) -> tuple[dict, bool]:
    """Resolve campaign provider checkboxes into an AI provider decision.

    Returns ``(settings_for_llm, use_llm)``.  An empty provider list preserves
    the old default (use the provider configured in Settings).  When both AI
    options are selected, the configured provider wins instead of an arbitrary
    checkbox order.  The single ``opencode`` option means "the OpenCode plan
    configured in Settings" (pay-as-you-go or Go).
    """
    selected = [p for p in (providers or []) if p in AI_PROVIDERS]
    if not providers:
        return settings, True
    if not selected:
        return settings, False
    if len(selected) > 1:
        return settings, True
    chosen = selected[0]
    if chosen == "opencode" and settings.get("llm_provider") in (
        "opencode", "opencode_go"
    ):
        chosen = settings["llm_provider"]
    return {**settings, "llm_provider": chosen}, True


@dataclass
class Candidate:
    name: str
    website: str = ""
    category: str = ""
    location: str = ""
    description: str = ""
    source: str = ""
    source_url: str = ""
    confidence: float = 0.0
    evidence_urls: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "website": self.website,
            "category": self.category,
            "location": self.location,
            "description": self.description,
            "source": self.source,
            "source_url": self.source_url,
            "confidence": self.confidence,
            "evidence_urls": list(self.evidence_urls),
        }


@dataclass
class DiscoveryOutcome:
    candidates: list[Candidate]
    errors: list[dict]
    provider: str

    def to_dict(self) -> dict:
        return {
            "candidates": [item.to_dict() for item in self.candidates],
            "errors": self.errors,
            "provider": self.provider,
        }


def _clean_text(value, max_len: int = 1000) -> str:
    return normalization.strip_text(value, max_len)


def _clean_url(value) -> str:
    text = _clean_text(value, 1200)
    if text and not text.lower().startswith(("http://", "https://")):
        text = "https://" + text
    return text


def _is_junk(name: str, url: str) -> bool:
    host = normalization.normalize_domain(url)
    if not host:
        return True
    if any(part in host for part in JUNK_HOST_PARTS):
        return True
    lowered = name.casefold().strip()
    if not lowered:
        return True
    return any(lowered.startswith(part) or part in lowered for part in JUNK_TITLE_PARTS)


def _candidate(values: dict, *, source: str, default_confidence: float = 0.4) -> Candidate | None:
    name = _clean_text(values.get("name"), 220)
    if not name:
        return None
    website = _clean_url(values.get("website") or values.get("url") or "")
    evidence = values.get("evidence_urls") or []
    if not isinstance(evidence, list):
        evidence = []
    evidence_urls = [
        _clean_url(item) for item in evidence if _clean_url(item)
    ]
    source_url = _clean_url(values.get("source_url") or website)
    if not source_url and evidence_urls:
        source_url = evidence_urls[0]
    if website:
        domain = normalization.normalize_domain(website)
        if not domain or _is_junk(name, website):
            website = ""
    if not website:
        check_url = evidence_urls[0] if evidence_urls else source_url
        if check_url and _is_junk(name, check_url):
            return None
    try:
        confidence = float(values.get("confidence", default_confidence))
    except (TypeError, ValueError):
        confidence = default_confidence
    return Candidate(
        name=name,
        website=website,
        category=_clean_text(values.get("category") or values.get("industry"), 120),
        location=_clean_text(values.get("location"), 180),
        description=_clean_text(values.get("description"), 1200),
        source=source,
        source_url=source_url,
        confidence=max(0.0, min(1.0, confidence)),
        evidence_urls=evidence_urls,
    )


def candidates_from_llm(payload: dict, *, source: str = "openai") -> list[Candidate]:
    output: list[Candidate] = []
    for item in (payload or {}).get("businesses", []) or []:
        if not isinstance(item, dict):
            continue
        candidate = _candidate(
            {
                "name": item.get("name"),
                "website": item.get("website"),
                "category": item.get("industry"),
                "location": item.get("location"),
                "description": item.get("description"),
                "confidence": item.get("confidence", 0.75),
                "evidence_urls": item.get("evidence_urls", []),
            },
            source=source,
            default_confidence=0.75,
        )
        if candidate:
            output.append(candidate)
    return output


def candidates_from_search(results: Iterable, *, category: str = "",
                           location: str = "") -> list[Candidate]:
    output: list[Candidate] = []
    for result in results:
        url = getattr(result, "url", "")
        title = getattr(result, "title", "")
        if _is_junk(title, url):
            continue
        candidate = _candidate(
            {
                "name": title,
                "website": url,
                "category": category,
                "location": location,
                "description": getattr(result, "snippet", ""),
                "confidence": 0.42,
                "source_url": url,
            },
            source=getattr(result, "source", "web"),
            default_confidence=0.42,
        )
        if candidate:
            output.append(candidate)
    return output


def build_query(campaign: dict, icp: dict | None) -> tuple[str, str, str]:
    icp = icp or {}
    config = campaign.get("config") or {}
    if not isinstance(config, dict):
        config = {}
    categories = icp.get("categories") or []
    locations = icp.get("locations") or []
    category = (
        normalization.strip_text(config.get("category"))
        or (categories[0] if categories else "")
        or (icp.get("name") or campaign.get("name") or "")
    )
    location = (
        normalization.strip_text(config.get("location"))
        or (locations[0] if locations else "")
        or "Kenya"
    )
    query = f"{category} companies in {location}".strip()
    keywords = normalization.strip_text(config.get("keywords"), 300)
    if keywords:
        query = f"{query} {keywords}".strip()
    return query, category, location


def discover_candidates(
    *,
    campaign: dict,
    icp: dict | None,
    settings: dict,
    limit: int = 10,
    client: LLMClient | None = None,
    search_fn: Callable | None = None,
    use_llm: bool = True,
) -> DiscoveryOutcome:
    """Find candidates using the configured AI provider, then provider search."""
    limit = max(1, min(int(limit), 50))
    errors: list[dict] = []
    query, category, location = build_query(campaign, icp)
    provider_label = str(settings.get("llm_provider") or "openai")

    client = client or LLMClient(settings=settings)
    if use_llm and client.available():
        prompt = discovery_prompt(
            categories=(icp or {}).get("categories") or [category],
            locations=(icp or {}).get("locations") or [location],
            icp=icp,
            exclusions=(icp or {}).get("disqualifiers") or [],
            count=limit,
        )
        try:
            result = client.structured(
                prompt,
                DISCOVERY_SCHEMA,
                system=SYSTEM_JSON,
                model=settings.get("discovery_model"),
                max_tokens=int(settings.get("llm_max_tokens") or 8000),
                temperature=float(settings.get("llm_temperature", 0.2)),
                name="discovery",
            )
            candidates = candidates_from_llm(
                result.data or {}, source=provider_label
            )
            if candidates:
                return DiscoveryOutcome(
                    candidates[:limit], errors, provider_label
                )
            errors.append({
                "provider": provider_label,
                "code": "NO_RESULTS",
                "message": "The AI provider returned no usable businesses.",
            })
        except LLMError as exc:
            errors.append({
                "provider": provider_label,
                "code": exc.code,
                "message": normalization.strip_text(str(exc), 500),
            })
    elif use_llm:
        errors.append({
            "provider": provider_label,
            "code": "LLM_NOT_CONFIGURED",
            "message": (
                "No AI provider key is configured. Add an OpenAI or OpenCode "
                "key in AI Configuration, or disable AI research."
            ),
        })

    providers = campaign.get("providers") or settings.get("fallback_chain") or []
    search_providers = [
        provider for provider in providers
        if provider not in ("openai", "opencode", "opencode_go")
    ]
    search_fn = search_fn or search_web
    if not search_providers:
        # When AI research was explicitly selected, an empty web-search list
        # is a valid configuration, not an extra failure.  Reporting it as an
        # error obscures the real AI provider reason.
        if not use_llm:
            errors.append({
                "provider": "web_search",
                "code": "NO_SEARCH_PROVIDERS",
                "message": (
                    "No research source was selected. Choose an AI provider "
                    "or a web-search provider in Discover Businesses."
                ),
            })
        return DiscoveryOutcome([], errors, "none")
    try:
        response = search_fn(
            query,
            limit=max(8, limit * 2),
            providers=search_providers,
            settings=settings,
        )
        errors.extend(getattr(response, "errors", []) or [])
        candidates = candidates_from_search(
            getattr(response, "results", []) or [],
            category=category,
            location=location,
        )
        if candidates:
            return DiscoveryOutcome(candidates[:limit], errors, "web_search")
        errors.append({
            "provider": "web_search",
            "code": "NO_RESULTS",
            "message": "No usable business results were returned.",
        })
    except Exception as exc:  # noqa: BLE001 - provider adapters are isolated
        log.warning("Discovery search failed: %s", exc)
        errors.append({
            "provider": "web_search",
            "code": "SEARCH_FAILED",
            "message": normalization.strip_text(str(exc), 300),
        })

    return DiscoveryOutcome([], errors, "none")


# ── persistence ─────────────────────────────────────────────────────────────

def _find_account(
    conn: sqlite3.Connection, workspace_id: str, domain: str,
    name_norm: str, location_norm: str,
) -> sqlite3.Row | None:
    if domain:
        return conn.execute(
            "SELECT * FROM accounts WHERE workspace_id = ? AND domain_norm = ?",
            (workspace_id, domain),
        ).fetchone()
    return conn.execute(
        "SELECT * FROM accounts WHERE workspace_id = ? AND domain_norm = '' "
        "AND name_norm = ? AND location_norm = ?",
        (workspace_id, name_norm, location_norm),
    ).fetchone()


def upsert_candidates(
    conn: sqlite3.Connection,
    workspace_id: str,
    candidates: Iterable[Candidate],
    *,
    campaign_id: str | None = None,
    activity_subject: str = "Account discovery",
) -> dict:
    """Insert or enrich accounts and link them to a campaign."""
    now = normalization.utc_now_iso()
    created = 0
    existing = 0
    skipped = 0
    account_ids: list[str] = []

    with database.transaction(conn):
        for candidate in candidates:
            name = normalization.strip_text(candidate.name, 220)
            if not name:
                skipped += 1
                continue
            domain = normalization.normalize_domain(candidate.website or candidate.source_url)
            name_norm = normalization.normalize_name(name)
            location = normalization.strip_text(candidate.location, 180)
            location_norm = normalization.normalize_location(location)
            row = _find_account(conn, workspace_id, domain, name_norm, location_norm)
            if row:
                account_id = row["id"]
                updates: list[str] = []
                values: list = []
                if not row["category"] and candidate.category:
                    updates.append("category = ?")
                    values.append(candidate.category)
                if not row["location"] and location:
                    updates.append("location = ?")
                    updates.append("location_norm = ?")
                    values.extend([location, location_norm])
                if not row["description"] and candidate.description:
                    updates.append("description = ?")
                    values.append(candidate.description[:1200])
                if not row["source_url"] and candidate.source_url:
                    updates.append("source_url = ?")
                    values.append(candidate.source_url[:1200])
                if updates:
                    updates.append("updated_at = ?")
                    values.append(now)
                    values.append(account_id)
                    conn.execute(
                        f"UPDATE accounts SET {', '.join(updates)} WHERE id = ?",
                        values,
                    )
                existing += 1
            else:
                account_id = normalization.new_id()
                reasons = [
                    f"Discovered via {candidate.source or 'manual'}",
                ]
                if candidate.source_url:
                    reasons.append(f"Evidence: {candidate.source_url[:300]}")
                conn.execute(
                    "INSERT INTO accounts (id, workspace_id, name, name_norm, "
                    "domain, domain_norm, category, location, location_norm, "
                    "description, source, source_url, confidence, fit_score, "
                    "intent_score, lead_score, reasons, stage, first_seen, "
                    "created_at, updated_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        account_id,
                        workspace_id,
                        name,
                        name_norm,
                        domain,
                        domain,
                        normalization.strip_text(candidate.category, 120),
                        location,
                        location_norm,
                        normalization.strip_text(candidate.description, 1200),
                        normalization.strip_text(candidate.source, 60) or "manual",
                        normalization.strip_text(candidate.source_url, 1200),
                        max(0.0, min(1.0, float(candidate.confidence))),
                        0,
                        0,
                        0,
                        normalization.json_dumps(reasons),
                        "discovered",
                        now,
                        now,
                        now,
                    ),
                )
                created += 1

            account_ids.append(account_id)
            if campaign_id:
                conn.execute(
                    "INSERT OR IGNORE INTO campaign_accounts "
                    "(campaign_id, account_id, added_at) VALUES (?,?,?)",
                    (campaign_id, account_id, now),
                )

        if created or existing or skipped:
            database.record_activity(
                conn,
                workspace_id,
                "discovery",
                campaign_id=campaign_id,
                subject=activity_subject,
                metadata={
                    "created": created,
                    "existing": existing,
                    "skipped": skipped,
                    "account_ids": account_ids[:100],
                },
            )

    return {
        "created": created,
        "existing": existing,
        "skipped": skipped,
        "account_ids": account_ids,
    }


# ── CSV import ──────────────────────────────────────────────────────────────

CSV_NAME_HEADERS = ("name", "company", "business", "account", "organization")
CSV_WEBSITE_HEADERS = ("website", "url", "domain", "site", "web")
CSV_CATEGORY_HEADERS = ("category", "industry", "sector")
CSV_LOCATION_HEADERS = ("location", "city", "country", "region")
CSV_DESCRIPTION_HEADERS = ("description", "notes", "about", "summary")
CSV_SOURCE_HEADERS = ("source_url", "source", "evidence_url")


def _pick(row: dict, headers: tuple[str, ...]) -> str:
    lowered = {str(key).strip().lower(): value for key, value in row.items() if key}
    for header in headers:
        if header in lowered and lowered[header] is not None:
            return str(lowered[header]).strip()
    return ""


def parse_csv(text: str) -> tuple[list[Candidate], list[dict]]:
    if not isinstance(text, str) or not text.strip():
        return [], [{"row": 0, "message": "CSV content is empty"}]
    stream = io.StringIO(text.lstrip("\ufeff"))
    reader = csv.DictReader(stream)
    if not reader.fieldnames:
        return [], [{"row": 0, "message": "CSV has no header row"}]
    candidates: list[Candidate] = []
    errors: list[dict] = []
    for index, row in enumerate(reader, start=2):
        if index > 2001:
            errors.append({"row": index, "message": "CSV import is limited to 2,000 rows"})
            break
        if not isinstance(row, dict):
            continue
        name = _pick(row, CSV_NAME_HEADERS)
        if not name:
            errors.append({"row": index, "message": "Missing business name"})
            continue
        website = _pick(row, CSV_WEBSITE_HEADERS)
        category = _pick(row, CSV_CATEGORY_HEADERS)
        location = _pick(row, CSV_LOCATION_HEADERS)
        description = _pick(row, CSV_DESCRIPTION_HEADERS)
        source_url = _pick(row, CSV_SOURCE_HEADERS)
        candidate = _candidate(
            {
                "name": name,
                "website": website,
                "category": category,
                "location": location,
                "description": description,
                "source_url": source_url or website,
                "confidence": 0.8,
            },
            source="manual_csv",
            default_confidence=0.8,
        )
        if candidate:
            candidates.append(candidate)
        else:
            errors.append({"row": index, "message": "Invalid business name or website"})
    return candidates, errors


def import_csv(
    conn: sqlite3.Connection,
    workspace_id: str,
    text: str,
    *,
    campaign_id: str | None = None,
) -> dict:
    candidates, errors = parse_csv(text)
    result = upsert_candidates(
        conn,
        workspace_id,
        candidates,
        campaign_id=campaign_id,
        activity_subject="Manual CSV import",
    )
    return {**result, "errors": errors, "candidates": len(candidates)}
