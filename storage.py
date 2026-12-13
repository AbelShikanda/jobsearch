# storage.py
"""Legacy job storage facade.

The application schema is now managed by :mod:`database` and
:mod:`migrations`.  The functions here remain for the legacy job-search
pipeline and its endpoints.
"""
from __future__ import annotations

import sqlite3

import database
import workspaces
from models import Job


def _connect() -> sqlite3.Connection:
    return database.connect()


def init_db() -> None:
    """Create or migrate the database and seed the default workspace."""
    database.initialize()


def load_seen_fingerprints() -> set[str]:
    con = _connect()
    try:
        rows = con.execute("SELECT fingerprint FROM jobs").fetchall()
        return {r[0] for r in rows}
    finally:
        con.close()


def save_jobs(jobs: list[Job]) -> None:
    if not jobs:
        return
    con = _connect()
    try:
        # A legacy pipeline run may start before the web server has touched the
        # database.  Ensure the schema exists before inserting.
        database.apply_migrations(con)
        workspace_id = workspaces.ensure_default_workspace(con)
        con.executemany(
            """
            INSERT OR IGNORE INTO jobs
            (fingerprint, title, company, location, url, source, description,
             salary, posted_at, apply_url, email, score, reasons,
             bi_recommendation, user_action, fetched_at, workspace_id)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            [
                (
                    j.fingerprint,
                    j.title,
                    j.company,
                    j.location,
                    j.url,
                    j.source,
                    j.description,
                    j.salary,
                    j.posted_at,
                    j.apply_url,
                    j.email,
                    j.score,
                    "; ".join(j.reasons),
                    getattr(j, "bi_recommendation", ""),
                    None,
                    j.fetched_at,
                    workspace_id,
                )
                for j in jobs
            ],
        )
    finally:
        con.close()


def set_user_action(fingerprint: str, action: str | None) -> None:
    con = _connect()
    try:
        con.execute(
            "UPDATE jobs SET user_action = ? WHERE fingerprint = ?",
            (action, fingerprint),
        )
    finally:
        con.close()


def get_feedback_rows() -> list[dict]:
    con = _connect()
    try:
        cur = con.execute(
            "SELECT description, title, user_action FROM jobs "
            "WHERE user_action IS NOT NULL"
        )
        return [
            {"description": r[0], "title": r[1], "user_action": r[2]}
            for r in cur.fetchall()
        ]
    finally:
        con.close()
