"""SQLite connection, migration, backup, and transaction helpers."""
from __future__ import annotations

import contextlib
import logging
import sqlite3
from datetime import datetime
from pathlib import Path

import config
import migrations
import normalization
import workspaces

log = logging.getLogger("leadforge.database")

BASE_DIR = Path(__file__).resolve().parent


def resolve_db_path(db_path: str | Path | None = None) -> Path:
    path = Path(db_path or config.DB_PATH)
    if not path.is_absolute():
        path = BASE_DIR / path
    return path


def connect(db_path: str | Path | None = None) -> sqlite3.Connection:
    path = resolve_db_path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=10, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


@contextlib.contextmanager
def transaction(conn: sqlite3.Connection):
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")


def table_exists(conn: sqlite3.Connection, table: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table,),
    ).fetchone()
    return row is not None


def current_version(conn: sqlite3.Connection) -> int:
    if not table_exists(conn, "schema_migrations"):
        return 0
    row = conn.execute("SELECT COALESCE(MAX(version), 0) FROM schema_migrations").fetchone()
    return int(row[0] or 0)


def _ensure_migration_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version    INTEGER PRIMARY KEY,
            name       TEXT NOT NULL,
            applied_at TEXT NOT NULL
        )
        """
    )


def apply_migrations(conn: sqlite3.Connection) -> int:
    _ensure_migration_table(conn)
    applied = {
        int(row[0])
        for row in conn.execute("SELECT version FROM schema_migrations").fetchall()
    }
    for migration in migrations.MIGRATIONS:
        if migration.version in applied:
            continue
        with transaction(conn):
            migration.apply(conn)
            conn.execute(
                "INSERT INTO schema_migrations (version, name, applied_at) "
                "VALUES (?,?,?)",
                (
                    migration.version,
                    migration.name,
                    normalization.utc_now_iso(),
                ),
            )
        log.info("Applied migration %s (%s)", migration.version, migration.name)
    return current_version(conn)


def backup_database(
    conn: sqlite3.Connection,
    db_path: str | Path | None = None,
    backup_dir: str | Path | None = None,
) -> Path:
    """Create a consistent SQLite backup before a schema migration."""
    source = resolve_db_path(db_path)
    target_dir = Path(backup_dir or config.BACKUP_DIR)
    if not target_dir.is_absolute():
        target_dir = BASE_DIR / target_dir
    target_dir.mkdir(parents=True, exist_ok=True)

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    target = target_dir / f"{source.stem}-{stamp}.db"

    integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
    if integrity != "ok":
        raise RuntimeError(f"Database integrity check failed: {integrity}")

    dest = sqlite3.connect(str(target))
    try:
        conn.backup(dest)
        dest.commit()
    finally:
        dest.close()

    log.info("Database backed up to %s", target)
    return target


def initialize(
    db_path: str | Path | None = None,
    backup_dir: str | Path | None = None,
) -> dict:
    """Create or migrate a LeadForge database.

    Returns a small summary so tests and the server can report exactly what
    happened.  Existing databases are backed up before migration.
    """
    path = resolve_db_path(db_path)
    existed = path.exists() and path.stat().st_size > 0
    conn = connect(path)
    backup_path: Path | None = None
    try:
        version = current_version(conn)
        if existed and version < migrations.LATEST_VERSION:
            backup_path = backup_database(conn, path, backup_dir)
        version = apply_migrations(conn)
        workspaces.ensure_default_workspace(conn)
        return {
            "path": str(path),
            "version": version,
            "existed": existed,
            "backup": str(backup_path) if backup_path else None,
        }
    finally:
        conn.close()


def default_workspace_id(conn: sqlite3.Connection) -> str:
    return workspaces.ensure_default_workspace(conn)


def record_activity(
    conn: sqlite3.Connection,
    workspace_id: str,
    activity_type: str,
    *,
    account_id: str | None = None,
    contact_id: str | None = None,
    campaign_id: str | None = None,
    subject: str = "",
    body: str = "",
    metadata: dict | None = None,
) -> str:
    """Insert an activity row and return its identifier."""
    activity_id = normalization.new_id()
    conn.execute(
        "INSERT INTO activities (id, workspace_id, account_id, contact_id, "
        "campaign_id, type, subject, body, metadata, created_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?)",
        (
            activity_id,
            workspace_id,
            account_id,
            contact_id,
            campaign_id,
            normalization.strip_text(activity_type, 60) or "event",
            normalization.strip_text(subject, 300),
            normalization.strip_text(body, 4000),
            normalization.json_dumps(metadata or {}),
            normalization.utc_now_iso(),
        ),
    )
    return activity_id


def row_to_dict(row: sqlite3.Row | None) -> dict | None:
    return dict(row) if row is not None else None
