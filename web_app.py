"""
web_app.py — LeadForge local server (Step 1).

Runs on the Python standard library only (no Flask, no npm, no build step).
The legacy job-search UI and API remain available at ``/`` while the new
LeadForge settings surface lives at ``/settings``.

    python web_app.py
    # open http://127.0.0.1:8000/settings

Optional flags:
    python web_app.py --port 8080 --open

The server binds to loopback only and reads/writes the same SQLite database
as the legacy pipeline.
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import contextlib
import hashlib
import json
import logging
import mimetypes
import os
import sqlite3
import tempfile
import threading
import time
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import api.accounts as accounts_api
import api.activities as activities_api
import api.contacts as contacts_api
import api.discovery as discovery_api
import api.intelligence as intelligence_api
import api.knowledge as knowledge_api
import api.notifications as notifications_api
import api.overview as overview_api
import api.pitches as pitches_api
import api.search as search_api
import api.settings as settings_api
import api.setup as setup_api
import api.skills as skills_api
import api.system as system_api
import api.workspaces as workspaces_api
import app_version_state
import config
import database
import migrations
import pitching
import server_control
import settings_store
import storage
import workspaces
from api.common import RequestContext
from api.router import Router

BASE_DIR = Path(__file__).resolve().parent
WEB_DIR = BASE_DIR / "web"
REPORTS_DIR = BASE_DIR / "reports"
DB_PATH = Path(config.DB_PATH)
PROFILE_DIR = BASE_DIR / "profile"
OVERRIDES_FILE = PROFILE_DIR / "web_overrides.json"
PROFILE_FILE = PROFILE_DIR / "resume_profile.json"
PROFILE_DIR.mkdir(exist_ok=True)  # tracked via profile/.gitkeep; contents ignored

# Every configurable flag in config.py, grouped for the UI.
FLAGS_SCHEMA = [
    {"group": "Collection sources", "items": [
        {"key": "SERPER_ENABLED", "label": "Serper search", "type": "bool",
         "help": "Fetch local job results from the Serper API."},
        {"key": "SERPER_MAX_TERMS", "label": "Serper search terms", "type": "int",
         "help": "How many search terms Serper queries (max)."},
        {"key": "SERPER_LOCATION", "label": "Serper location", "type": "text",
         "help": "Location sent with each Serper query."},
        {"key": "BRIGHTDATA_ENABLED", "label": "Bright Data Maps", "type": "bool",
         "help": "Discover local organizations via Bright Data."},
        {"key": "BRIGHTDATA_MAX_TERMS", "label": "Bright Data categories", "type": "int",
         "help": "How many organization categories to search."},
        {"key": "BRIGHTDATA_LOCATION", "label": "Bright Data location", "type": "text",
         "help": "Map search location for organizations."},
        {"key": "BRIGHTDATA_RADIUS_KM", "label": "Search radius (km)", "type": "int",
         "help": "Radius around the map location."},
        {"key": "ORG_CATEGORIES", "label": "Organization categories", "type": "list",
         "help": "Business categories used for organization discovery (one per line)."},
        {"key": "HEADLESS", "label": "Headless browser", "type": "bool",
         "help": "Run the job-board browser without a visible window."},
        {"key": "NAV_TIMEOUT_MS", "label": "Navigation timeout (ms)", "type": "int",
         "help": "Page load timeout for the browser."},
    ]},
    {"group": "Targeting & search", "items": [
        {"key": "LOCAL_COUNTRY", "label": "Country", "type": "text",
         "help": "Country all results must belong to."},
        {"key": "LOCAL_REGION", "label": "Region / city", "type": "text",
         "help": "Primary city shown in reports and queries."},
        {"key": "SEARCH_TERMS", "label": "Job search terms", "type": "list",
         "help": "Terms sent to the search APIs (one per line). This is the message you send out."},
        {"key": "LOCAL_TARGETS", "label": "Accepted locations", "type": "list",
         "help": "Location keywords that pass the local filter (one per line)."},
        {"key": "REMOTE_BLACKLIST", "label": "Remote blacklist", "type": "list",
         "help": "Location keywords that force a reject (one per line)."},
        {"key": "MIN_SALARY_USD", "label": "Minimum salary (USD/mo)", "type": "int",
         "help": "Salary below this gets no salary points."},
    ]},
    {"group": "Scoring weights", "items": [
        {"key": "QUALIFY_THRESHOLD", "label": "Qualify threshold", "type": "int",
         "help": "Minimum score for a job to make the final report."},
        {"key": "STRONG_SKILL_WEIGHT", "label": "Strong skill weight", "type": "int", "help": "Points per strong-skill match."},
        {"key": "MEDIUM_SKILL_WEIGHT", "label": "Medium skill weight", "type": "int", "help": "Points per medium-skill match."},
        {"key": "TITLE_MATCH_WEIGHT", "label": "Title match weight", "type": "int", "help": "Points when the title matches a target role."},
        {"key": "LOCATION_WEIGHT", "label": "Location fit weight", "type": "int", "help": "Points for an accepted Kenyan location."},
        {"key": "SALARY_WEIGHT", "label": "Salary weight", "type": "int", "help": "Points when salary meets the minimum."},
        {"key": "FRESH_WEIGHT", "label": "Very fresh weight", "type": "int", "help": "Points for listings posted within 2 days."},
        {"key": "RECENT_WEIGHT", "label": "Recent weight", "type": "int", "help": "Points for undated or week-old listings."},
        {"key": "EMAIL_WEIGHT", "label": "Direct email weight", "type": "int", "help": "Points when a direct email is present."},
        {"key": "TOP_N_LETTERS", "label": "Top N outputs", "type": "int", "help": "Legacy cap for top outputs."},
    ]},
    {"group": "Filter lists", "items": [
        {"key": "STRONG_SKILLS", "label": "Strong skills", "type": "list", "help": "Skills worth high points (one per line)."},
        {"key": "MEDIUM_SKILLS", "label": "Medium skills", "type": "list", "help": "Skills worth bonus points (one per line)."},
        {"key": "TITLE_BLACKLIST", "label": "Title blacklist", "type": "list", "help": "Titles that are always rejected (one per line)."},
        {"key": "COMPANY_BLACKLIST", "label": "Company blacklist", "type": "list", "help": "Companies that are always rejected."},
        {"key": "URL_BLACKLIST", "label": "URL blacklist", "type": "list", "help": "URL fragments that are always rejected."},
        {"key": "HARD_REJECT", "label": "Hard-reject phrases", "type": "list", "help": "Phrases in a listing that force a reject."},
        {"key": "NICE_TO_HAVE", "label": "Nice-to-have phrases", "type": "list", "help": "Phrases that add a small bonus."},
        {"key": "SERPER_URL_BLACKLIST", "label": "Serper URL blacklist", "type": "list", "help": "URL fragments Serper should ignore."},
        {"key": "SERPER_URL_WHITELIST", "label": "Serper URL whitelist", "type": "list", "help": "URL fragments Serper should keep."},
        {"key": "SERPER_TITLE_BLACKLIST", "label": "Serper title blacklist", "type": "list", "help": "Search-result titles Serper should ignore."},
    ]},
    {"group": "AI & reporting", "items": [
        {"key": "USE_LLM_BI", "label": "LLM BI memos", "type": "bool",
         "help": "Use Claude for BI memos when an API key is set."},
        {"key": "USE_LLM_LETTERS", "label": "LLM cover letters", "type": "bool",
         "help": "Use Claude for cover letters (legacy feature)."},
        {"key": "LLM_MODEL", "label": "LLM model", "type": "text", "help": "Model used for letters."},
        {"key": "BI_MODEL", "label": "BI model", "type": "text", "help": "Model used for BI memos."},
        {"key": "REPORT_TO", "label": "Report recipient", "type": "text", "help": "Address used by the legacy email report."},
        {"key": "ANTHROPIC_API_KEY", "label": "Anthropic API key", "type": "secret", "env": "ANTHROPIC_API_KEY",
         "help": "Set in .env — enables LLM memos."},
        {"key": "BRIGHTDATA_API_KEY", "label": "Bright Data API key", "type": "secret", "env": "BRIGHTDATA_API_KEY",
         "help": "Set in .env — required for organization discovery."},
        {"key": "BRIGHTDATA_DATASET_ID", "label": "Bright Data dataset", "type": "secret", "env": "BRIGHTDATA_DATASET_ID",
         "help": "Set in .env — Bright Data dataset ID."},
    ]},
]

APP_ROUTES = {
    "/", "/overview", "/dashboard", "/app",
    "/campaigns", "/discover", "/accounts", "/pipeline", "/contacts",
    "/products", "/skills", "/knowledge", "/icps", "/workspaces",
    "/intelligence", "/sources", "/review", "/scoring",
    "/reports", "/settings", "/help", "/setup",
    "/leadforge.html", "/pipeline.html", "/settings.html", "/setup.html",
}

STATIC_FILES = {
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
}

NEW_STATIC = {
    "/leadforge.js": ("leadforge.js", "text/javascript; charset=utf-8"),
    "/leads.css": ("leads.css", "text/css; charset=utf-8"),
    "/pipeline.js": ("pipeline.js", "text/javascript; charset=utf-8"),
    "/pipeline.css": ("pipeline.css", "text/css; charset=utf-8"),
    "/settings.js": ("settings.js", "text/javascript; charset=utf-8"),
    "/theme-boot.js": ("theme-boot.js", "text/javascript; charset=utf-8"),
    "/tokens.css": ("tokens.css", "text/css; charset=utf-8"),
    "/components.css": ("components.css", "text/css; charset=utf-8"),
    "/setup.js": ("setup.js", "text/javascript; charset=utf-8"),
    "/setup.css": ("setup.css", "text/css; charset=utf-8"),
    "/app.css": ("app.css", "text/css; charset=utf-8"),
    "/unified.js": ("unified-app.js", "text/javascript; charset=utf-8"),
    "/legacy": ("index.html", "text/html; charset=utf-8"),
    "/legacy.html": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/favicon.svg": ("assets/favicon.svg", "image/svg+xml"),
}

APP_SHELL = ("app.html", "text/html; charset=utf-8")
NEW_STATIC_PREFIXES = ("/lib/", "/views/", "/assets/")
ALLOWED_STATIC_SUFFIXES = {
    ".html", ".js", ".css", ".svg", ".png", ".jpg", ".jpeg", ".webp",
    ".ico", ".woff", ".woff2", ".json", ".webmanifest",
}
MAX_BODY_BYTES = 12 * 1024 * 1024

PWA_PRECACHE_BASE = (
    "/app.html",
    "/overview",
    "/theme-boot.js",
    "/tokens.css",
    "/components.css",
    "/app.css",
    "/unified.js",
    "/favicon.svg",
    "/favicon.ico",
    "/apple-touch-icon.png",
    "/manifest.webmanifest",
)


def _precache_urls() -> list[str]:
    """All static app-shell assets the service worker should cache."""
    urls = list(PWA_PRECACHE_BASE)
    for folder in ("lib", "views", "assets"):
        root = WEB_DIR / folder
        if not root.exists():
            continue
        for path in sorted(root.rglob("*")):
            if path.is_file() and path.suffix.lower() in ALLOWED_STATIC_SUFFIXES:
                urls.append("/" + path.relative_to(WEB_DIR).as_posix())
    seen: set[str] = set()
    return [url for url in urls if not (url in seen or seen.add(url))]


def _web_cache_version() -> str:
    """Version + lightweight static fingerprint for service-worker updates."""
    digest = hashlib.sha256()
    digest.update(str(config.APP_VERSION).encode("utf-8"))
    for path in sorted(WEB_DIR.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in ALLOWED_STATIC_SUFFIXES:
            continue
        try:
            stat = path.stat()
        except OSError:
            continue
        digest.update(path.relative_to(WEB_DIR).as_posix().encode("utf-8"))
        digest.update(str(stat.st_size).encode("ascii"))
        digest.update(str(stat.st_mtime_ns).encode("ascii"))
    return f"{config.APP_VERSION}-{digest.hexdigest()[:12]}"


API = Router()
API.add("GET", "/api/settings/global", settings_api.get_global)
API.add("POST", "/api/settings/global", settings_api.post_global)
API.add("POST", "/api/settings/llm/test", settings_api.test_llm)
API.add("POST", "/api/settings/provider/test", settings_api.test_provider)

API.add("GET", "/api/overview", overview_api.get_overview)
API.add("GET", "/api/search", search_api.global_search)

API.add("GET", "/api/workspaces", workspaces_api.list_workspaces)
API.add("POST", "/api/workspaces", workspaces_api.create_workspace)
API.add("POST", "/api/workspaces/switch", workspaces_api.switch_workspace)
API.add("POST", "/api/workspaces/{id}/switch", workspaces_api.switch_workspace)
API.add("GET", "/api/workspaces/{id}", workspaces_api.get_workspace)
API.add("PUT", "/api/workspaces/{id}", workspaces_api.update_workspace)
API.add("DELETE", "/api/workspaces/{id}", workspaces_api.archive_workspace)
API.add("POST", "/api/workspaces/{id}/archive", workspaces_api.archive_workspace)
API.add("POST", "/api/workspaces/{id}/restore", workspaces_api.restore_workspace)
API.add("POST", "/api/workspaces/{id}/unarchive", workspaces_api.restore_workspace)
API.add("GET", "/api/workspaces/{id}/stats", workspaces_api.overview_stats)

API.add("GET", "/api/products", setup_api.list_products)
API.add("POST", "/api/products", setup_api.create_product)
API.add("GET", "/api/products/{id}", setup_api.get_product)
API.add("PUT", "/api/products/{id}", setup_api.update_product)
API.add("DELETE", "/api/products/{id}", setup_api.archive_product)

API.add("GET", "/api/skills", skills_api.list_skills)
API.add("POST", "/api/skills", skills_api.create_skill)
API.add("GET", "/api/skills/{id}", skills_api.get_skill)
API.add("PUT", "/api/skills/{id}", skills_api.update_skill)
API.add("DELETE", "/api/skills/{id}", skills_api.delete_skill)

API.add("GET", "/api/knowledge/search", knowledge_api.search_documents)
API.add("GET", "/api/knowledge/capabilities", knowledge_api.capabilities)
API.add("GET", "/api/knowledge", knowledge_api.list_documents)
API.add("POST", "/api/knowledge", knowledge_api.upload_document)
API.add("POST", "/api/knowledge/upload", knowledge_api.upload_document)
API.add("GET", "/api/knowledge/{id}", knowledge_api.get_document)
API.add("PUT", "/api/knowledge/{id}", knowledge_api.update_document)
API.add("DELETE", "/api/knowledge/{id}", knowledge_api.delete_document)
API.add("POST", "/api/knowledge/{id}/reprocess", knowledge_api.reprocess_document)
API.add("POST", "/api/knowledge/{id}/process", knowledge_api.reprocess_document)

API.add("GET", "/api/icps", setup_api.list_icps)
API.add("POST", "/api/icps", setup_api.create_icp)
API.add("GET", "/api/icps/{id}", setup_api.get_icp)
API.add("PUT", "/api/icps/{id}", setup_api.update_icp)
API.add("DELETE", "/api/icps/{id}", setup_api.delete_icp)

API.add("GET", "/api/campaigns", setup_api.list_campaigns)
API.add("POST", "/api/campaigns", setup_api.create_campaign)
API.add("GET", "/api/campaigns/{id}", setup_api.get_campaign)
API.add("PUT", "/api/campaigns/{id}", setup_api.update_campaign)
API.add("DELETE", "/api/campaigns/{id}", setup_api.delete_campaign)
API.add("GET", "/api/campaigns/{id}/progress", intelligence_api.campaign_progress)
API.add("POST", "/api/campaigns/{id}/discover", discovery_api.discover_campaign)
API.add("POST", "/api/import/csv", discovery_api.import_csv)

API.add("POST", "/api/discovery/start", intelligence_api.start_research)
API.add("POST", "/api/research/jobs", intelligence_api.start_research)
API.add("GET", "/api/research/jobs", intelligence_api.list_research_jobs)
API.add("GET", "/api/research/jobs/{id}", intelligence_api.get_research_job)
API.add("POST", "/api/research/jobs/{id}/pause", intelligence_api.pause_research)
API.add("POST", "/api/research/jobs/{id}/resume", intelligence_api.resume_research)
API.add("POST", "/api/research/jobs/{id}/cancel", intelligence_api.cancel_research)
API.add("GET", "/api/intelligence/status", intelligence_api.intelligence_status)
API.add("GET", "/api/intelligence/jobs", intelligence_api.list_research_jobs)
API.add("POST", "/api/intelligence/jobs", intelligence_api.start_research)
API.add("GET", "/api/intelligence/jobs/{id}", intelligence_api.get_research_job)
API.add("GET", "/api/intelligence/reviews", intelligence_api.list_reviews)

API.add("GET", "/api/review", intelligence_api.list_reviews)
API.add("GET", "/api/review/{id}", intelligence_api.get_review)
API.add("PUT", "/api/review/{id}", intelligence_api.edit_review)
API.add("POST", "/api/review/{id}/accept", intelligence_api.accept_review)
API.add("POST", "/api/review/{id}/promote", intelligence_api.accept_review)
API.add("POST", "/api/review/{id}/reject", intelligence_api.reject_review)
API.add("POST", "/api/review/{id}/duplicate", intelligence_api.mark_duplicate_review)
API.add("POST", "/api/review/{id}/request-research", intelligence_api.request_more_research)

API.add("GET", "/api/accounts/export", accounts_api.export_accounts)
API.add("GET", "/api/accounts/facets", accounts_api.account_facets)
API.add("GET", "/api/accounts", accounts_api.list_accounts)
API.add("POST", "/api/accounts", accounts_api.create_account)
API.add("POST", "/api/accounts/score", accounts_api.score_many)
API.add("POST", "/api/accounts/bulk", accounts_api.bulk_accounts)
API.add("GET", "/api/accounts/{id}", accounts_api.get_account)
API.add("PUT", "/api/accounts/{id}", accounts_api.update_account)
API.add("POST", "/api/accounts/{id}/score", accounts_api.score_one)

API.add("GET", "/api/saved-views", accounts_api.list_saved_views)
API.add("POST", "/api/saved-views", accounts_api.create_saved_view)
API.add("PUT", "/api/saved-views/{id}", accounts_api.update_saved_view)
API.add("DELETE", "/api/saved-views/{id}", accounts_api.delete_saved_view)

API.add("GET", "/api/contacts", contacts_api.list_all_contacts)
API.add("GET", "/api/accounts/{id}/contacts", contacts_api.list_contacts)
API.add("POST", "/api/accounts/{id}/contacts", contacts_api.create_contact)
API.add("GET", "/api/contacts/{id}", contacts_api.get_contact)
API.add("PUT", "/api/contacts/{id}", contacts_api.update_contact)
API.add("DELETE", "/api/contacts/{id}", contacts_api.delete_contact)

API.add("GET", "/api/accounts/{id}/signals", contacts_api.list_signals)
API.add("POST", "/api/accounts/{id}/signals", contacts_api.create_signal)
API.add("DELETE", "/api/signals/{id}", contacts_api.delete_signal)

API.add("GET", "/api/suppressions", contacts_api.list_suppressions)
API.add("POST", "/api/suppressions", contacts_api.create_suppression)
API.add("POST", "/api/suppressions/check", contacts_api.check_suppression)
API.add("DELETE", "/api/suppressions/{id}", contacts_api.delete_suppression)

API.add("POST", "/api/accounts/{id}/enrich", contacts_api.enrich)

API.add("GET", "/api/accounts/{id}/pitches", pitches_api.list_pitches)
API.add("POST", "/api/accounts/{id}/pitch", pitches_api.generate)
API.add("GET", "/api/pitches/{id}", pitches_api.get_pitch)

API.add("GET", "/api/accounts/{id}/activities", activities_api.list_activities)
API.add("POST", "/api/accounts/{id}/activities", activities_api.create_note)
API.add("POST", "/api/accounts/{id}/stage", activities_api.update_stage)
API.add("POST", "/api/accounts/{id}/follow-up", activities_api.set_follow_up)

API.add("GET", "/api/notifications", notifications_api.list_notifications)
API.add("POST", "/api/notifications/read-all", notifications_api.mark_all_read)
API.add("POST", "/api/notifications/{id}/read", notifications_api.mark_read)
API.add("DELETE", "/api/notifications/{id}", notifications_api.delete_notification)

API.add("GET", "/api/system/info", system_api.get_system_info)
API.add("GET", "/api/system/backups", system_api.list_backups)
API.add("POST", "/api/system/backup", system_api.create_backup)
API.add("POST", "/api/system/restore", system_api.restore_backup)
API.add("GET", "/api/system/logs", system_api.get_logs)
API.add("GET", "/api/server/info", system_api.get_server_info)
API.add("POST", "/api/server/restart", system_api.restart_server)
API.add("GET", "/api/legacy/flags", system_api.get_legacy_flags)
API.add("POST", "/api/legacy/flags", system_api.save_legacy_flags)
API.add("POST", "/api/legacy/flags/reset", system_api.reset_legacy_flags)
API.add("GET", "/api/legacy/profile", system_api.get_profile)
API.add("POST", "/api/legacy/profile", system_api.save_profile)
API.add("GET", "/api/legacy/run/status", system_api.get_legacy_run_status)

# ---------------------------------------------------------------------------
# Flag / override helpers
# ---------------------------------------------------------------------------
_EDITABLE_KEYS = {
    f["key"] for group in FLAGS_SCHEMA for f in group["items"]
    if f["type"] != "secret"
}
# Pristine snapshot so the UI always knows the real config.py defaults,
# even after overrides have patched the live config module.
_BASE_DEFAULTS = {k: getattr(config, k, None) for k in _EDITABLE_KEYS}


def load_overrides() -> dict:
    if not OVERRIDES_FILE.exists():
        return {}
    try:
        data = json.loads(OVERRIDES_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (ValueError, OSError):
        return {}


def save_overrides(data: dict) -> None:
    OVERRIDES_FILE.write_text(
        json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def get_flags() -> dict:
    overrides = load_overrides()
    groups = []
    for group in FLAGS_SCHEMA:
        items = []
        for f in group["items"]:
            item = dict(f)
            if f["type"] == "secret":
                item["value"] = "SET" if os.getenv(f["env"]) else ""
                item["configured"] = bool(os.getenv(f["env"]))
                items.append(item)
                continue
            default = _BASE_DEFAULTS.get(f["key"])
            value = overrides.get(f["key"], default)
            if f["type"] == "list" and isinstance(value, list):
                value = "\n".join(str(x) for x in value)
            item.update({
                "value": value,
                "default": default,
                "overridden": f["key"] in overrides,
            })
            items.append(item)
        groups.append({"group": group["group"], "items": items})
    return {"groups": groups, "overrides": overrides}


def apply_overrides(overrides: dict) -> None:
    """Patch the live config module with UI-supplied flag values."""
    for key, value in (overrides or {}).items():
        if key not in _EDITABLE_KEYS:
            continue
        default = _BASE_DEFAULTS.get(key)
        if isinstance(default, bool):
            setattr(config, key, str(value).lower() not in ("false", "0", "no", ""))
        elif isinstance(default, int):
            try:
                setattr(config, key, int(value))
            except (TypeError, ValueError):
                pass
        elif isinstance(default, list):
            if isinstance(value, str):
                value = [x.strip() for x in value.splitlines() if x.strip()]
            if isinstance(value, list):
                setattr(config, key, value)
        elif isinstance(default, str):
            setattr(config, key, str(value))


# ---------------------------------------------------------------------------
# Pipeline run state (single run at a time)
# ---------------------------------------------------------------------------
_run_lock = threading.Lock()
_run_state: dict = {
    "running": False,
    "last_run": None,       # "success" | "failed" | None
    "error": None,
    "started": None,
    "finished": None,
    "logs": [],
}


class _LogWriter:
    """Captures pipeline print() output into the in-memory run log."""

    def write(self, text: str) -> None:
        for line in str(text).splitlines():
            line = line.strip()
            if not line:
                continue
            _run_state["logs"].append(line)
            if len(_run_state["logs"]) > 400:
                _run_state["logs"].pop(0)

    def flush(self) -> None:
        pass


def _run_pipeline(force_resume: bool, dry_run: bool, overrides: dict,
                  use_job_boards: bool | None) -> None:
    _run_state.update(
        running=True,
        last_run=None,
        error=None,
        started=datetime.now().isoformat(timespec="seconds"),
        finished=None,
        logs=["> Starting pipeline..."],
    )
    original_reload = None
    try:
        import main as pipeline  # imported lazily so the UI starts fast
        import refresh

        apply_overrides(overrides)
        # Only instantiate collectors the run form enabled. Some collectors
        # call sys.exit() on missing API keys, so never invoke a disabled one.
        effective = {**load_overrides(), **overrides}
        active = []
        for collector in pipeline.API_COLLECTORS:
            name = collector.__name__
            flag = None
            if "BrightData" in name:
                flag = "BRIGHTDATA_ENABLED"
            elif "Serper" in name:
                flag = "SERPER_ENABLED"
            if flag is None or effective.get(flag, _BASE_DEFAULTS.get(flag, True)):
                active.append(collector)
        pipeline.API_COLLECTORS = active
        if use_job_boards is not None:
            if use_job_boards:
                from sites import SITES
                pipeline.KENYAN_SITES = [
                    s for s in SITES
                    if any(k in s["url"].lower() for k in pipeline.KENYAN_SITE_KEYWORDS)
                ]
            else:
                pipeline.KENYAN_SITES = []

        # main.run() reloads config; re-apply UI overrides immediately after.
        original_reload = refresh.reload_config

        def _reload_with_overrides():
            cfg = original_reload()
            apply_overrides(overrides)
            return cfg

        refresh.reload_config = _reload_with_overrides

        with contextlib.redirect_stdout(_LogWriter()):
            asyncio.run(pipeline.run(force_resume=force_resume, dry_run=dry_run))
        _run_state["logs"].append("> Pipeline finished successfully.")
        _run_state["last_run"] = "success"
    except BaseException as exc:  # collectors may call sys.exit() on missing keys
        _run_state["logs"].append(f"> ERROR: {exc}")
        _run_state["error"] = str(exc)
        _run_state["last_run"] = "failed"
    finally:
        if original_reload is not None:
            import refresh
            refresh.reload_config = original_reload
        apply_overrides({**_BASE_DEFAULTS, **load_overrides()})
        _run_state["finished"] = datetime.now().isoformat(timespec="seconds")
        _run_state["running"] = False


# ---------------------------------------------------------------------------
# Data helpers
# ---------------------------------------------------------------------------
def _connect() -> sqlite3.Connection:
    con = sqlite3.connect(str(DB_PATH))
    con.row_factory = sqlite3.Row
    return con


def _job_dict(row: sqlite3.Row) -> dict:
    d = dict(row)
    d["reasons"] = [x.strip() for x in (d.get("reasons") or "").split(";") if x.strip()]
    d["bi_recommendation"] = d.get("bi_recommendation") or ""
    d["apply_link"] = d.get("apply_url") or d.get("url") or ""
    return d


def get_stats() -> dict:
    con = _connect()
    try:
        total = con.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
        actions = {
            (r[0] or "new"): r[1]
            for r in con.execute(
                "SELECT COALESCE(user_action, 'new'), COUNT(*) FROM jobs GROUP BY 1"
            )
        }
        avg_score = con.execute(
            "SELECT ROUND(AVG(score), 1) FROM jobs WHERE score >= 0"
        ).fetchone()[0] or 0
        orgs = con.execute(
            "SELECT COUNT(DISTINCT company) FROM jobs "
            "WHERE company IS NOT NULL AND TRIM(company) != ''"
        ).fetchone()[0]
        sources = [
            {"name": (r[0] or "unknown"), "count": r[1]}
            for r in con.execute(
                "SELECT source, COUNT(*) AS c FROM jobs GROUP BY source ORDER BY c DESC"
            )
        ]
        top_orgs = [
            {"company": r[0], "count": r[1], "avg_score": r[2] or 0}
            for r in con.execute(
                "SELECT company, COUNT(*) AS c, ROUND(AVG(score), 1) AS a "
                "FROM jobs WHERE company IS NOT NULL AND TRIM(company) != '' "
                "GROUP BY company ORDER BY c DESC, a DESC LIMIT 8"
            )
        ]
        buckets = [
            {"label": label, "count": con.execute(sql, (lo, hi)).fetchone()[0]}
            for label, lo, hi in [
                ("75+", 75, 999),
                ("60-74", 60, 74),
                ("45-59", 45, 59),
                ("30-44", 30, 44),
                ("0-29", 0, 29),
            ]
            for sql in ["SELECT COUNT(*) FROM jobs WHERE score BETWEEN ? AND ?"]
        ]
        latest = con.execute("SELECT MAX(fetched_at) FROM jobs").fetchone()[0]
        return {
            "total": total,
            "actions": {
                "new": actions.get("new", 0),
                "applied": actions.get("applied", 0),
                "ignored": actions.get("ignored", 0),
                "rejected": actions.get("rejected", 0),
            },
            "avg_score": avg_score,
            "organizations": orgs,
            "sources": sources,
            "top_orgs": top_orgs,
            "score_buckets": buckets,
            "latest_fetch": latest,
            "reports": len(list_reports()),
        }
    finally:
        con.close()


def get_jobs(params: dict) -> dict:
    clauses: list[str] = []
    values: list = []

    search = (params.get("search") or [""])[0].strip()
    source = (params.get("source") or [""])[0].strip()
    status = (params.get("status") or ["all"])[0].strip()
    min_score = (params.get("min_score") or ["0"])[0]
    sort = (params.get("sort") or ["score_desc"])[0]

    if search:
        like = f"%{search}%"
        clauses.append(
            "(title LIKE ? OR company LIKE ? OR location LIKE ? "
            "OR description LIKE ? OR reasons LIKE ?)"
        )
        values += [like] * 5
    if source:
        clauses.append("source = ?")
        values.append(source)
    if status == "new":
        clauses.append("user_action IS NULL")
    elif status in ("applied", "ignored", "rejected"):
        clauses.append("user_action = ?")
        values.append(status)
    try:
        min_score = int(min_score)
    except ValueError:
        min_score = 0
    if min_score > 0:
        clauses.append("score >= ?")
        values.append(min_score)

    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    order = {
        "score_desc": "score DESC, fetched_at DESC",
        "score_asc": "score ASC, fetched_at DESC",
        "recent": "fetched_at DESC",
        "title": "title COLLATE NOCASE ASC",
        "company": "company COLLATE NOCASE ASC",
    }.get(sort, "score DESC, fetched_at DESC")

    con = _connect()
    try:
        total = con.execute(
            "SELECT COUNT(*) FROM jobs" + where, values
        ).fetchone()[0]
        rows = con.execute(
            "SELECT * FROM jobs" + where + " ORDER BY " + order + " LIMIT 1000",
            values,
        ).fetchall()
        return {"total": total, "jobs": [_job_dict(r) for r in rows]}
    finally:
        con.close()


def get_organizations() -> list[dict]:
    con = _connect()
    try:
        rows = con.execute(
            "SELECT company, location, MAX(score) AS best, "
            "ROUND(AVG(score), 1) AS avg_score, COUNT(*) AS roles "
            "FROM jobs WHERE company IS NOT NULL AND TRIM(company) != '' "
            "GROUP BY company ORDER BY roles DESC, avg_score DESC"
        ).fetchall()
        result = []
        for r in rows:
            jobs = con.execute(
                "SELECT title, score, apply_url, url, bi_recommendation "
                "FROM jobs WHERE company = ? ORDER BY score DESC",
                (r["company"],),
            ).fetchall()
            memo = next((j["bi_recommendation"] for j in jobs if j["bi_recommendation"]), "")
            result.append({
                "company": r["company"],
                "location": r["location"] or "",
                "best": r["best"] or 0,
                "avg_score": r["avg_score"] or 0,
                "roles": r["roles"],
                "memo": memo,
                "titles": [j["title"] for j in jobs],
            })
        return result
    finally:
        con.close()


def list_reports() -> list[dict]:
    if not REPORTS_DIR.exists():
        return []
    items = []
    for p in REPORTS_DIR.glob("*.txt"):
        st = p.stat()
        items.append({
            "name": p.name,
            "size": st.st_size,
            "modified": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M"),
        })
    return sorted(items, key=lambda x: x["modified"], reverse=True)


def read_report(name: str) -> str:
    target = (REPORTS_DIR / unquote(name)).resolve()
    if target.parent != REPORTS_DIR.resolve() or target.suffix != ".txt" or not target.exists():
        raise ValueError("Report not found")
    return target.read_text(encoding="utf-8", errors="replace")


def _as_lines(value) -> list[str]:
    if isinstance(value, list):
        return [str(x).strip() for x in value if str(x).strip()]
    if isinstance(value, str):
        return [x.strip() for x in value.replace(",", "\n").splitlines() if x.strip()]
    return []


def save_profile(payload: dict) -> dict:
    """Persist a user-built profile and its targeting settings."""
    profile = {
        "name": str(payload.get("name", "")).strip(),
        "email": str(payload.get("email", "")).strip(),
        "years": int(payload.get("years", 0) or 0),
        "titles": _as_lines(payload.get("titles")),
        "skills": _as_lines(payload.get("skills")),
        "summary": str(payload.get("summary", "")).strip(),
        "highlights": _as_lines(payload.get("highlights")),
        "raw_text": "",
    }
    PROFILE_FILE.write_text(
        json.dumps(profile, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    config.PROFILE = profile

    target = payload.get("target") or {}
    overrides = load_overrides()
    # Form-friendly names -> config flag names
    alias = {
        "country": "LOCAL_COUNTRY",
        "region": "LOCAL_REGION",
        "min_salary": "MIN_SALARY_USD",
        "threshold": "QUALIFY_THRESHOLD",
    }
    for source, key in alias.items():
        if source in target and str(target[source]).strip() != "":
            overrides[key] = target[source]
    for key in ("LOCAL_COUNTRY", "LOCAL_REGION", "MIN_SALARY_USD", "QUALIFY_THRESHOLD"):
        if key in target and str(target[key]).strip() != "":
            overrides[key] = target[key]
    if "locations" in target:
        overrides["LOCAL_TARGETS"] = _as_lines(target["locations"])
    if "search_terms" in target:
        overrides["SEARCH_TERMS"] = _as_lines(target["search_terms"])
    save_overrides(overrides)
    apply_overrides(overrides)
    return profile


def parse_uploaded_resume(filename: str, content_b64: str) -> dict:
    """Parse an uploaded resume into a user profile (no raw text retained)."""
    ext = Path(filename or "").suffix.lower()
    if ext not in {".pdf", ".docx", ".txt"}:
        raise ValueError("Please upload a PDF, DOCX or TXT file")
    try:
        raw = base64.b64decode(content_b64, validate=True)
    except Exception as exc:  # noqa: BLE001
        raise ValueError("Invalid file content") from exc
    if not raw:
        raise ValueError("The file is empty")
    if len(raw) > 8 * 1024 * 1024:
        raise ValueError("File too large — maximum size is 8 MB")

    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=ext)
    try:
        tmp.write(raw)
        tmp.close()
        from parse_resume import build_profile
        parsed = build_profile(tmp.name)
    finally:
        Path(tmp.name).unlink(missing_ok=True)

    # Keep the user's resume privately in profile/ (gitignored) so it can be
    # re-parsed later; remove any older format to avoid ambiguity.
    for old in PROFILE_DIR.glob("resume.*"):
        old.unlink()
    (PROFILE_DIR / f"resume{ext}").write_bytes(raw)

    profile = {
        "name": str(parsed.get("name", "")).strip(),
        "email": str(parsed.get("email", "")).strip(),
        "years": int(parsed.get("years", 0) or 0),
        "titles": _as_lines(parsed.get("titles")),
        "skills": _as_lines(parsed.get("skills")),
        "summary": str(parsed.get("summary", "")).strip(),
        "highlights": _as_lines(parsed.get("highlights")),
        "raw_text": "",  # never keep the full resume text on disk
    }
    PROFILE_FILE.write_text(
        json.dumps(profile, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    config.PROFILE = profile
    return profile


def get_profile() -> dict:
    p = config.PROFILE
    return {
        "setup_complete": bool(str(p.get("name", "")).strip() and p.get("skills")),
        "suggestions": {
            "skills": list(config.STRONG_SKILLS) + list(config.MEDIUM_SKILLS),
        },
        "profile": {
            "name": p.get("name", ""),
            "email": p.get("email", ""),
            "years": p.get("years", 0),
            "titles": p.get("titles", []),
            "skills": p.get("skills", []),
            "summary": p.get("summary", ""),
            "highlights": p.get("highlights", []),
        },
        "target": {
            "country": config.LOCAL_COUNTRY,
            "region": config.LOCAL_REGION,
            "threshold": config.QUALIFY_THRESHOLD,
            "top_n": config.TOP_N_LETTERS,
            "search_terms": config.SEARCH_TERMS,
        },
        "meta": {
            "db_path": config.DB_PATH,
            "llm_bi": config.USE_LLM_BI,
        },
    }


# ---------------------------------------------------------------------------
# HTTP handler
# ---------------------------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    server_version = f"LeadForge/{config.APP_VERSION}"

    def log_message(self, *_args):  # keep the terminal clean
        pass

    # -- security helpers -------------------------------------------------
    def _allowed_origins(self) -> set[str]:
        try:
            port = self.server.server_address[1]
        except (AttributeError, IndexError, TypeError):
            port = None
        if not port:
            return set()
        return {
            f"http://127.0.0.1:{port}",
            f"http://localhost:{port}",
            f"http://[::1]:{port}",
        }

    def _origin_allowed(self) -> bool:
        origin = (self.headers.get("Origin") or "").strip()
        return not origin or origin in self._allowed_origins()

    def _security_headers(self, cache_control: str = "no-store") -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Permissions-Policy", "geolocation=(), microphone=(), camera=()"
        )
        self.send_header("Cache-Control", cache_control)

    def _cors_headers(self) -> None:
        origin = (self.headers.get("Origin") or "").strip()
        if origin and origin in self._allowed_origins():
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
            self.send_header(
                "Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS"
            )
            self.send_header(
                "Access-Control-Allow-Headers", "Content-Type, X-Workspace-Id"
            )

    def _send_bytes(self, body: bytes, content_type: str,
                    status: int = 200, *,
                    cache_control: str = "no-store",
                    extra_headers: dict[str, str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self._security_headers(cache_control)
        for name, value in (extra_headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, payload, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self._security_headers()
        self._cors_headers()
        self.end_headers()
        self.wfile.write(body)

    # -- static files -----------------------------------------------------
    def _serve_web_file(self, filename: str,
                        content_type: str | None = None, *,
                        cache_control: str = "no-store") -> None:
        try:
            root = WEB_DIR.resolve()
            target = (WEB_DIR / filename).resolve()
        except OSError:
            self.send_error(404, "File not found")
            return
        if not target.is_relative_to(root) or not target.is_file():
            self.send_error(404, "File not found")
            return
        if target.suffix.lower() not in ALLOWED_STATIC_SUFFIXES:
            self.send_error(404, "File not found")
            return
        try:
            body = target.read_bytes()
        except OSError:
            self.send_error(404, "File not found")
            return
        ctype = content_type or mimetypes.guess_type(str(target))[0]
        ctype = ctype or "application/octet-stream"
        if ctype.startswith("text/") or ctype in (
            "application/javascript", "application/json"
        ):
            if "charset" not in ctype:
                ctype += "; charset=utf-8"
        self._send_bytes(body, ctype, cache_control=cache_control)

    def _send_static(self, filename: str, content_type: str, *,
                     cache_control: str = "no-store") -> None:
        self._serve_web_file(filename, content_type, cache_control=cache_control)

    def _serve_service_worker(self) -> None:
        """Serve /sw.js with the current app version and precache manifest."""
        template_path = WEB_DIR / "sw.js"
        try:
            template = template_path.read_text(encoding="utf-8")
        except OSError:
            self.send_error(404, "File not found")
            return
        precache = _precache_urls()
        body = (
            template
            .replace("__APP_VERSION__", json.dumps(config.APP_VERSION))
            .replace("__CACHE_VERSION__", json.dumps(_web_cache_version()))
            .replace("__PRECACHE__", json.dumps(precache))
        ).encode("utf-8")
        self._send_bytes(
            body,
            "application/javascript; charset=utf-8",
            cache_control="no-cache",
            extra_headers={"Service-Worker-Allowed": "/"},
        )

    # -- request body -----------------------------------------------------
    def _body_json(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length", 0) or 0)
        except (TypeError, ValueError):
            raise ValueError("Invalid Content-Length") from None
        if not length:
            return {}
        if length < 0:
            raise ValueError("Invalid Content-Length")
        if length > MAX_BODY_BYTES:
            raise ValueError("Request body is too large")
        try:
            data = json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise ValueError("Invalid JSON body") from None
        if not isinstance(data, dict):
            raise ValueError("JSON body must be an object")
        return data

    # -- new API dispatch ------------------------------------------------
    def _dispatch_new(self, method: str, body: dict) -> bool:
        parsed = urlparse(self.path)
        ctx = RequestContext(
            method=method,
            path=parsed.path,
            query=parse_qs(parsed.query),
            body=body if isinstance(body, dict) else {},
            headers={k.lower(): v for k, v in self.headers.items()},
        )
        try:
            ctx.conn = database.connect()
        except (sqlite3.Error, OSError):
            self._send_json(
                {"ok": False, "error": "Database is unavailable",
                 "code": "DATABASE_UNAVAILABLE"},
                500,
            )
            return True
        try:
            result = API.dispatch(ctx)
            if result is None:
                return False
            status, payload = result
            self._send_json(payload, status)
            return True
        finally:
            ctx.conn.close()

    # -- HTTP verbs -------------------------------------------------------
    def do_OPTIONS(self) -> None:  # noqa: N802
        if not self._origin_allowed():
            self._send_json(
                {"ok": False, "error": "Cross-origin request rejected",
                 "code": "ORIGIN_REJECTED"},
                403,
            )
            return
        self.send_response(204)
        self._security_headers()
        self._cors_headers()
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)

        if path == "/sw.js":
            self._serve_service_worker()
            return
        if path == "/manifest.webmanifest":
            self._serve_web_file(
                "manifest.webmanifest",
                "application/manifest+json; charset=utf-8",
                cache_control="no-cache",
            )
            return
        if path == "/favicon.ico":
            self._serve_web_file("assets/icons/leadforge.ico", "image/x-icon")
            return
        if path in ("/apple-touch-icon.png", "/apple-touch-icon-precomposed.png"):
            self._serve_web_file(
                "assets/icons/apple-touch-icon.png",
                "image/png",
            )
            return
        if path in STATIC_FILES:
            name, ctype = STATIC_FILES[path]
            self._send_static(name, ctype)
            return
        if path in NEW_STATIC:
            name, ctype = NEW_STATIC[path]
            self._send_static(name, ctype)
            return
        if path in APP_ROUTES or path.startswith("/accounts/"):
            self._send_static(*APP_SHELL)
            return
        if path.startswith(NEW_STATIC_PREFIXES):
            self._serve_web_file(path.lstrip("/"))
            return
        if self._dispatch_new("GET", {}):
            return

        try:
            if path == "/api/stats":
                self._send_json(get_stats())
            elif path == "/api/jobs":
                self._send_json(get_jobs(query))
            elif path == "/api/organizations":
                self._send_json(get_organizations())
            elif path == "/api/reports":
                self._send_json(list_reports())
            elif path == "/api/report":
                name = (query.get("name") or [""])[0]
                self._send_json({"name": name, "content": read_report(name)})
            elif path == "/api/profile":
                self._send_json(get_profile())
            elif path == "/api/flags":
                self._send_json(get_flags())
            elif path == "/api/run/status":
                with _run_lock:
                    snapshot = dict(_run_state)
                    snapshot["logs"] = list(_run_state["logs"])
                self._send_json(snapshot)
            else:
                self._send_json({"error": "Not found"}, 404)
        except Exception as exc:  # noqa: BLE001
            self._send_json({"error": str(exc)}, 500)

    def do_POST(self) -> None:  # noqa: N802
        if not self._origin_allowed():
            self._send_json(
                {"ok": False, "error": "Cross-origin request rejected",
                 "code": "ORIGIN_REJECTED"},
                403,
            )
            return
        path = urlparse(self.path).path
        try:
            body = self._body_json()
        except ValueError as exc:
            self._send_json(
                {"ok": False, "error": str(exc), "code": "INVALID_BODY"}, 400
            )
            return
        if self._dispatch_new("POST", body):
            return

        try:
            if path == "/api/profile":
                profile = save_profile(body)
                self._send_json({"ok": True, "profile": profile})

            elif path == "/api/resume/upload":
                profile = parse_uploaded_resume(
                    str(body.get("filename", "")), str(body.get("content", ""))
                )
                self._send_json({"ok": True, "profile": profile})

            elif path == "/api/action":
                fingerprint = (body.get("fingerprint") or "").strip()
                action = (body.get("action") or "").strip()
                if not fingerprint or action not in ("applied", "ignored", "rejected", "none"):
                    self._send_json({"error": "Invalid fingerprint or action"}, 400)
                    return
                storage.init_db()
                storage.set_user_action(fingerprint, None if action == "none" else action)
                self._send_json({"ok": True, "fingerprint": fingerprint, "action": action})

            elif path == "/api/flags":
                overrides = body.get("overrides") or {}
                if not isinstance(overrides, dict):
                    self._send_json({"error": "overrides must be an object"}, 400)
                    return
                current = load_overrides()
                current.update(overrides)
                save_overrides(current)
                apply_overrides(current)
                self._send_json({"ok": True, "overrides": current})

            elif path == "/api/reset-flags":
                if OVERRIDES_FILE.exists():
                    OVERRIDES_FILE.unlink()
                apply_overrides(_BASE_DEFAULTS)
                self._send_json({"ok": True})

            elif path == "/api/run":
                overrides = body.get("overrides") or {}
                if not isinstance(overrides, dict):
                    self._send_json({"error": "overrides must be an object"}, 400)
                    return
                if body.get("save_defaults"):
                    current = load_overrides()
                    current.update(overrides)
                    save_overrides(current)

                effective = {**load_overrides(), **overrides}
                with _run_lock:
                    if _run_state["running"]:
                        self._send_json({"error": "A run is already in progress"}, 409)
                        return
                    t = threading.Thread(
                        target=_run_pipeline,
                        kwargs={
                            "force_resume": bool(body.get("force_resume", False)),
                            "dry_run": bool(body.get("dry_run", False)),
                            "overrides": effective,
                            "use_job_boards": body.get("use_job_boards"),
                        },
                        daemon=True,
                    )
                    t.start()
                self._send_json({"ok": True, "message": "Pipeline started"})

            else:
                self._send_json({"error": "Not found"}, 404)
        except Exception as exc:  # noqa: BLE001
            self._send_json({"error": str(exc)}, 500)

    def do_PUT(self) -> None:  # noqa: N802
        if not self._origin_allowed():
            self._send_json(
                {"ok": False, "error": "Cross-origin request rejected",
                 "code": "ORIGIN_REJECTED"},
                403,
            )
            return
        try:
            body = self._body_json()
        except ValueError as exc:
            self._send_json(
                {"ok": False, "error": str(exc), "code": "INVALID_BODY"}, 400
            )
            return
        if self._dispatch_new("PUT", body):
            return
        self._send_json({"error": "Not found"}, 404)

    def do_DELETE(self) -> None:  # noqa: N802
        if not self._origin_allowed():
            self._send_json(
                {"ok": False, "error": "Cross-origin request rejected",
                 "code": "ORIGIN_REJECTED"},
                403,
            )
            return
        if self._dispatch_new("DELETE", {}):
            return
        self._send_json({"error": "Not found"}, 404)


def _configure_logging() -> None:
    logger = logging.getLogger("leadforge")
    if logger.handlers:
        return
    try:
        config.LOG_DIR.mkdir(parents=True, exist_ok=True)
        handler = logging.FileHandler(
            config.LOG_DIR / "leadforge.log", encoding="utf-8"
        )
        handler.setFormatter(
            logging.Formatter(
                "%(asctime)s %(levelname)s %(name)s: %(message)s"
            )
        )
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    except OSError:
        # Logging must never prevent the local server from starting.
        pass


def main() -> None:
    parser = argparse.ArgumentParser(description="LeadForge local server")
    parser.add_argument("--port", type=int, default=8000, help="Port (default: 8000)")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--open", action="store_true", help="Open a browser tab on start")
    parser.add_argument("--wait-pid", type=int, default=0, help=argparse.SUPPRESS)
    args = parser.parse_args()

    if args.host not in ("127.0.0.1", "localhost"):
        parser.error("LeadForge only binds to loopback (127.0.0.1 or localhost).")

    os.chdir(BASE_DIR)  # keep relative config paths (jobs.db, reports/) working
    _configure_logging()

    if args.wait_pid:
        print(f"  Restart   ->  waiting for PID {args.wait_pid} to exit")
        server_control.wait_for_process_exit(args.wait_pid)
        server_control.wait_for_port_free(args.host, args.port)

    existing = server_control.existing_instance(args.host, args.port)
    if existing:
        url = existing.get("url") or f"http://{args.host}:{args.port}"
        print(f"\n  LeadForge  ->  {url}")
        print("  Already running; this launch did not start a second server.")
        print("  Use Settings > Server > Restart to restart the active instance.")
        if args.open:
            webbrowser.open(url)
        return

    apply_overrides(load_overrides())  # restore saved flag defaults on startup
    db_info = database.initialize()
    settings_store.apply_to_config(settings_store.load_settings())
    interrupted = intelligence_api.recover_stale_jobs()
    if interrupted:
        print(f"  Research   ->  {interrupted} interrupted job(s) marked failed")
    demo_conn = database.connect()
    repaired_accounts = 0
    removed_pitch_drafts = 0
    app_update: dict = {}
    try:
        # Repair accounts promoted before the review-to-account score handoff
        # was fixed, collapse legacy duplicate pitch drafts, then repair
        # campaign names and seed demo data if needed.
        repaired_accounts = intelligence_api.repair_promoted_account_scores(demo_conn)
        removed_pitch_drafts = pitching.dedupe_pitch_drafts(demo_conn)
        migrations.apply_campaign_name_identity(demo_conn)
        demo_icp = workspaces.seed_demo_icp(demo_conn)
        app_update = app_version_state.record_startup(demo_conn)
    finally:
        demo_conn.close()
    if repaired_accounts:
        print(f"  Accounts   ->  restored scores for {repaired_accounts} promoted account(s)")
    if removed_pitch_drafts:
        print(f"  Pitches    ->  removed {removed_pitch_drafts} superseded draft(s)")
    if demo_icp:
        print(f"  Demo ICP   ->  {demo_icp['name']}")
    if app_update.get("startup_upgraded"):
        print(
            f"  Upgrade    ->  {app_update.get('previous_version')} -> "
            f"{app_update.get('version')} "
            f"({app_update.get('notifications_created', 0)} notification(s))"
        )

    url = f"http://{args.host}:{args.port}"
    print(f"\n  LeadForge  ->  {url}")
    print(f"  Settings   ->  {url}/settings")
    print(f"  Database   ->  {db_info['path']} (schema v{db_info['version']})")
    if db_info.get("backup"):
        print(f"  Backup     ->  {db_info['backup']}")
    print("  Press Ctrl+C to stop.\n")
    def _open_browser() -> None:
        time.sleep(1.2)  # let the server bind before the browser connects
        webbrowser.open(url)

    if args.open:
        threading.Thread(target=_open_browser, daemon=True).start()

    server = None
    bind_deadline = time.time() + (15 if args.wait_pid else 0)
    while True:
        try:
            server = ThreadingHTTPServer((args.host, args.port), Handler)
            break
        except OSError as exc:
            if time.time() < bind_deadline:
                time.sleep(0.3)
                continue
            existing = server_control.existing_instance(args.host, args.port)
            if existing:
                url = existing.get("url") or f"http://{args.host}:{args.port}"
                print(f"\n  LeadForge  ->  {url}")
                print("  Already running; this launch did not start a second server.")
                if args.open:
                    webbrowser.open(url)
                return
            print(f"\n  LeadForge could not bind {args.host}:{args.port}: {exc}")
            raise SystemExit(1) from exc
    server.daemon_threads = True
    server_control.configure(server, args.host, args.port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n  Stopped.")
    finally:
        server.server_close()
        server_control.clear()


if __name__ == "__main__":
    main()
