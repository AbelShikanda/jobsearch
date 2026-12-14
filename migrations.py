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

LATEST_VERSION = 5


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
    conn.execute("DROP VIEW IF EXISTS leads")
    conn.execute(
        """
        CREATE VIEW leads AS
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


WORKSPACE_V2_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS workspace_documents (
        id                TEXT PRIMARY KEY,
        workspace_id      TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
        filename          TEXT NOT NULL,
        stored_name       TEXT NOT NULL DEFAULT '',
        file_type         TEXT NOT NULL DEFAULT '',
        size_bytes        INTEGER NOT NULL DEFAULT 0,
        storage_path      TEXT NOT NULL DEFAULT '',
        extracted_text    TEXT NOT NULL DEFAULT '',
        summary           TEXT NOT NULL DEFAULT '',
        category          TEXT NOT NULL DEFAULT 'other',
        processing_status TEXT NOT NULL DEFAULT 'pending'
                          CHECK (processing_status IN ('pending', 'processing',
                                                       'processed', 'failed')),
        error             TEXT NOT NULL DEFAULT '',
        metadata          TEXT NOT NULL DEFAULT '{}',
        uploaded_at       TEXT NOT NULL,
        updated_at        TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS knowledge_chunks (
        id                  TEXT PRIMARY KEY,
        workspace_id        TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
        document_id         TEXT NOT NULL
                            REFERENCES workspace_documents(id) ON DELETE CASCADE,
        chunk_index         INTEGER NOT NULL DEFAULT 0,
        content             TEXT NOT NULL,
        metadata            TEXT NOT NULL DEFAULT '{}',
        embedding_reference TEXT NOT NULL DEFAULT '',
        created_at          TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS skills (
        id            TEXT PRIMARY KEY,
        workspace_id  TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
        name          TEXT NOT NULL,
        name_norm     TEXT NOT NULL DEFAULT '',
        category      TEXT NOT NULL DEFAULT '',
        description   TEXT NOT NULL DEFAULT '',
        proficiency   TEXT NOT NULL DEFAULT 'intermediate',
        experience    TEXT NOT NULL DEFAULT '',
        capabilities  TEXT NOT NULL DEFAULT '[]',
        project_refs  TEXT NOT NULL DEFAULT '[]',
        document_ids  TEXT NOT NULL DEFAULT '[]',
        product_ids   TEXT NOT NULL DEFAULT '[]',
        active        INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
        created_at    TEXT NOT NULL,
        updated_at    TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS research_jobs (
        id            TEXT PRIMARY KEY,
        workspace_id  TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
        campaign_id   TEXT REFERENCES campaigns(id) ON DELETE SET NULL,
        icp_id        TEXT REFERENCES icps(id) ON DELETE SET NULL,
        name          TEXT NOT NULL DEFAULT '',
        status        TEXT NOT NULL DEFAULT 'queued'
                      CHECK (status IN ('queued', 'running', 'paused', 'completed',
                                        'failed', 'cancelled')),
        provider      TEXT NOT NULL DEFAULT '',
        query         TEXT NOT NULL DEFAULT '',
        config        TEXT NOT NULL DEFAULT '{}',
        progress      INTEGER NOT NULL DEFAULT 0 CHECK (progress BETWEEN 0 AND 100),
        stage         TEXT NOT NULL DEFAULT 'queued',
        stage_label   TEXT NOT NULL DEFAULT '',
        total_found   INTEGER NOT NULL DEFAULT 0,
        created_count INTEGER NOT NULL DEFAULT 0,
        duplicate_count INTEGER NOT NULL DEFAULT 0,
        error         TEXT NOT NULL DEFAULT '',
        started_at    TEXT,
        completed_at  TEXT,
        created_at    TEXT NOT NULL,
        updated_at    TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS research_sources (
        id                TEXT PRIMARY KEY,
        research_job_id   TEXT NOT NULL
                          REFERENCES research_jobs(id) ON DELETE CASCADE,
        workspace_id      TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
        url               TEXT NOT NULL DEFAULT '',
        title             TEXT NOT NULL DEFAULT '',
        source_type       TEXT NOT NULL DEFAULT 'other',
        extracted_content TEXT NOT NULL DEFAULT '',
        observed_at       TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS review_queue (
        id                  TEXT PRIMARY KEY,
        workspace_id        TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
        research_job_id     TEXT REFERENCES research_jobs(id) ON DELETE SET NULL,
        campaign_id         TEXT REFERENCES campaigns(id) ON DELETE SET NULL,
        candidate_data      TEXT NOT NULL DEFAULT '{}',
        extracted_data      TEXT NOT NULL DEFAULT '{}',
        confidence          REAL NOT NULL DEFAULT 0.0
                            CHECK (confidence BETWEEN 0 AND 1),
        fit_score           INTEGER NOT NULL DEFAULT 0
                            CHECK (fit_score BETWEEN 0 AND 100),
        intent_score        INTEGER NOT NULL DEFAULT 0
                            CHECK (intent_score BETWEEN 0 AND 100),
        lead_score          INTEGER NOT NULL DEFAULT 0
                            CHECK (lead_score BETWEEN 0 AND 100),
        status              TEXT NOT NULL DEFAULT 'pending'
                            CHECK (status IN ('pending', 'accepted', 'rejected',
                                              'duplicate', 'more_research')),
        matched_skills      TEXT NOT NULL DEFAULT '[]',
        matched_products    TEXT NOT NULL DEFAULT '[]',
        matched_documents   TEXT NOT NULL DEFAULT '[]',
        reasons             TEXT NOT NULL DEFAULT '[]',
        evidence            TEXT NOT NULL DEFAULT '[]',
        rejection_reason    TEXT NOT NULL DEFAULT '',
        reviewed_at         TEXT,
        promoted_account_id TEXT REFERENCES accounts(id) ON DELETE SET NULL,
        created_at          TEXT NOT NULL,
        updated_at          TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS saved_views (
        id          TEXT PRIMARY KEY,
        workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
        name        TEXT NOT NULL,
        entity_type TEXT NOT NULL DEFAULT 'accounts',
        filters     TEXT NOT NULL DEFAULT '{}',
        sort_config TEXT NOT NULL DEFAULT '{}',
        created_at  TEXT NOT NULL,
        updated_at  TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS notifications (
        id           TEXT PRIMARY KEY,
        workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
        type         TEXT NOT NULL DEFAULT 'info',
        title        TEXT NOT NULL DEFAULT '',
        body         TEXT NOT NULL DEFAULT '',
        link         TEXT NOT NULL DEFAULT '',
        read_at      TEXT,
        created_at   TEXT NOT NULL
    )
    """,
)

