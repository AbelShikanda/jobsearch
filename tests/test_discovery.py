"""Discovery engine, CSV import, and deduplication tests."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import api.discovery as discovery_api
import api.setup as setup
import database
import discovery
import normalization
import workspaces
from api.common import RequestContext


class FakeClient:
    def __init__(self, *, available=True, businesses=None):
        self._available = available
        self._businesses = businesses or []

    def available(self):
        return self._available

    def structured(self, *args, **kwargs):
        return SimpleNamespace(data={"businesses": self._businesses})


def search_response(results, errors=None):
    return SimpleNamespace(results=results, errors=errors or [])


def result(title, url, source="serper"):
    return SimpleNamespace(title=title, url=url, snippet="A public listing.", source=source)


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "discovery.db"
        database.initialize(self.db_path)
        self.conn = database.connect(self.db_path)
        self.workspace_id = workspaces.ensure_default_workspace(self.conn)

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def test_llm_candidates_are_normalized_and_junk_is_rejected(self):
        outcome = discovery.discover_candidates(
            campaign={"name": "Test", "providers": []},
            icp={"name": "Logistics", "categories": ["logistics"],
                 "locations": ["Nairobi"]},
            settings={
                "discovery_model": "gpt-4o",
                "fallback_chain": [],
                "llm_timeout_seconds": 30,
            },
            limit=5,
            client=FakeClient(businesses=[
                {
                    "name": "  Acme Logistics  ",
                    "website": "acme.co.ke/about",
                    "industry": "logistics",
                    "location": "Nairobi",
                    "description": "A real business",
                    "evidence_urls": ["https://acme.co.ke/about"],
                    "confidence": 0.9,
                },
                {
                    "name": "LinkedIn directory",
                    "website": "https://linkedin.com/company/x",
                    "industry": "",
                    "location": "",
                    "description": "",
                    "evidence_urls": [],
                    "confidence": 0.9,
                },
            ]),
        )
        self.assertEqual(outcome.provider, "openai")
        self.assertEqual(len(outcome.candidates), 1)
        candidate = outcome.candidates[0]
        self.assertEqual(candidate.name, "Acme Logistics")
        self.assertEqual(candidate.website, "https://acme.co.ke/about")
        self.assertEqual(candidate.source_url, "https://acme.co.ke/about")
        self.assertEqual(candidate.confidence, 0.9)

    def test_unavailable_llm_falls_back_to_search(self):
        outcome = discovery.discover_candidates(
            campaign={"name": "Test", "providers": ["serper"]},
            icp={"name": "Logistics", "categories": ["logistics"],
                 "locations": ["Nairobi"]},
            settings={"discovery_model": "gpt-4o", "fallback_chain": [],
                      "llm_timeout_seconds": 30},
            limit=5,
            client=FakeClient(available=False),
            search_fn=lambda *args, **kwargs: search_response([
                result("Acme Logistics", "https://acme.co.ke"),
                result("Top 10 logistics companies", "https://example.com/list"),
            ]),
        )
        self.assertEqual(outcome.provider, "web_search")
        self.assertEqual([item.name for item in outcome.candidates], ["Acme Logistics"])
        self.assertTrue(outcome.errors)
        self.assertEqual(outcome.errors[0]["code"], "LLM_NOT_CONFIGURED")

    def test_csv_import_creates_accounts_links_and_dedupes(self):
        _, campaign = setup.create_campaign(
            RequestContext(
                method="POST",
                path="/api/campaigns",
                body={"name": "CSV campaign"},
                conn=self.conn,
                workspace_id=self.workspace_id,
            )
        )
        campaign_id = campaign["campaign"]["id"]
        text = (
            "name,website,category,location,description\n"
            "Acme Logistics,acme.co.ke,logistics,Nairobi,Public listing\n"
            "Acme Logistics,https://acme.co.ke,logistics,Nairobi,Duplicate\n"
            "No Website,,retail,,Manual row\n"
            ",,,,Missing name\n"
        )
        first = discovery.import_csv(
            self.conn, self.workspace_id, text, campaign_id=campaign_id
        )
        self.assertEqual(first["created"], 2)
        self.assertEqual(first["existing"], 1)
        self.assertEqual(len(first["errors"]), 1)
        self.assertEqual(
            self.conn.execute(
                "SELECT COUNT(*) FROM campaign_accounts WHERE campaign_id = ?",
                (campaign_id,),
            ).fetchone()[0],
            2,
        )
        second = discovery.import_csv(
            self.conn, self.workspace_id, text
        )
        self.assertEqual(second["created"], 0)
        self.assertEqual(second["existing"], 3)
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM accounts").fetchone()[0], 2
        )

    def test_upsert_respects_workspace_isolation_and_fills_blanks(self):
        other = normalization.new_id()
        now = normalization.utc_now_iso()
        self.conn.execute(
            "INSERT INTO workspaces (id, name, slug, created_at, updated_at) "
            "VALUES (?,?,?,?,?)",
            (other, "Other", "other", now, now),
        )
        discovery.upsert_candidates(
            self.conn,
            self.workspace_id,
            [discovery.Candidate(name="Acme", website="https://acme.co.ke")],
        )
        discovery.upsert_candidates(
            self.conn,
            other,
            [discovery.Candidate(name="Acme", website="https://acme.co.ke")],
        )
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM accounts").fetchone()[0], 2
        )
        row = self.conn.execute(
            "SELECT * FROM accounts WHERE workspace_id = ?", (self.workspace_id,)
        ).fetchone()
        self.assertEqual(row["domain_norm"], "acme.co.ke")
        self.assertEqual(row["stage"], "discovered")
        self.assertEqual(row["lead_score"], 0)
        self.assertIn("Discovered via", row["reasons"])

    def test_api_import_csv_and_discovery_persist(self):
        ctx = RequestContext(
            method="POST",
            path="/api/import/csv",
            body={"csv": "name,website\nAcme,acme.co.ke\n"},
            conn=self.conn,
            workspace_id=self.workspace_id,
        )
        result = discovery_api.import_csv(ctx)
        self.assertEqual(result["created"], 1)

        _, campaign = setup.create_campaign(
            RequestContext(
                method="POST",
                path="/api/campaigns",
                body={"name": "Discovery campaign"},
                conn=self.conn,
                workspace_id=self.workspace_id,
            )
        )
        campaign_id = campaign["campaign"]["id"]
        fake_outcome = discovery.DiscoveryOutcome(
            [discovery.Candidate(name="Beta Ltd", website="https://beta.co.ke")],
            [],
            "openai",
        )
        with mock.patch.object(discovery, "discover_candidates", return_value=fake_outcome):
            result = discovery_api.discover_campaign(
                RequestContext(
                    method="POST",
                    path=f"/api/campaigns/{campaign_id}/discover",
                    body={"limit": 5},
                    conn=self.conn,
                    workspace_id=self.workspace_id,
                    path_params={"id": campaign_id},
                )
            )
        self.assertTrue(result["ok"])
        self.assertEqual(result["created"], 1)
        self.assertEqual(
            self.conn.execute(
                "SELECT COUNT(*) FROM campaign_accounts WHERE campaign_id = ?",
                (campaign_id,),
            ).fetchone()[0],
            1,
        )


if __name__ == "__main__":
    unittest.main()
