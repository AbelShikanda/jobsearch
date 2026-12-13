"""Versioned SQLite schema migrations for LeadForge.

Migration 1 is additive: it creates the new LeadForge tables and adds two
nullable columns to the legacy ``jobs`` table.  Existing job rows are linked to
accounts as evidence, but no job row is deleted or rewritten destructively.
Migration 2 preserves the very old ``letter`` -> ``bi_recommendation`` upgrade
and recreates the legacy job indexes. Migration 3 exposes the account record as
a read-only ``leads`` view so the lead has a stable query surface without a
duplicate score table.
"""
from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from typing import Callable

import normalization
import workspaces

log = logging.getLogger("leadforge.migrations")

LATEST_VERSION = 3


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    apply: Callable[[sqlite3.Connection], None]


FOUNDATION_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS workspaces (
        id          TEXT PRIMARY KEY,
        name        TEXT NOT NULL,
        slug        TEXT NOT NULL UNIQUE,
        owner_name  TEXT NOT NULL DEFAULT '',
        owner_email TEXT NOT NULL DEFAULT '',
        currency    TEXT NOT NULL DEFAULT 'KES',
        timezone    TEXT NOT NULL DEFAULT 'Africa/Nairobi',
        created_at  TEXT NOT NULL,
        updated_at  TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS products (
        id          TEXT PRIMARY KEY,
        workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
        name        TEXT NOT NULL,
        name_norm   TEXT NOT NULL DEFAULT '',
        type        TEXT NOT NULL DEFAULT 'service'
                    CHECK (type IN ('product', 'service', 'skill')),
        description TEXT NOT NULL DEFAULT '',
        features    TEXT NOT NULL DEFAULT '[]',
        pricing     TEXT NOT NULL DEFAULT '',
        active      INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
        created_at  TEXT NOT NULL,
        updated_at  TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS icps (
        id                      TEXT PRIMARY KEY,
        workspace_id            TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
        name                    TEXT NOT NULL,
        name_norm               TEXT NOT NULL DEFAULT '',
        categories              TEXT NOT NULL DEFAULT '[]',
        locations               TEXT NOT NULL DEFAULT '[]',
        signals                 TEXT NOT NULL DEFAULT '[]',
        disqualifiers           TEXT NOT NULL DEFAULT '[]',
        qualification_threshold INTEGER NOT NULL DEFAULT 45
                                CHECK (qualification_threshold BETWEEN 0 AND 100),
        is_default              INTEGER NOT NULL DEFAULT 0 CHECK (is_default IN (0, 1)),
        created_at              TEXT NOT NULL,
        updated_at              TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS campaigns (
        id           TEXT PRIMARY KEY,
        workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
        icp_id       TEXT REFERENCES icps(id) ON DELETE SET NULL,
        name         TEXT NOT NULL,
        status       TEXT NOT NULL DEFAULT 'draft'
                     CHECK (status IN ('draft', 'running', 'paused', 'completed',
                                       'failed', 'cancelled')),
        target_count INTEGER NOT NULL DEFAULT 0 CHECK (target_count >= 0),
        providers    TEXT NOT NULL DEFAULT '[]',
        config       TEXT NOT NULL DEFAULT '{}',
        started_at   TEXT,
        finished_at  TEXT,
        error        TEXT NOT NULL DEFAULT '',
        created_at   TEXT NOT NULL,
        updated_at   TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS accounts (
        id             TEXT PRIMARY KEY,
        workspace_id   TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
        name           TEXT NOT NULL,
        name_norm      TEXT NOT NULL DEFAULT '',
        domain         TEXT NOT NULL DEFAULT '',
        domain_norm    TEXT NOT NULL DEFAULT '',
        category       TEXT NOT NULL DEFAULT '',
        location       TEXT NOT NULL DEFAULT '',
        location_norm  TEXT NOT NULL DEFAULT '',
        description    TEXT NOT NULL DEFAULT '',
        source         TEXT NOT NULL DEFAULT '',
        source_url     TEXT NOT NULL DEFAULT '',
        confidence     REAL NOT NULL DEFAULT 0.0 CHECK (confidence BETWEEN 0 AND 1),
        fit_score      INTEGER NOT NULL DEFAULT 0 CHECK (fit_score BETWEEN 0 AND 100),
        intent_score   INTEGER NOT NULL DEFAULT 0 CHECK (intent_score BETWEEN 0 AND 100),
        lead_score     INTEGER NOT NULL DEFAULT 0 CHECK (lead_score BETWEEN 0 AND 100),
        reasons        TEXT NOT NULL DEFAULT '[]',
        stage          TEXT NOT NULL DEFAULT 'discovered'
                       CHECK (stage IN ('discovered', 'qualified', 'contacted',
                                       'replied', 'meeting', 'won', 'lost')),
        first_seen     TEXT NOT NULL,
        last_touch     TEXT,
        next_follow_up TEXT,
        created_at     TEXT NOT NULL,
        updated_at     TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS campaign_accounts (
        campaign_id TEXT NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
        account_id  TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
        added_at    TEXT NOT NULL,
        PRIMARY KEY (campaign_id, account_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS contacts (
        id           TEXT PRIMARY KEY,
        workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
        account_id   TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
        name         TEXT NOT NULL DEFAULT '',
        role         TEXT NOT NULL DEFAULT '',
        email        TEXT NOT NULL DEFAULT '',
        email_norm   TEXT NOT NULL DEFAULT '',
        email_status TEXT NOT NULL DEFAULT 'unknown'
                     CHECK (email_status IN ('verified', 'inferred', 'unverified',
                                             'invalid', 'unknown')),
        phone        TEXT NOT NULL DEFAULT '',
        whatsapp     TEXT NOT NULL DEFAULT '',
        linkedin_url TEXT NOT NULL DEFAULT '',
        source       TEXT NOT NULL DEFAULT '',
        confidence   REAL NOT NULL DEFAULT 0.0 CHECK (confidence BETWEEN 0 AND 1),
        is_primary   INTEGER NOT NULL DEFAULT 0 CHECK (is_primary IN (0, 1)),
        created_at   TEXT NOT NULL,
        updated_at   TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS signals (
        id           TEXT PRIMARY KEY,
        workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
        account_id   TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
        signal_type  TEXT NOT NULL DEFAULT 'other',
        description  TEXT NOT NULL DEFAULT '',
        evidence     TEXT NOT NULL DEFAULT '',
        source_url   TEXT NOT NULL DEFAULT '',
        observed_at  TEXT NOT NULL,
        confidence   REAL NOT NULL DEFAULT 0.0 CHECK (confidence BETWEEN 0 AND 1),
        fingerprint  TEXT NOT NULL,
        created_at   TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS activities (
        id           TEXT PRIMARY KEY,
        workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
        account_id   TEXT REFERENCES accounts(id) ON DELETE CASCADE,
        contact_id   TEXT REFERENCES contacts(id) ON DELETE SET NULL,
        campaign_id  TEXT REFERENCES campaigns(id) ON DELETE SET NULL,
        type         TEXT NOT NULL,
        subject      TEXT NOT NULL DEFAULT '',
        body         TEXT NOT NULL DEFAULT '',
        metadata     TEXT NOT NULL DEFAULT '{}',
        created_at   TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS suppressions (
        id          TEXT PRIMARY KEY,
        workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
        email_norm  TEXT NOT NULL DEFAULT '',
        domain_norm TEXT NOT NULL DEFAULT '',
        reason      TEXT NOT NULL DEFAULT '',
        created_at  TEXT NOT NULL,
        CHECK (email_norm <> '' OR domain_norm <> '')
    )
    """,
)

FOUNDATION_INDEXES = (
    "CREATE INDEX IF NOT EXISTS idx_accounts_workspace_stage "
    "ON accounts(workspace_id, stage)",
    "CREATE INDEX IF NOT EXISTS idx_accounts_workspace_score "
    "ON accounts(workspace_id, lead_score DESC)",
    "CREATE INDEX IF NOT EXISTS idx_accounts_workspace_domain "
    "ON accounts(workspace_id, domain_norm)",
    "CREATE INDEX IF NOT EXISTS idx_accounts_workspace_name "
    "ON accounts(workspace_id, name_norm, location_norm)",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_accounts_domain "
    "ON accounts(workspace_id, domain_norm) WHERE domain_norm <> ''",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_accounts_name_location "
    "ON accounts(workspace_id, name_norm, location_norm) WHERE domain_norm = ''",
    "CREATE INDEX IF NOT EXISTS idx_contacts_account ON contacts(account_id)",
    "CREATE INDEX IF NOT EXISTS idx_contacts_workspace_email "
    "ON contacts(workspace_id, email_norm)",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_contacts_account_email "
    "ON contacts(workspace_id, account_id, email_norm) WHERE email_norm <> ''",
    "CREATE INDEX IF NOT EXISTS idx_signals_account ON signals(account_id)",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_signals_evidence "
    "ON signals(workspace_id, account_id, fingerprint)",
    "CREATE INDEX IF NOT EXISTS idx_activities_account_created "
    "ON activities(account_id, created_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_activities_workspace_created "
    "ON activities(workspace_id, created_at DESC)",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_suppressions_email "
    "ON suppressions(workspace_id, email_norm) WHERE email_norm <> ''",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_suppressions_domain "
    "ON suppressions(workspace_id, domain_norm) WHERE domain_norm <> ''",
    "CREATE INDEX IF NOT EXISTS idx_jobs_workspace ON jobs(workspace_id)",
    "CREATE INDEX IF NOT EXISTS idx_jobs_account ON jobs(account_id)",
    "CREATE INDEX IF NOT EXISTS idx_products_workspace ON products(workspace_id, active)",
    "CREATE INDEX IF NOT EXISTS idx_icps_workspace ON icps(workspace_id)",
    "CREATE INDEX IF NOT EXISTS idx_campaigns_workspace_status "
    "ON campaigns(workspace_id, status)",
)


def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table,),
    ).fetchone()
    return row is not None


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def _add_column_if_missing(
    conn: sqlite3.Connection, table: str, column: str, definition: str
) -> None:
    if column not in _columns(conn, table):
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def _legacy_category(description: str) -> tuple[str, str]:
    text = normalization.strip_text(description)
    if text.startswith("Category:"):
        head, _, rest = text.partition("|")
        return head.replace("Category:", "").strip(), rest.strip()
    return "", text


def _find_account(
    conn: sqlite3.Connection,
    workspace_id: str,
    domain_norm: str,
    name_norm: str,
    location_norm: str,
) -> sqlite3.Row | None:
    if domain_norm:
        return conn.execute(
            "SELECT id, category, location, description, source_url "
            "FROM accounts WHERE workspace_id = ? AND domain_norm = ?",
            (workspace_id, domain_norm),
        ).fetchone()
    return conn.execute(
        "SELECT id, category, location, description, source_url "
        "FROM accounts WHERE workspace_id = ? AND domain_norm = '' "
        "AND name_norm = ? AND location_norm = ?",
        (workspace_id, name_norm, location_norm),
    ).fetchone()


def _backfill_legacy_jobs(conn: sqlite3.Connection) -> None:
    """Link legacy job rows to accounts without deleting any job data."""
    if not _table_exists(conn, "jobs"):
        return

    workspace_id = workspaces.ensure_default_workspace(conn)
    now = normalization.utc_now_iso()
    rows = conn.execute(
        "SELECT fingerprint, title, company, location, url, description, "
        "score, fetched_at, source FROM jobs ORDER BY fetched_at ASC"
    ).fetchall()

    created = 0
    linked = 0
    skipped = 0

    for row in rows:
        company = normalization.strip_text(row["company"])
        if not company:
            conn.execute(
                "UPDATE jobs SET workspace_id = ? WHERE fingerprint = ?",
                (workspace_id, row["fingerprint"]),
            )
            skipped += 1
            continue

        domain = normalization.normalize_domain(row["url"] or "")
        name_norm = normalization.normalize_name(company)
        location = normalization.strip_text(row["location"])
        location_norm = normalization.normalize_location(location)
        category, snippet = _legacy_category(row["description"] or "")
        score = normalization.clamp(row["score"] or 0)
        first_seen = row["fetched_at"] or now

        existing = _find_account(
            conn, workspace_id, domain, name_norm, location_norm
        )
        if existing:
            account_id = existing["id"]
            # Fill in blanks without overwriting richer data.
            updates: list[str] = []
            values: list = []
            if not existing["category"] and category:
                updates.append("category = ?")
                values.append(category)
            if not existing["location"] and location:
                updates.append("location = ?")
                updates.append("location_norm = ?")
                values.extend([location, location_norm])
            if not existing["description"] and snippet:
                updates.append("description = ?")
                values.append(snippet[:900])
            if not existing["source_url"] and row["url"]:
                updates.append("source_url = ?")
                values.append(row["url"])
            if updates:
                updates.append("updated_at = ?")
                values.append(now)
                values.append(account_id)
                conn.execute(
                    f"UPDATE accounts SET {', '.join(updates)} WHERE id = ?",
                    values,
                )
        else:
            account_id = normalization.new_id()
            reasons = [
                "Imported from legacy jobs table",
                f"Legacy score: {score}",
            ]
            conn.execute(
                "INSERT INTO accounts ("
                "id, workspace_id, name, name_norm, domain, domain_norm, "
                "category, location, location_norm, description, source, "
                "source_url, confidence, fit_score, intent_score, lead_score, "
                "reasons, stage, first_seen, created_at, updated_at"
                ") VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    account_id,
                    workspace_id,
                    company,
                    name_norm,
                    domain,
                    domain,
                    category,
                    location,
                    location_norm,
                    snippet[:900],
                    "legacy_jobs",
                    row["url"] or "",
                    0.5,
                    score,
                    0,
                    score,
                    normalization.json_dumps(reasons),
                    "discovered",
                    first_seen,
                    now,
                    now,
                ),
            )
            created += 1

        conn.execute(
            "UPDATE jobs SET workspace_id = ?, account_id = ? "
            "WHERE fingerprint = ?",
            (workspace_id, account_id, row["fingerprint"]),
        )
        linked += 1

    log.info(
        "Legacy backfill: %s accounts created, %s jobs linked, %s jobs skipped",
        created,
        linked,
        skipped,
    )


def apply_foundation(conn: sqlite3.Connection) -> None:
    for statement in FOUNDATION_STATEMENTS:
        conn.execute(statement)

    # The jobs table is part of the legacy database.  If this is a brand-new
    # database, create it so the rest of the application has a stable target.
    if not _table_exists(conn, "jobs"):
        conn.execute(
            """
            CREATE TABLE jobs (
                fingerprint        TEXT PRIMARY KEY,
                title              TEXT,
                company            TEXT,
                location           TEXT,
                url                TEXT,
                source             TEXT,
                description        TEXT,
                salary             TEXT,
                posted_at          TEXT,
                apply_url          TEXT,
                email              TEXT,
                score              INTEGER,
                reasons            TEXT,
                bi_recommendation  TEXT,
                user_action        TEXT,
                fetched_at         TEXT
            )
            """
        )

    _add_column_if_missing(conn, "jobs", "workspace_id", "TEXT")
    _add_column_if_missing(conn, "jobs", "account_id", "TEXT")

    for statement in FOUNDATION_INDEXES:
        conn.execute(statement)

    _backfill_legacy_jobs(conn)


def apply_legacy_jobs_compat(conn: sqlite3.Connection) -> None:
    """Preserve the old ``letter`` -> ``bi_recommendation`` upgrade.

    Very old databases predate ``bi_recommendation`` and used a ``letter``
    column instead.  The legacy ``storage.init_db`` used to perform this
    copy, so the migration runner must not lose that behavior.  The
    ``letter`` column is intentionally left in place; dropping columns is
    fragile in SQLite.
    """
    if not _table_exists(conn, "jobs"):
        return
    _add_column_if_missing(conn, "jobs", "bi_recommendation", "TEXT")
    if "letter" in _columns(conn, "jobs"):
        conn.execute(
            "UPDATE jobs SET bi_recommendation = letter "
            "WHERE (bi_recommendation IS NULL OR bi_recommendation = '') "
            "AND letter IS NOT NULL AND letter <> ''"
        )
    # Preserve the legacy indexes used by the old dashboard and pipeline.
    conn.execute("CREATE INDEX IF NOT EXISTS idx_fp ON jobs(fingerprint)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_company ON jobs(company)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_location ON jobs(location)")


def apply_leads_view(conn: sqlite3.Connection) -> None:
    """Expose the account record as a read-only lead.

    A business/account is the primary lead in LeadForge; jobs, contacts, and
    signals attach to it.  Keeping the lead as a view avoids a second copy of
    scores and stage that could drift.  Later list screens can query ``leads``
    while all writes continue to go through ``accounts``.
    """
    conn.execute(
        """
        CREATE VIEW IF NOT EXISTS leads AS
        SELECT
            a.id             AS lead_id,
            a.id             AS account_id,
            a.workspace_id   AS workspace_id,
            a.name           AS name,
            a.name_norm      AS name_norm,
            a.domain         AS domain,
            a.domain_norm    AS domain_norm,
            a.category       AS category,
            a.location       AS location,
            a.location_norm  AS location_norm,
            a.description    AS description,
            a.source         AS source,
            a.source_url     AS source_url,
            a.confidence     AS confidence,
            a.fit_score      AS fit_score,
            a.intent_score   AS intent_score,
            a.lead_score     AS lead_score,
            a.reasons        AS reasons,
            a.stage          AS stage,
            a.first_seen     AS first_seen,
            a.last_touch     AS last_touch,
            a.next_follow_up AS next_follow_up,
            a.created_at     AS created_at,
            a.updated_at     AS updated_at
        FROM accounts AS a
        """
    )


MIGRATIONS: tuple[Migration, ...] = (
    Migration(version=1, name="foundation", apply=apply_foundation),
    Migration(
        version=2,
        name="legacy_jobs_compat",
        apply=apply_legacy_jobs_compat,
    ),
    Migration(version=3, name="leads_view", apply=apply_leads_view),
)
