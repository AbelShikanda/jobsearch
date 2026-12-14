"""Overview analytics computed from persisted workspace data.

Nothing on this page is synthesised: every value comes from accounts,
contacts, activities, review_queue, research_jobs, or workspace configuration.
Empty periods return zero counts so the UI can show an honest empty state.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import normalization
import settings_store
import workspaces
from api.common import ApiError, RequestContext, resolve_workspace

RANGES = {
    "7d": timedelta(days=7),
    "30d": timedelta(days=30),
    "90d": timedelta(days=90),
    "12m": timedelta(days=365),
}


def _parse_date(value: str, *, end_of_day: bool = False) -> datetime | None:
    text = normalization.strip_text(value, 40)
    if not text:
        return None
    try:
        if len(text) == 10:
            parsed = datetime.fromisoformat(text)
            if end_of_day:
                parsed = parsed + timedelta(days=1)
        else:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        raise ApiError(400, "INVALID_DATE", f"Invalid date: {value}",
                       {"value": value}) from None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _iso(value: datetime) -> str:
    return value.isoformat(timespec="seconds").replace("+00:00", "Z")


def _range(ctx: RequestContext) -> dict:
    selected = normalization.strip_text(ctx.query_one("range", "30d"), 20) or "30d"
    now = datetime.now(timezone.utc)
    start_raw = ctx.query_one("start")
    end_raw = ctx.query_one("end")
    if selected == "custom" or start_raw or end_raw:
        start = _parse_date(start_raw) if start_raw else now - timedelta(days=30)
        end = _parse_date(end_raw, end_of_day=True) if end_raw else now
        selected = "custom"
    else:
        if selected not in RANGES:
            raise ApiError(400, "INVALID_FIELD",
                           "range must be 7d, 30d, 90d, 12m, or custom",
                           {"field": "range"})
        end = now
        start = end - RANGES[selected]
    if start >= end:
        raise ApiError(400, "INVALID_RANGE", "start must be before end")
    duration = end - start
    previous_end = start
    previous_start = start - duration
    return {
        "id": selected,
        "start": start,
        "end": end,
        "previous_start": previous_start,
        "previous_end": previous_end,
        "label": {
            "7d": "Last 7 days",
            "30d": "Last 30 days",
            "90d": "Last 90 days",
            "12m": "Last 12 months",
            "custom": "Custom range",
        }.get(selected, "Last 30 days"),
    }


def _bucket_bounds(start: datetime, end: datetime, count: int = 12) -> list[datetime]:
    span = (end - start).total_seconds()
    return [start + timedelta(seconds=span * index / count)
            for index in range(count)]


def _bucket_index(created_at: str, bounds: list[datetime], end: datetime) -> int:
    try:
        parsed = datetime.fromisoformat(str(created_at).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return 0
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    parsed = parsed.astimezone(timezone.utc)
    for index in range(len(bounds) - 1, -1, -1):
        if parsed >= bounds[index]:
            return index
    return 0


def _activity_meta(row) -> dict:
    parsed = normalization.json_loads(row["metadata"] if "metadata" in row.keys() else "{}", {})
    return parsed if isinstance(parsed, dict) else {}


def _counts(conn, workspace_id: str, start: str, end: str) -> dict:
    def scalar(sql: str, *values) -> int:
        row = conn.execute(sql, values).fetchone()
        return int(row[0] or 0) if row else 0

    total_accounts = scalar(
        "SELECT COUNT(*) FROM accounts WHERE workspace_id = ? "
        "AND first_seen >= ? AND first_seen <= ? AND archived_at IS NULL",
        workspace_id, start, end,
    )
    qualified = scalar(
        "SELECT COUNT(*) FROM accounts WHERE workspace_id = ? "
        "AND first_seen >= ? AND first_seen <= ? AND archived_at IS NULL "
        "AND stage IN ('qualified', 'contacted', 'replied', 'meeting', 'won')",
        workspace_id, start, end,
    )
    contacts = scalar(
        "SELECT COUNT(*) FROM contacts WHERE workspace_id = ? "
        "AND created_at >= ? AND created_at <= ?",
        workspace_id, start, end,
    )
    emails = scalar(
        "SELECT COUNT(*) FROM activities WHERE workspace_id = ? "
        "AND created_at >= ? AND created_at <= ? "
        "AND type IN ('email_sent', 'email', 'outreach_sent')",
        workspace_id, start, end,
    )
    meetings = scalar(
        "SELECT COUNT(DISTINCT account_id) FROM activities WHERE workspace_id = ? "
        "AND created_at >= ? AND created_at <= ? AND type = 'stage_change' "
        "AND json_extract(metadata, '$.to') = 'meeting'",
        workspace_id, start, end,
    )
    won = scalar(
        "SELECT COUNT(DISTINCT account_id) FROM activities WHERE workspace_id = ? "
        "AND created_at >= ? AND created_at <= ? AND type = 'stage_change' "
        "AND json_extract(metadata, '$.to') = 'won'",
        workspace_id, start, end,
    )
    return {
        "total_accounts": total_accounts,
        "qualified_leads": qualified,
        "contacts_found": contacts,
        "emails_sent": emails,
        "meetings_scheduled": meetings,
        "won_businesses": won,
    }


def _change(current: int, previous: int) -> float | None:
    # A percentage change from zero is undefined.  The UI shows an honest
    # "no prior-period data" state instead of inventing 100%.
    if previous == 0:
        return None
    return round(((current - previous) / previous) * 100, 1)


def _kpis(conn, workspace_id: str, period: dict) -> tuple[list[dict], dict]:
    start, end = _iso(period["start"]), _iso(period["end"])
    pstart, pend = _iso(period["previous_start"]), _iso(period["previous_end"])
    current = _counts(conn, workspace_id, start, end)
    previous = _counts(conn, workspace_id, pstart, pend)

    accounts = conn.execute(
        "SELECT first_seen, stage, lead_score FROM accounts WHERE workspace_id = ? "
        "AND first_seen >= ? AND first_seen <= ? AND archived_at IS NULL",
        (workspace_id, start, end),
    ).fetchall()
    contacts = conn.execute(
        "SELECT created_at FROM contacts WHERE workspace_id = ? "
        "AND created_at >= ? AND created_at <= ?",
        (workspace_id, start, end),
    ).fetchall()
    activities = conn.execute(
        "SELECT type, created_at, metadata FROM activities WHERE workspace_id = ? "
        "AND created_at >= ? AND created_at <= ?",
        (workspace_id, start, end),
    ).fetchall()

    bounds = _bucket_bounds(period["start"], period["end"], 12)
    series = {key: [0] * 12 for key in current}
    stage_series = {
        "discovered": [0] * 12,
        "qualified": [0] * 12,
        "conversions": [0] * 12,
    }
    for row in accounts:
        index = _bucket_index(row["first_seen"], bounds, period["end"])
        series["total_accounts"][index] += 1
        if row["stage"] in ("qualified", "contacted", "replied", "meeting", "won"):
            series["qualified_leads"][index] += 1
        stage_series["discovered"][index] += 1
        if row["stage"] in ("qualified", "contacted", "replied", "meeting", "won"):
            stage_series["qualified"][index] += 1
    for row in contacts:
        series["contacts_found"][_bucket_index(row["created_at"], bounds,
                                                period["end"])] += 1
    for row in activities:
        index = _bucket_index(row["created_at"], bounds, period["end"])
        if row["type"] in ("email_sent", "email", "outreach_sent"):
            series["emails_sent"][index] += 1
        if row["type"] == "stage_change":
            to = _activity_meta(row).get("to")
            if to == "meeting":
                series["meetings_scheduled"][index] += 1
            if to == "won":
                series["won_businesses"][index] += 1
                stage_series["conversions"][index] += 1

    meta = {
        "total_accounts": ("Total Accounts", "Businesses discovered in the selected period."),
        "qualified_leads": ("Qualified Leads", "Accounts discovered in the period that currently meet the qualification stage."),
        "contacts_found": ("Contacts Found", "Contacts added to accounts in the selected period."),
        "emails_sent": ("Emails Sent", "Sent-email activities recorded in the selected period."),
        "meetings_scheduled": ("Meetings Scheduled", "Accounts moved to the meeting stage in the selected period."),
        "won_businesses": ("Won Businesses", "Accounts moved to the won stage in the selected period."),
    }
    icons = {
        "total_accounts": "database",
        "qualified_leads": "check",
        "contacts_found": "target",
        "emails_sent": "send",
        "meetings_scheduled": "spark",
        "won_businesses": "shield",
    }
    cards = []
    for key, value in current.items():
        label, tooltip = meta[key]
        cards.append({
            "key": key,
            "label": label,
            "value": value,
            "previous": previous[key],
            "change": _change(value, previous[key]),
            "sparkline": series[key],
            "icon": icons[key],
            "tooltip": tooltip,
        })
    return cards, {"series": stage_series, "bounds": bounds}


def _distribution(conn, workspace_id: str, start: str, end: str) -> list[dict]:
    buckets = [
        ("excellent", "Excellent", 80, 100, "success"),
        ("strong", "Strong", 60, 79, "accent"),
        ("moderate", "Moderate", 40, 59, "warning"),
        ("low", "Low", 0, 39, "danger"),
    ]
    output = []
    total = 0
    for key, label, low, high, tone in buckets:
        count = conn.execute(
            "SELECT COUNT(*) FROM accounts WHERE workspace_id = ? "
            "AND first_seen >= ? AND first_seen <= ? AND archived_at IS NULL "
            "AND lead_score BETWEEN ? AND ?",
            (workspace_id, start, end, low, high),
        ).fetchone()[0]
        output.append({"key": key, "label": label, "range": [low, high],
                       "count": int(count), "tone": tone})
        total += int(count)
    for item in output:
        item["percent"] = round((item["count"] / total) * 100, 1) if total else 0
    return output


def _categories(conn, workspace_id: str, start: str, end: str,
                limit: int = 8) -> list[dict]:
    rows = conn.execute(
        "SELECT COALESCE(NULLIF(category, ''), 'Uncategorised') AS category, "
        "COUNT(*) AS count FROM accounts WHERE workspace_id = ? "
        "AND first_seen >= ? AND first_seen <= ? AND archived_at IS NULL "
        "GROUP BY category ORDER BY count DESC, category COLLATE NOCASE LIMIT ?",
        (workspace_id, start, end, limit),
    ).fetchall()
    total = conn.execute(
        "SELECT COUNT(*) FROM accounts WHERE workspace_id = ? "
        "AND first_seen >= ? AND first_seen <= ? AND archived_at IS NULL",
        (workspace_id, start, end),
    ).fetchone()[0]
    return [
        {
            "category": row["category"],
            "count": int(row["count"]),
            "percent": round((row["count"] / total) * 100, 1) if total else 0,
        }
        for row in rows
    ]


def _pipeline(conn, workspace_id: str, start: str, end: str) -> list[dict]:
    stages = [
        ("discovered", "Discovered"), ("qualified", "Qualified"),
        ("contacted", "Contacted"), ("replied", "Replied"),
        ("meeting", "Meeting"), ("won", "Won"), ("lost", "Lost"),
    ]
    counts = {
        row["stage"]: int(row["count"])
        for row in conn.execute(
            "SELECT stage, COUNT(*) AS count FROM accounts WHERE workspace_id = ? "
            "AND first_seen >= ? AND first_seen <= ? AND archived_at IS NULL "
            "GROUP BY stage",
            (workspace_id, start, end),
        ).fetchall()
    }
    return [
        {"stage": key, "label": label, "count": counts.get(key, 0)}
        for key, label in stages
    ]


def _activity(conn, workspace_id: str, start: str, end: str) -> list[dict]:
    rows = conn.execute(
        "SELECT a.*, ac.name AS account_name, ac.domain AS account_domain "
        "FROM activities a LEFT JOIN accounts ac ON ac.id = a.account_id "
        "WHERE a.workspace_id = ? AND a.created_at >= ? AND a.created_at <= ? "
        "ORDER BY a.created_at DESC, a.id DESC LIMIT 15",
        (workspace_id, start, end),
    ).fetchall()
    output = []
    for row in rows:
        data = dict(row)
        data["metadata"] = normalization.json_loads(data.get("metadata"), {})
        output.append(data)
    return output


def _knowledge(conn, workspace_id: str) -> dict:
    def count(table: str, extra: str = "") -> int:
        return int(conn.execute(
            f"SELECT COUNT(*) FROM {table} WHERE workspace_id = ? {extra}",
            (workspace_id,),
        ).fetchone()[0])

    return {
        "documents": count("workspace_documents"),
        "skills": count("skills", "AND active = 1"),
        "products": count("products", "AND active = 1"),
        "chunks": count("knowledge_chunks"),
    }


def _intelligence(conn, workspace_id: str) -> dict:
    providers = settings_store.provider_statuses()
    settings = settings_store.load_settings()
    last_research = conn.execute(
        "SELECT id, name, status, provider, completed_at, created_at, error "
        "FROM research_jobs WHERE workspace_id = ? AND status = 'completed' "
        "ORDER BY COALESCE(completed_at, created_at) DESC LIMIT 1",
        (workspace_id,),
    ).fetchone()
    pending_review = conn.execute(
        "SELECT COUNT(*) FROM review_queue WHERE workspace_id = ? "
        "AND status = 'pending'", (workspace_id,),
    ).fetchone()[0]
    awaiting_processing = conn.execute(
        "SELECT COUNT(*) FROM accounts WHERE workspace_id = ? AND "
        "qualification_status = 'unreviewed' AND stage = 'discovered' "
        "AND archived_at IS NULL", (workspace_id,),
    ).fetchone()[0]
    failed_jobs = conn.execute(
        "SELECT COUNT(*) FROM research_jobs WHERE workspace_id = ? "
        "AND status = 'failed'", (workspace_id,),
    ).fetchone()[0]
    active_jobs = conn.execute(
        "SELECT COUNT(*) FROM research_jobs WHERE workspace_id = ? "
        "AND status IN ('queued', 'running', 'paused')", (workspace_id,),
    ).fetchone()[0]
    configured = [key for key, value in providers.items() if value["configured"]]
    return {
        "providers": providers,
        "configured_providers": configured,
        "ai_provider_status": "configured"
        if (providers["openai"]["configured"]
            or providers.get("opencode", {}).get("configured")
            or providers.get("opencode_go", {}).get("configured"))
        else "not_configured",
        "discovery_engine_status": "ready" if configured else "no_providers",
        "discovery_provider": settings.get("discovery_provider", "openai"),
        "fallback_chain": settings.get("fallback_chain", []),
        "last_research": dict(last_research) if last_research else None,
        "accounts_awaiting_processing": int(awaiting_processing),
        "items_awaiting_review": int(pending_review),
        "failed_jobs": int(failed_jobs),
        "active_jobs": int(active_jobs),
    }


def get_overview(ctx: RequestContext) -> dict:
    workspace_id = resolve_workspace(ctx)
    period = _range(ctx)
    start, end = _iso(period["start"]), _iso(period["end"])
    cards, chart = _kpis(ctx.conn, workspace_id, period)
    workspace = workspaces.get_workspace(ctx.conn, workspace_id)
    return {
        "ok": True,
        "workspace_id": workspace_id,
        "workspace": dict(workspace) if workspace else {},
        "range": {
            "id": period["id"],
            "label": period["label"],
            "start": start,
            "end": end,
            "previous_start": _iso(period["previous_start"]),
            "previous_end": _iso(period["previous_end"]),
        },
        "kpis": cards,
        "performance": {
            "labels": [
                boundary.strftime("%d %b") for boundary in chart["bounds"]
            ],
            "discovered": chart["series"]["discovered"],
            "qualified": chart["series"]["qualified"],
            "conversions": chart["series"]["conversions"],
        },
        "lead_score_distribution": _distribution(ctx.conn, workspace_id, start, end),
        "top_categories": _categories(ctx.conn, workspace_id, start, end),
        "pipeline": _pipeline(ctx.conn, workspace_id, start, end),
        "recent_activity": _activity(ctx.conn, workspace_id, start, end),
        "knowledge": _knowledge(ctx.conn, workspace_id),
        "intelligence": _intelligence(ctx.conn, workspace_id),
        "quick_actions": [
            {"id": "new_campaign", "label": "New Campaign", "href": "/campaigns?new=1",
             "icon": "send"},
            {"id": "discover", "label": "Discover Businesses", "href": "/discover",
             "icon": "search"},
            {"id": "add_account", "label": "Add Account", "href": "/accounts?new=1",
             "icon": "plus"},
            {"id": "add_product", "label": "Add Product", "href": "/products?new=1",
             "icon": "box"},
            {"id": "add_skill", "label": "Add Skill", "href": "/skills?new=1",
             "icon": "spark"},
            {"id": "upload_document", "label": "Upload CV / Documents",
             "href": "/knowledge?upload=1", "icon": "database"},
        ],
        "empty": all(card["value"] == 0 for card in cards),
    }
