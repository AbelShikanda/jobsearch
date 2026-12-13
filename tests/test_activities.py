"""Pipeline stage, follow-up, note, and suppression-block tests."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import api.activities as activities_api
import database
import enrichment
import normalization
import workspaces
from api.common import ApiError, RequestContext


class ActivityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "activities.db"
        database.initialize(self.db_path)
        self.conn = database.connect(self.db_path)
        self.workspace_id = workspaces.ensure_default_workspace(self.conn)
        now = normalization.utc_now_iso()
        self.conn.execute(
            "INSERT INTO accounts (id, workspace_id, name, name_norm, domain, "
            "domain_norm, reasons, stage, first_seen, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            ("acct-1", self.workspace_id, "Acme", "acme", "acme.co.ke",
             "acme.co.ke", "[]", "discovered", now, now, now),
        )
        self.conn.execute(
            "INSERT INTO contacts (id, workspace_id, account_id, name, email, "
            "email_norm, email_status, is_primary, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            ("contact-1", self.workspace_id, "acct-1", "Jane",
             "jane@acme.co.ke", "jane@acme.co.ke", "verified", 1, now, now),
        )

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def ctx(self, path, body=None, *, workspace_id=None):
        headers = {"x-workspace-id": workspace_id} if workspace_id else {}
        return RequestContext(
            method="POST",
            path=path,
            body=body or {},
            headers=headers,
            conn=self.conn,
            workspace_id=workspace_id or self.workspace_id,
            path_params={"id": "acct-1"},
        )

    def test_stage_update_creates_activity_and_follow_up(self):
        result = activities_api.update_stage(
            self.ctx(
                "/api/accounts/acct-1/stage",
                {"stage": "qualified", "note": "Fits the ICP",
                 "next_follow_up": "2026-12-20"},
            )
        )
        self.assertEqual(result["account"]["stage"], "qualified")
        self.assertEqual(result["account"]["next_follow_up"], "2026-12-20")
        listed = activities_api.list_activities(
            self.ctx("/api/accounts/acct-1/activities")
        )["activities"]
        self.assertEqual(listed[0]["type"], "stage_change")
        self.assertIn("discovered", listed[0]["subject"])
        self.assertEqual(listed[0]["metadata"]["to"], "qualified")

        follow = activities_api.set_follow_up(
            self.ctx("/api/accounts/acct-1/follow-up",
                     {"next_follow_up": "2027-01-05", "note": "After holidays"})
        )
        self.assertEqual(follow["account"]["next_follow_up"], "2027-01-05")

    def test_suppressed_contact_blocks_contacted_stage(self):
        enrichment.add_suppression(
            self.conn, self.workspace_id, email="jane@acme.co.ke",
            reason="opt out",
        )
        with self.assertRaises(ApiError) as raised:
            activities_api.update_stage(
                self.ctx("/api/accounts/acct-1/stage", {"stage": "contacted"})
            )
        self.assertEqual(raised.exception.status, 409)
        self.assertEqual(raised.exception.code, "SUPPRESSED")

        # A non-outreach stage is still allowed.
        result = activities_api.update_stage(
            self.ctx("/api/accounts/acct-1/stage", {"stage": "qualified"})
        )
        self.assertEqual(result["account"]["stage"], "qualified")

    def test_note_and_activity_list(self):
        status, result = activities_api.create_note(
            self.ctx(
                "/api/accounts/acct-1/activities",
                {"type": "note", "subject": "Called the office",
                 "body": "Asked for a follow-up next week."},
            )
        )
        self.assertEqual(status, 201)
        self.assertEqual(result["activity"]["subject"], "Called the office")
        listed = activities_api.list_activities(
            self.ctx("/api/accounts/acct-1/activities")
        )["activities"]
        self.assertEqual(len(listed), 1)
        self.assertEqual(result["activity"]["metadata"], {})

    def test_bad_stage_and_workspace_isolation(self):
        with self.assertRaises(ApiError):
            activities_api.update_stage(
                self.ctx("/api/accounts/acct-1/stage", {"stage": "unknown"})
            )
        other = "ws-other"
        now = normalization.utc_now_iso()
        self.conn.execute(
            "INSERT INTO workspaces (id, name, slug, created_at, updated_at) "
            "VALUES (?,?,?,?,?)",
            (other, "Other", "other-activities", now, now),
        )
        with self.assertRaises(ApiError) as raised:
            activities_api.update_stage(
                self.ctx(
                    "/api/accounts/acct-1/stage",
                    {"stage": "qualified"},
                    workspace_id=other,
                )
            )
        self.assertEqual(raised.exception.status, 404)


if __name__ == "__main__":
    unittest.main()