WORKSPACE_V2_INDEXES = (
    "CREATE INDEX IF NOT EXISTS idx_documents_workspace "
    "ON workspace_documents(workspace_id, uploaded_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_documents_status "
    "ON workspace_documents(workspace_id, processing_status)",
    "CREATE INDEX IF NOT EXISTS idx_chunks_document "
    "ON knowledge_chunks(document_id, chunk_index)",
    "CREATE INDEX IF NOT EXISTS idx_chunks_workspace "
    "ON knowledge_chunks(workspace_id)",
    "CREATE INDEX IF NOT EXISTS idx_skills_workspace "
    "ON skills(workspace_id, active)",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_skills_workspace_name "
    "ON skills(workspace_id, name_norm) WHERE name_norm <> ''",
    "CREATE INDEX IF NOT EXISTS idx_research_jobs_workspace "
    "ON research_jobs(workspace_id, created_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_research_jobs_campaign "
    "ON research_jobs(campaign_id)",
    "CREATE INDEX IF NOT EXISTS idx_research_jobs_status "
    "ON research_jobs(workspace_id, status)",
    "CREATE INDEX IF NOT EXISTS idx_research_sources_job "
    "ON research_sources(research_job_id)",
    "CREATE INDEX IF NOT EXISTS idx_review_workspace_status "
    "ON review_queue(workspace_id, status, created_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_review_job ON review_queue(research_job_id)",
    "CREATE INDEX IF NOT EXISTS idx_saved_views_workspace "
    "ON saved_views(workspace_id, entity_type)",
    "CREATE INDEX IF NOT EXISTS idx_notifications_workspace "
    "ON notifications(workspace_id, created_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_notifications_unread "
    "ON notifications(workspace_id, read_at)",
    "CREATE INDEX IF NOT EXISTS idx_accounts_workspace_category "
    "ON accounts(workspace_id, category)",
    "CREATE INDEX IF NOT EXISTS idx_accounts_workspace_location "
    "ON accounts(workspace_id, location_norm)",
    "CREATE INDEX IF NOT EXISTS idx_accounts_workspace_created "
    "ON accounts(workspace_id, created_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_accounts_workspace_qualification "
    "ON accounts(workspace_id, qualification_status)",
    "CREATE INDEX IF NOT EXISTS idx_activities_workspace_type_created "
    "ON activities(workspace_id, type, created_at DESC)",
)


