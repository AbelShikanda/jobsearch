"""System diagnostics, data management, and legacy-compatible flags."""
from __future__ import annotations

import json
import logging
import os
import sqlite3
from pathlib import Path

import app_version_state
import config
import database
import migrations
import normalization
import server_control
import settings_store
import workspaces
from api.common import ApiError, RequestContext, optional_str, require_object, resolve_workspace

log = logging.getLogger("leadforge.system")


def _db_path() -> Path:
    return database.resolve_db_path(config.DB_PATH)


def _backup_dir() -> Path:
    path = Path(config.BACKUP_DIR)
    if not path.is_absolute():
        path = Path(__file__).resolve().parent.parent / path
    path.mkdir(parents=True, exist_ok=True)
    return path


def _table_counts(conn: sqlite3.Connection) -> dict:
    tables = (
        "workspaces", "accounts", "contacts", "signals", "activities",
        "campaigns", "products", "icps", "skills", "workspace_documents",
        "knowledge_chunks", "research_jobs", "research_sources", "review_queue",
        "saved_views", "notifications", "suppressions",
    )
    counts = {}
    for table in tables:
        try:
            counts[table] = int(conn.execute(
                f"SELECT COUNT(*) FROM {table}"
            ).fetchone()[0])
        except sqlite3.Error:
            counts[table] = 0
    return counts


def get_system_info(ctx: RequestContext) -> dict:
    resolve_workspace(ctx)
    path = _db_path()
    size = path.stat().st_size if path.exists() else 0
    integrity = "unavailable"
    try:
        integrity = ctx.conn.execute("PRAGMA integrity_check").fetchone()[0]
    except sqlite3.Error:
        pass
    return {
        "ok": True,
        "version": config.APP_VERSION,
        "version_state": app_version_state.info(),
        "schema_version": database.current_version(ctx.conn),
        "latest_schema_version": migrations.LATEST_VERSION,
        "database": {
            "path": str(path),
            "size_bytes": size,
            "integrity": integrity,
        },
        "counts": _table_counts(ctx.conn),
        "providers": settings_store.provider_statuses(),
        "workspaces": len(workspaces.list_workspaces(ctx.conn)),
        "python": os.sys.version.split()[0],
        "platform": os.name,
        "server": server_control.info(),
    }


def get_server_info(ctx: RequestContext) -> dict:
    return {
        "ok": True,
        "app": "LeadForge",
        "version": config.APP_VERSION,
        "version_state": app_version_state.info(),
        "server": server_control.info(),
    }


def restart_server(ctx: RequestContext) -> tuple[int, dict]:
    resolve_workspace(ctx)
    result = server_control.request_restart()
    if not result.get("ok"):
        raise ApiError(
            int(result.get("status") or 409),
            "SERVER_RESTART_UNAVAILABLE",
            str(result.get("message") or "Server restart is not available."),
        )
    return 202, {"ok": True, "server": result}


def list_backups(ctx: RequestContext) -> dict:
    resolve_workspace(ctx)
    folder = _backup_dir()
    items = []
    for path in sorted(folder.glob("*.db"), key=lambda p: p.stat().st_mtime,
                       reverse=True)[:100]:
        stat = path.stat()
        items.append({
            "filename": path.name,
            "size_bytes": stat.st_size,
            "modified_at": stat.st_mtime,
            "modified": __import__("datetime").datetime.fromtimestamp(
                stat.st_mtime
            ).isoformat(timespec="seconds"),
        })
    return {"ok": True, "backups": items, "directory": str(folder)}


def create_backup(ctx: RequestContext) -> tuple[int, dict]:
    resolve_workspace(ctx)
    target = database.backup_database(ctx.conn, _db_path(), _backup_dir())
    return 201, {
        "ok": True,
        "backup": target.name,
        "path": str(target),
        "size_bytes": target.stat().st_size,
    }


def restore_backup(ctx: RequestContext) -> dict:
    payload = require_object(ctx.body)
    filename = Path(optional_str(payload, "filename", "", 255)).name
    if not filename:
        raise ApiError(400, "MISSING_FIELD", "filename is required",
                       {"field": "filename"})
    folder = _backup_dir().resolve()
    source_path = (folder / filename).resolve()
    if not source_path.is_relative_to(folder) or source_path.suffix != ".db":
        raise ApiError(400, "INVALID_FILE", "Invalid backup file")
    if not source_path.is_file():
        raise ApiError(404, "NOT_FOUND", "Backup file not found")
    pre_restore = database.backup_database(
        ctx.conn, _db_path(), _backup_dir()
    )
    source = sqlite3.connect(str(source_path))
    try:
        integrity = source.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            raise ApiError(400, "INVALID_BACKUP",
                           f"Backup integrity check failed: {integrity}")
        source.backup(ctx.conn)
        database.apply_migrations(ctx.conn)
        workspaces.ensure_default_workspace(ctx.conn)
    except sqlite3.Error as exc:
        raise ApiError(500, "RESTORE_FAILED", f"Could not restore backup: {exc}") from exc
    finally:
        source.close()
    return {
        "ok": True,
        "restored": filename,
        "pre_restore_backup": pre_restore.name,
        "schema_version": database.current_version(ctx.conn),
    }


def get_logs(ctx: RequestContext) -> dict:
    resolve_workspace(ctx)
    try:
        limit = max(20, min(int(ctx.query_one("limit", "200")), 1000))
    except ValueError:
        limit = 200
    path = Path(config.LOG_DIR) / "leadforge.log"
    if not path.is_absolute():
        path = Path(__file__).resolve().parent.parent / path
    lines: list[str] = []
    if path.is_file():
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()[-limit:]
        except OSError as exc:
            raise ApiError(500, "LOG_READ_FAILED", str(exc)) from exc
    return {"ok": True, "lines": lines, "path": str(path)}


def _web():
    import web_app

    return web_app


def get_legacy_flags(ctx: RequestContext) -> dict:
    resolve_workspace(ctx)
    data = _web().get_flags()
    return {"ok": True, **data}


def save_legacy_flags(ctx: RequestContext) -> dict:
    resolve_workspace(ctx)
    payload = require_object(ctx.body)
    overrides = payload.get("overrides")
    if not isinstance(overrides, dict):
        raise ApiError(400, "INVALID_FIELD", "overrides must be an object",
                       {"field": "overrides"})
    app = _web()
    current = app.load_overrides()
    current.update(overrides)
    app.save_overrides(current)
    app.apply_overrides(current)
    return {"ok": True, "overrides": current}


def reset_legacy_flags(ctx: RequestContext) -> dict:
    resolve_workspace(ctx)
    app = _web()
    path = app.OVERRIDES_FILE
    if path.exists():
        path.unlink()
    app.apply_overrides(app._BASE_DEFAULTS)
    return {"ok": True}


def get_profile(ctx: RequestContext) -> dict:
    resolve_workspace(ctx)
    return {"ok": True, **_web().get_profile()}


def save_profile(ctx: RequestContext) -> dict:
    resolve_workspace(ctx)
    payload = require_object(ctx.body)
    profile = _web().save_profile(payload)
    return {"ok": True, "profile": profile}


def get_legacy_run_status(ctx: RequestContext) -> dict:
    resolve_workspace(ctx)
    app = _web()
    with app._run_lock:
        snapshot = dict(app._run_state)
        snapshot["logs"] = list(app._run_state["logs"])
    return {"ok": True, **snapshot}
