"""Pitch generation, fallback, and persistence tests."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import api.accounts as accounts_api
import api.pitches as pitches_api
import config
import database
import normalization
import pitching
import workspaces
from api.common import RequestContext


VALID_PITCH = {
    "style": "product_offer",
    "subject": "A practical operations dashboard for Acme",
    "email_body": (
        "Hook: Your operations are growing.\n\n"
        "Identified business pain: Manual reporting slows the team.\n\n"
        "Proposed solution: A focused dashboard.\n\n"
        "Value or proof: Start with one useful view and measure.\n\n"
        "Clear call to action: Would a short call help?"
    ),
    "sms": "Hi, would a short call about operations reporting help?",
    "whatsapp": "Hi, I have one idea about your operations reporting.",
    "linkedin": "I would value a short conversation about operations reporting.",
    "evidence_used": ["Hiring operations staff"],
}


class FakePitchClient:
    def __init__(self, *, available=True, payload=None):
        self._available = available
        self.payload = payload or VALID_PITCH

    def available(self):
        return self._available

    def structured(self, *args, **kwargs):
        return SimpleNamespace(data=self.payload)


class PitchingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "pitch.db"
        database.initialize(self.db_path)
        self.conn = database.connect(self.db_path)
        self.workspace_id = workspaces.ensure_default_workspace(self.conn)
        now = normalization.utc_now_iso()
        self.conn.execute(
            "INSERT INTO accounts (id, workspace_id, name, name_norm, category, "
            "location, location_norm, domain, domain_norm, description, confidence, "
            "reasons, stage, first_seen, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("acct-1", self.workspace_id, "Acme Logistics", "acme logistics",
             "logistics", "Nairobi", "nairobi", "acme.co.ke", "acme.co.ke",
             "A growing logistics operator.", 0.5, "[]", "qualified",
             now, now, now),
        )
        self.conn.execute(
            "INSERT INTO products (id, workspace_id, name, name_norm, type, "
            "description, features, pricing, active, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            ("prod-1", self.workspace_id, "Ops Suite", "ops suite", "product",
             "Daily operations visibility.", '["dashboard","alerts"]',
             "From KES 25,000", 1, now, now),
        )
        self.conn.execute(
            "INSERT INTO signals (id, workspace_id, account_id, signal_type, "
            "description, evidence, source_url, observed_at, confidence, "
            "fingerprint, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            ("sig-1", self.workspace_id, "acct-1", "hiring",
             "Hiring operations staff", "Careers page",
             "https://acme.co.ke/careers", now, 0.9,
             "fingerprint-1", now),
        )

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def ctx(self, body=None):
        return RequestContext(
            method="POST",
            path="/api/accounts/acct-1/pitch",
            body=body or {},
            conn=self.conn,
            workspace_id=self.workspace_id,
            path_params={"id": "acct-1"},
        )

    def test_openai_pitch_is_valid_and_uses_five_sections(self):
        account = self.conn.execute(
            "SELECT * FROM accounts WHERE id = 'acct-1'"
        ).fetchone()
        product = self.conn.execute(
            "SELECT * FROM products WHERE id = 'prod-1'"
        ).fetchone()
        signals = self.conn.execute("SELECT * FROM signals").fetchall()
        result = pitching.generate_pitch(
            account=account,
            product=product,
            signals=signals,
            sender={"name": "Alex"},
            style="product_offer",
            settings={"pitch_model": "gpt-4o-mini"},
            client=FakePitchClient(),
        )
        self.assertFalse(result["fallback"])
        self.assertEqual(result["provider"], "openai")
        for marker in pitching.SECTIONS:
            self.assertIn(marker, result["email_body"].casefold())
        self.assertEqual(result["product_id"], "prod-1")

    def test_invalid_openai_pitch_falls_back_to_playbook(self):
        account = self.conn.execute(
            "SELECT * FROM accounts WHERE id = 'acct-1'"
        ).fetchone()
        invalid = {**VALID_PITCH, "email_body": "Hook: only one section"}
        result = pitching.generate_pitch(
            account=account,
            product=None,
            signals=[],
            style="custom_build",
            settings={"pitch_model": "gpt-4o-mini"},
            client=FakePitchClient(payload=invalid),
        )
        self.assertTrue(result["fallback"])
        self.assertEqual(result["provider"], "fallback")
        for marker in pitching.SECTIONS:
            self.assertIn(marker, result["email_body"].casefold())
        self.assertTrue(result["errors"])
        self.assertEqual(result["style"], "custom_build")

    def test_api_generate_persists_and_lists_pitch(self):
        with mock.patch.dict(
            os.environ, {"OPENAI_API_KEY": "", "OPENCODE_API_KEY": ""}
        ), mock.patch.object(config, "OPENAI_API_KEY", None), \
                mock.patch.object(config, "OPENCODE_API_KEY", None):
            status, response = pitches_api.generate(self.ctx())
            self.assertEqual(status, 201)
            pitch = response["pitch"]
            self.assertTrue(pitch["fallback"])
            self.assertTrue(pitch["draft_only"] if "draft_only" in pitch else True)
            self.assertTrue(pitch["subject"])
            self.assertTrue(pitch["sms"])

            # Regenerating replaces the active draft rather than appending a
            # second card and a second activity row.
            status, response = pitches_api.generate(self.ctx({"style": "custom_build"}))
        self.assertEqual(status, 201)
        regenerated = response["pitch"]
        self.assertEqual(regenerated["id"], pitch["id"])
        self.assertEqual(regenerated["style"], "custom_build")
        listed = pitches_api.list_pitches(
            RequestContext(
                method="GET", path="/api/accounts/acct-1/pitches",
                conn=self.conn, workspace_id=self.workspace_id,
                path_params={"id": "acct-1"},
            )
        )
        self.assertEqual(len(listed["pitches"]), 1)
        self.assertEqual(listed["pitches"][0]["id"], pitch["id"])
        self.assertEqual(listed["pitches"][0]["style"], "custom_build")

        detail = accounts_api.get_account(
            RequestContext(
                method="GET", path="/api/accounts/acct-1",
                conn=self.conn, workspace_id=self.workspace_id,
                path_params={"id": "acct-1"},
            )
        )
        self.assertEqual(len(detail["pitches"]), 1)
        self.assertEqual(detail["pitches"][0]["style"], "custom_build")
        self.assertEqual(detail["pitches"][0]["id"], pitch["id"])

    def test_dedupe_pitch_drafts_keeps_newest(self):
        first = database.record_activity(
            self.conn, self.workspace_id, "pitch_draft",
            account_id="acct-1", subject="First draft", body="First",
            metadata={"subject": "First draft"},
        )
        second = database.record_activity(
            self.conn, self.workspace_id, "pitch_draft",
            account_id="acct-1", subject="Second draft", body="Second",
            metadata={"subject": "Second draft"},
        )
        self.conn.execute(
            "UPDATE activities SET created_at = ? WHERE id = ?",
            ("2026-01-01T00:00:00Z", first),
        )
        self.conn.execute(
            "UPDATE activities SET created_at = ? WHERE id = ?",
            ("2026-01-02T00:00:00Z", second),
        )
        self.assertEqual(pitching.dedupe_pitch_drafts(self.conn), 1)
        rows = self.conn.execute(
            "SELECT id, subject FROM activities WHERE type = 'pitch_draft' "
            "AND account_id = 'acct-1'"
        ).fetchall()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["id"], second)
        self.assertEqual(rows[0]["subject"], "Second draft")

    def test_pitch_requires_owned_account(self):
        other = "ws-other"
        now = normalization.utc_now_iso()
        self.conn.execute(
            "INSERT INTO workspaces (id, name, slug, created_at, updated_at) "
            "VALUES (?,?,?,?,?)",
            (other, "Other", "other-pitch", now, now),
        )
        ctx = self.ctx()
        ctx.headers = {"x-workspace-id": other}
        ctx.workspace_id = other
        with self.assertRaises(Exception) as raised:
            pitches_api.generate(ctx)
        self.assertEqual(getattr(raised.exception, "status", None), 404)


if __name__ == "__main__":
    unittest.main()
