"""Deterministic scoring and account API tests."""
from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

import api.accounts as accounts_api
import api.setup as setup
import database
import scoring
import workspaces
from api.common import ApiError, RequestContext


class ScoringTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "scoring.db"
        database.initialize(self.db_path)
        self.conn = database.connect(self.db_path)
        self.workspace_id = workspaces.ensure_default_workspace(self.conn)
        now = datetime.now(timezone.utc).isoformat()
        self.conn.execute(
            "INSERT INTO accounts (id, workspace_id, name, name_norm, category, "
            "location, location_norm, domain, domain_norm, description, confidence, "
            "reasons, stage, first_seen, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                "acct-1", self.workspace_id, "Acme Logistics", "acme logistics",
                "logistics", "Nairobi", "nairobi", "", "", "", 0.0,
                "[]", "discovered", now, now, now,
            ),
        )
        self.conn.execute(
            "INSERT INTO jobs (fingerprint, title, company, source, description, "
            "score, fetched_at, workspace_id, account_id) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            ("job-1", "Ops lead", "Acme Logistics", "test", "warehouse", 50,
             now, self.workspace_id, "acct-1"),
        )
        self.conn.execute(
            "INSERT INTO jobs (fingerprint, title, company, source, description, "
            "score, fetched_at, workspace_id, account_id) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            ("job-2", "Ops manager", "Acme Logistics", "test", "warehouse", 60,
             now, self.workspace_id, "acct-1"),
        )
        _, self.icp = setup.create_icp(
            RequestContext(
                method="POST", path="/api/icps",
                body={
                    "name": "Logistics",
                    "categories": ["logistics"],
                    "locations": ["Nairobi"],
                    "is_default": True,
                },
                conn=self.conn,
                workspace_id=self.workspace_id,
            )
        )

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def test_formula_threshold_and_reasons(self):
        account = self.conn.execute(
            "SELECT * FROM accounts WHERE id = 'acct-1'"
        ).fetchone()
        icp = self.conn.execute(
            "SELECT * FROM icps WHERE id = ?", (self.icp["icp"]["id"],)
        ).fetchone()
        result = scoring.score_account(
            account,
            icp=icp,
            job_count=2,
            job_scores=[50, 60],
            settings={
                "fit_weight": 0.6,
                "intent_weight": 0.4,
                "qualification_threshold": 45,
                "signal_freshness_days": 90,
            },
        )
        # fit: category 40 + location 25 = 65; intent: 2 jobs (30) + best score (12) = 42.
        self.assertEqual(result["fit_score"], 65)
        self.assertEqual(result["intent_score"], 42)
        self.assertEqual(result["lead_score"], round(0.6 * 65 + 0.4 * 42))
        self.assertTrue(result["qualified"])
        self.assertEqual(result["threshold"], 45)
        self.assertIn("Category matches ICP: logistics", result["reasons"])
        self.assertIn("2 linked job records provide buying-intent evidence",
                      result["reasons"])

    def test_icp_threshold_override_and_disqualifier(self):
        icp = {
            "categories": ["logistics"],
            "locations": ["Nairobi"],
            "qualification_threshold": 90,
            "disqualifiers": [],
        }
        result = scoring.score_account(
            {"name": "Acme", "category": "logistics", "location": "Nairobi"},
            icp=icp,
            job_count=0,
            settings={"fit_weight": 0.6, "intent_weight": 0.4,
                      "qualification_threshold": 45, "signal_freshness_days": 90},
        )
        self.assertEqual(result["threshold"], 90)
        self.assertFalse(result["qualified"])

        result = scoring.score_account(
            {"name": "Acme", "category": "logistics", "location": "Nairobi",
             "description": "Micro business"},
            icp={**icp, "qualification_threshold": 0,
                 "disqualifiers": ["micro business"]},
            job_count=2,
            settings={"fit_weight": 0.6, "intent_weight": 0.4,
                      "qualification_threshold": 45, "signal_freshness_days": 90},
        )
        self.assertTrue(result["disqualified"])
        self.assertEqual(result["lead_score"], 0)
        self.assertEqual(result["threshold"], 0)
        self.assertFalse(result["qualified"])

    def test_signal_weight_is_bounded(self):
        now = datetime.now(timezone.utc).isoformat()
        result = scoring.score_account(
            {"name": "Acme"},
            icp=None,
            signals=[{
                "signal_type": "hiring",
                "description": "Opening a new depot",
                "observed_at": now,
                "confidence": 1.0,
            }],
            job_count=0,
            settings={"fit_weight": 0.6, "intent_weight": 0.4,
                      "qualification_threshold": 45, "signal_freshness_days": 90,
                      "signal_weight_hiring": 30},
        )
        self.assertEqual(result["intent_score"], 30)
        self.assertEqual(result["lead_score"], round(0.6 * result["fit_score"] + 0.4 * 30))
        self.assertTrue(any("hiring signal" in reason for reason in result["reasons"]))

    def test_score_persists_and_is_workspace_scoped(self):
        ctx = RequestContext(
            method="POST",
            path="/api/accounts/acct-1/score",
            body={},
            conn=self.conn,
            workspace_id=self.workspace_id,
            path_params={"id": "acct-1"},
        )
        result = accounts_api.score_one(ctx)
        self.assertEqual(result["account"]["lead_score"], round(0.6 * 65 + 0.4 * 42))
        self.assertEqual(result["account"]["stage"], "qualified")
        row = self.conn.execute(
            "SELECT * FROM accounts WHERE id = 'acct-1'"
        ).fetchone()
        self.assertEqual(row["fit_score"], 65)
        self.assertEqual(row["intent_score"], 42)

        other = "ws-other"
        now = row["created_at"]
        self.conn.execute(
            "INSERT INTO workspaces (id, name, slug, created_at, updated_at) "
            "VALUES (?,?,?,?,?)",
            (other, "Other", "other-scoring", now, now),
        )
        with self.assertRaises(ApiError) as raised:
            accounts_api.score_one(
                RequestContext(
                    method="POST",
                    path="/api/accounts/acct-1/score",
                    body={},
                    conn=self.conn,
                    workspace_id=other,
                    headers={"x-workspace-id": other},
                    path_params={"id": "acct-1"},
                )
            )
        self.assertEqual(raised.exception.status, 404)

    def test_list_accounts_includes_counts(self):
        result = accounts_api.list_accounts(
            RequestContext(
                method="GET",
                path="/api/accounts",
                conn=self.conn,
                workspace_id=self.workspace_id,
            )
        )
        self.assertEqual(result["total"], 1)
        account = result["accounts"][0]
        self.assertEqual(account["job_count"], 2)
        self.assertEqual(account["signal_count"], 0)
        self.assertEqual(account["reasons"], [])


if __name__ == "__main__":
    unittest.main()