def apply_workspace_v2(conn: sqlite3.Connection) -> None:
    """Add multi-workspace, knowledge, intelligence, and review structures.

    All statements are additive: existing accounts, contacts, campaigns, and
    legacy job evidence remain untouched.  Columns are added only when they are
    missing so an interrupted migration can be resumed safely.
    """
    for statement in WORKSPACE_V2_STATEMENTS:
        conn.execute(statement)

    # Workspace identity and sender defaults.
    _add_column_if_missing(conn, "workspaces", "description", "TEXT NOT NULL DEFAULT ''")
    _add_column_if_missing(conn, "workspaces", "icon", "TEXT NOT NULL DEFAULT 'briefcase'")
    _add_column_if_missing(conn, "workspaces", "color", "TEXT NOT NULL DEFAULT 'amber'")
    _add_column_if_missing(conn, "workspaces", "sender_name", "TEXT NOT NULL DEFAULT ''")
    _add_column_if_missing(conn, "workspaces", "sender_email", "TEXT NOT NULL DEFAULT ''")
    _add_column_if_missing(conn, "workspaces", "default_location", "TEXT NOT NULL DEFAULT ''")
    _add_column_if_missing(conn, "workspaces", "is_default", "INTEGER NOT NULL DEFAULT 0")
    _add_column_if_missing(conn, "workspaces", "archived_at", "TEXT")

    # Richer product/service records.
    _add_column_if_missing(conn, "products", "benefits", "TEXT NOT NULL DEFAULT '[]'")
    _add_column_if_missing(conn, "products", "target_customers", "TEXT NOT NULL DEFAULT ''")
    _add_column_if_missing(conn, "products", "industry_relevance", "TEXT NOT NULL DEFAULT '[]'")
    _add_column_if_missing(conn, "products", "skill_ids", "TEXT NOT NULL DEFAULT '[]'")
    _add_column_if_missing(conn, "products", "document_ids", "TEXT NOT NULL DEFAULT '[]'")
    _add_column_if_missing(conn, "products", "pitch", "TEXT NOT NULL DEFAULT ''")

    # Review/qualification state on the account without changing its stage.
    _add_column_if_missing(conn, "accounts", "qualification_status",
                           "TEXT NOT NULL DEFAULT 'unreviewed'")
    _add_column_if_missing(conn, "accounts", "notes", "TEXT NOT NULL DEFAULT ''")
    _add_column_if_missing(conn, "accounts", "archived_at", "TEXT")

    # Campaign discovery configuration/progress summary (JSON).
    _add_column_if_missing(conn, "campaigns", "summary", "TEXT NOT NULL DEFAULT '{}'")

    for statement in WORKSPACE_V2_INDEXES:
        conn.execute(statement)

    now = normalization.utc_now_iso()
    conn.execute(
        "UPDATE workspaces SET is_default = 1 WHERE slug = ? AND is_default = 0",
        (workspaces.DEFAULT_WORKSPACE_SLUG,),
    )
    conn.execute(
        "UPDATE workspaces SET updated_at = ? WHERE updated_at = '' OR updated_at IS NULL",
        (now,),
    )


def _campaign_name_base(name: str) -> str:
    """Strip a trailing numeric suffix such as `` (2)`` for dedupe."""
    text = normalization.strip_text(name, 160)
    if text.endswith(")") and " (" in text:
        head, _, tail = text.rpartition(" (")
        if tail[:-1].isdigit() and tail[:-1]:
            text = head
    return text or "Untitled campaign"


def apply_campaign_name_identity(conn: sqlite3.Connection) -> None:
    """Make campaign titles unique per workspace, case-insensitively.

    Existing duplicate titles are preserved as distinct records but renamed
    with a numeric suffix, so the user can identify and delete/rename them.
    """
    _add_column_if_missing(
        conn, "campaigns", "name_norm", "TEXT NOT NULL DEFAULT ''"
    )
    rows = conn.execute(
        "SELECT id, workspace_id, name FROM campaigns "
        "ORDER BY workspace_id, created_at, id"
    ).fetchall()
    used: set[tuple[str, str]] = set()
    for row in rows:
        workspace_id = row["workspace_id"]
        display = normalization.strip_text(row["name"], 160) or "Untitled campaign"
        name_norm = normalization.normalize_name(display)
        if not name_norm:
            name_norm = normalization.slugify(display, "campaign")
        if (workspace_id, name_norm) in used:
            base = _campaign_name_base(display)
            index = 2
            while True:
                candidate = f"{base} ({index})"
                candidate_norm = normalization.normalize_name(candidate)
                if not candidate_norm:
                    candidate_norm = normalization.slugify(candidate, "campaign")
                if (workspace_id, candidate_norm) not in used:
                    display = candidate
                    name_norm = candidate_norm
                    break
                index += 1
            conn.execute(
                "UPDATE campaigns SET name = ?, name_norm = ?, updated_at = ? "
                "WHERE id = ?",
                (display, name_norm, normalization.utc_now_iso(), row["id"]),
            )
        else:
            conn.execute(
                "UPDATE campaigns SET name_norm = ? WHERE id = ?",
                (name_norm, row["id"]),
            )
        used.add((workspace_id, name_norm))
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_campaigns_workspace_name "
        "ON campaigns(workspace_id, name_norm) WHERE name_norm <> ''"
    )


MIGRATIONS: tuple[Migration, ...] = (
    Migration(version=1, name="foundation", apply=apply_foundation),
    Migration(
        version=2,
        name="legacy_jobs_compat",
        apply=apply_legacy_jobs_compat,
    ),
    Migration(version=3, name="leads_view", apply=apply_leads_view),
    Migration(version=4, name="workspace_v2", apply=apply_workspace_v2),
    Migration(
        version=5,
        name="campaign_name_identity",
        apply=apply_campaign_name_identity,
    ),
)
