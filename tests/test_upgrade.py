"""Tests for the LeadForge 2.1 workspace, knowledge, and intelligence upgrade."""
from __future__ import annotations

import base64
import json
import os
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

import config
import database
import discovery
import normalization
import settings_store
import web_app
import workspaces
import api.intelligence as intelligence_api
from llm.client import LLMClient


class UpgradeHttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        cls.db_path = cls.root / "upgrade.db"
        cls.knowledge_dir = cls.root / "knowledge"
        cls.patches = [
            mock.patch.object(config, "DB_PATH", str(cls.db_path)),
            mock.patch.object(config, "BACKUP_DIR", cls.root / "backups"),
            mock.patch.object(config, "KNOWLEDGE_DIR", cls.knowledge_dir),
            mock.patch.object(web_app, "DB_PATH", cls.db_path),
        ]
        for patcher in cls.patches:
            patcher.start()
        database.initialize(cls.db_path, cls.root / "backups")
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), web_app.Handler)
        cls.server.daemon_threads = True
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=3)
        for patcher in reversed(cls.patches):
            patcher.stop()
        cls.tmp.cleanup()

    def request(self, path, method="GET", body=None, headers=None):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(
            self.base + path,
            data=data,
            method=method,
            headers={"Content-Type": "application/json", **(headers or {})},
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as response:
                return response.status, dict(response.headers), response.read().decode()
        except urllib.error.HTTPError as exc:
            try:
                return exc.code, dict(exc.headers), exc.read().decode()
            finally:
                exc.close()

    def json_request(self, path, method="GET", body=None, headers=None):
        status, _, text = self.request(path, method, body, headers)
        return status, json.loads(text) if text else {}

    def test_opencode_provider_presets_and_session_header(self):
        with mock.patch.dict(os.environ, {"OPENCODE_API_KEY": "oc_sk_test_123456"}):
            for provider, expected_base in (
                ("opencode", "https://opencode.ai/inference/openai/v1"),
                ("opencode_go", "https://opencode.ai/inference/go/openai/v1"),
            ):
                settings = settings_store.coerce_settings({"llm_provider": provider})
                client = LLMClient(settings=settings)
                self.assertEqual(client.provider, provider)
                self.assertEqual(client.base_url, expected_base)
                self.assertEqual(client.api_key, "oc_sk_test_123456")
                headers = client._headers()
                self.assertTrue(headers["x-opencode-session"].startswith("ses_"))
                self.assertIn("LeadForge/", headers["User-Agent"])
        # Both presets share the same OpenCode Console key.
        with mock.patch.dict(os.environ, {"OPENCODE_API_KEY": "oc_sk_test_123456"}):
            statuses = settings_store.provider_statuses()
        self.assertTrue(statuses["opencode"]["configured"])
        self.assertTrue(statuses["opencode_go"]["configured"])

    def test_campaign_provider_selection_controls_ai(self):
        base = settings_store.coerce_settings({"llm_provider": "openai"})
        selected, use_llm = discovery.resolve_llm_selection(
            base, ["opencode", "serper"]
        )
        self.assertTrue(use_llm)
        self.assertEqual(selected["llm_provider"], "opencode")

        selected, use_llm = discovery.resolve_llm_selection(base, ["serper"])
        self.assertFalse(use_llm)
        self.assertEqual(selected["llm_provider"], "openai")

        go = settings_store.coerce_settings({"llm_provider": "opencode_go"})
        selected, use_llm = discovery.resolve_llm_selection(go, ["opencode"])
        self.assertTrue(use_llm)
        self.assertEqual(selected["llm_provider"], "opencode_go")

        selected, use_llm = discovery.resolve_llm_selection(go, [])
        self.assertTrue(use_llm)
        self.assertEqual(selected["llm_provider"], "opencode_go")

        status, payload = self.json_request(
            "/api/campaigns", "POST",
            {"name": "OpenCode campaign", "providers": ["opencode"]},
        )
        self.assertEqual(status, 201, payload)
        self.assertEqual(payload["campaign"]["providers"], ["opencode"])

        status, payload = self.json_request(
            "/api/campaigns", "POST", {"name": "Unique campaign"}
        )
        self.assertEqual(status, 201, payload)
        status, payload = self.json_request(
            "/api/campaigns", "POST", {"name": "  unique CAMPAIGN  "}
        )
        self.assertEqual(status, 409, payload)
        self.assertEqual(payload["code"], "CAMPAIGN_NAME_EXISTS")

    def test_demo_icp_is_seeded_once(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "demo.db"
        database.initialize(path)
        conn = database.connect(path)
        try:
            first = workspaces.seed_demo_icp(conn)
            second = workspaces.seed_demo_icp(conn)
            count = conn.execute("SELECT COUNT(*) FROM icps").fetchone()[0]
        finally:
            conn.close()
        self.assertIsNotNone(first)
        self.assertIsNone(second)
        self.assertEqual(count, 1)
        self.assertIn("Nairobi", first["locations"])

    def test_new_schema_tables_exist(self):
        conn = database.connect(self.db_path)
        try:
            tables = {
                row[0] for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }
        finally:
            conn.close()
        for table in (
            "workspace_documents", "knowledge_chunks", "skills", "research_jobs",
            "research_sources", "review_queue", "saved_views", "notifications",
        ):
            self.assertIn(table, tables)

    def test_unified_shell_and_static_assets(self):
        for path, marker in [
            ("/", "leads-root"),
            ("/overview", "leads-root"),
            ("/accounts", "leads-root"),
            ("/discover", "leads-root"),
            ("/settings", "LeadForge"),
            ("/app.css", "lf-kpi-grid"),
            ("/unified.js", "renderOverview"),
            ("/views/app/overview.js", "renderOverview"),
            ("/views/app/review.js", "renderReview"),
        ]:
            status, _, text = self.request(path)
            self.assertEqual(status, 200, path)
            self.assertIn(marker, text, path)

    def test_workspace_create_edit_switch_and_isolation(self):
        status, payload = self.json_request(
            "/api/workspaces", "POST",
            {"name": "Digital Marketing", "description": "SEO and content",
             "icon": "send", "color": "blue", "sender_name": "Owner"},
        )
        self.assertEqual(status, 201, payload)
        workspace = payload["workspace"]
        self.assertEqual(workspace["name"], "Digital Marketing")
        self.assertEqual(workspace["sender_name"], "Owner")

        status, payload = self.json_request(
            f"/api/workspaces/{workspace['id']}", "PUT",
            {"description": "SEO, social, advertising, and content"},
        )
        self.assertEqual(status, 200, payload)
        self.assertEqual(payload["workspace"]["description"],
                         "SEO, social, advertising, and content")

        status, payload = self.json_request(
            "/api/workspaces/switch", "POST", {"workspace_id": workspace["id"]}
        )
        self.assertEqual(status, 200, payload)
        self.assertEqual(payload["workspace"]["id"], workspace["id"])

        # A product created in this workspace must not appear in the default one.
        status, payload = self.json_request(
            "/api/products", "POST", {"name": "SEO Audit"},
            headers={"X-Workspace-Id": workspace["id"]},
        )
        self.assertEqual(status, 201, payload)
        status, payload = self.json_request("/api/products", headers={"X-Workspace-Id": ""})
        names = [item["name"] for item in payload["products"]]
        self.assertNotIn("SEO Audit", names)

    def test_skills_crud(self):
        status, payload = self.json_request(
            "/api/skills", "POST",
            {"name": "Python Development", "category": "Software Engineering",
             "description": "Backend development and automation",
             "proficiency": "expert",
             "capabilities": ["Django", "FastAPI", "SQL"]},
        )
        self.assertEqual(status, 201, payload)
        skill = payload["skill"]
        self.assertEqual(skill["capabilities"], ["Django", "FastAPI", "SQL"])
        status, payload = self.json_request(
            f"/api/skills/{skill['id']}", "PUT", {"proficiency": "advanced"}
        )
        self.assertEqual(status, 200, payload)
        self.assertEqual(payload["skill"]["proficiency"], "advanced")
        status, payload = self.json_request(f"/api/skills/{skill['id']}")
        self.assertEqual(status, 200)
        self.assertEqual(payload["skill"]["name"], "Python Development")

    def test_products_extended_fields(self):
        status, payload = self.json_request(
            "/api/products", "POST",
            {
                "name": "Automation Retainer", "type": "service",
                "benefits": ["Save time", "Reduce errors"],
                "target_customers": "Operations teams",
                "industry_relevance": ["logistics", "retail"],
                "pitch": "Automate the repetitive workflow.",
            },
        )
        self.assertEqual(status, 201, payload)
        product = payload["product"]
        self.assertEqual(product["benefits"], ["Save time", "Reduce errors"])
        self.assertEqual(product["industry_relevance"], ["logistics", "retail"])

    def test_knowledge_upload_search_and_capabilities(self):
        text = (
            "Alex Doe is a software engineer with six years of experience. "
            "Technical capabilities include Python, Django, React, SQL, API "
            "development, and business automation. Certifications: AWS Cloud "
            "Practitioner. Projects: built an inventory automation platform. "
            + ("Python Django API automation is core to this work. " * 30)
            + "\n\n"
            + "Projects: built an inventory automation platform. "
            + ("Python Django API automation is core to this work. " * 30)
        )
        status, payload = self.json_request(
            "/api/knowledge", "POST",
            {
                "filename": "professional-profile.txt",
                "content": base64.b64encode(text.encode()).decode(),
                "category": "professional_profile",
            },
        )
        self.assertEqual(status, 201, payload)
        document = payload["document"]
        self.assertEqual(document["processing_status"], "processed")
        self.assertTrue(document["summary"])

        status, skill_payload = self.json_request(
            "/api/skills", "POST",
            {
                "name": "Knowledge Test Skill",
                "category": "Software Engineering",
                "description": "Django API automation",
                "capabilities": ["Python", "Django", "automation"],
            },
        )
        self.assertIn(status, (200, 201), skill_payload)
        status, product_payload = self.json_request(
            "/api/products", "POST",
            {
                "name": "Knowledge Test Product",
                "type": "service",
                "description": "Django API automation",
                "features": ["Django API"],
                "benefits": ["automation"],
                "industry_relevance": ["logistics"],
            },
        )
        self.assertIn(status, (200, 201), product_payload)

        status, payload = self.json_request("/api/knowledge?q=Python")
        self.assertEqual(status, 200)
        self.assertEqual(len(payload["documents"]), 1)

        status, payload = self.json_request(
            "/api/knowledge/search?q=Python%20Django%20automation"
        )
        self.assertEqual(status, 200)
        self.assertTrue(payload["results"])
        matches = [
            item for item in payload["results"]
            if item["filename"] == "professional-profile.txt"
        ]
        self.assertEqual(len(matches), 1, payload)
        result = matches[0]
        self.assertIn("Python", result["content"])
        self.assertGreater(result["match_percent"], 0)
        self.assertGreaterEqual(result["match_count"], 2)
        self.assertGreaterEqual(len(result["matches"]), 2)
        self.assertTrue(all(match.get("excerpt") for match in result["matches"]))

        status, payload = self.json_request(
            "/api/knowledge/capabilities?q=needs%20Django%20API%20automation"
        )
        self.assertEqual(status, 200)
        skill = next(
            (item for item in payload["skills"]
             if item["name"] == "Knowledge Test Skill"), None
        )
        self.assertIsNotNone(skill, payload["skills"])
        self.assertGreater(skill["match_percent"], 0)
        product = next(
            (item for item in payload["products"]
             if item["name"] == "Knowledge Test Product"), None
        )
        self.assertIsNotNone(product, payload["products"])
        self.assertGreater(product["match_percent"], 0)
        document_matches = [
            item for item in payload["documents"]
            if item["filename"] == "professional-profile.txt"
        ]
        self.assertEqual(len(document_matches), 1, payload["documents"])
        self.assertGreater(document_matches[0]["match_percent"], 0)
        self.assertGreaterEqual(document_matches[0]["match_count"], 2)
        document_reasons = [
            reason for reason in payload["reasons"]
            if "professional-profile.txt" in reason
        ]
        self.assertEqual(len(document_reasons), 1, payload["reasons"])

        status, payload = self.json_request(
            f"/api/knowledge/{document['id']}", "PUT",
            {"category": "work_experience", "summary": "Corrected professional summary."},
        )
        self.assertEqual(status, 200, payload)
        self.assertEqual(payload["document"]["category"], "work_experience")
        self.assertEqual(payload["document"]["summary"], "Corrected professional summary.")

        status, payload = self.json_request(
            f"/api/knowledge/{document['id']}/reprocess", "POST", {}
        )
        self.assertEqual(status, 200, payload)

    def test_overview_accounts_saved_views_and_export(self):
        status, payload = self.json_request(
            "/api/import/csv", "POST",
            {"csv": "name,website,category,location\nOverview Co,overview.co.ke,logistics,Nairobi\n"},
        )
        self.assertEqual(status, 200, payload)
        status, payload = self.json_request("/api/accounts?page=1&page_size=25&q=Overview")
        self.assertEqual(status, 200, payload)
        self.assertGreaterEqual(payload["total"], 1)
        self.assertEqual(payload["page_size"], 25)
        self.assertIn("total_pages", payload)
        account_id = payload["accounts"][0]["id"]

        status, payload = self.json_request(
            "/api/saved-views", "POST",
            {"name": "High-value Nairobi logistics",
             "filters": {"category": "logistics", "location": "Nairobi"}},
        )
        self.assertEqual(status, 201, payload)
        status, payload = self.json_request("/api/saved-views?entity_type=accounts")
        self.assertEqual(status, 200)
        self.assertTrue(any(view["name"] == "High-value Nairobi logistics"
                            for view in payload["saved_views"]))

        status, payload = self.json_request("/api/accounts/export?q=Overview")
        self.assertEqual(status, 200)
        self.assertIn("Overview Co", payload["csv"])

        status, payload = self.json_request("/api/overview?range=30d")
        self.assertEqual(status, 200)
        keys = {card["key"] for card in payload["kpis"]}
        self.assertEqual(keys, {
            "total_accounts", "qualified_leads", "contacts_found",
            "emails_sent", "meetings_scheduled", "won_businesses",
        })
        self.assertIn("performance", payload)
        self.assertIn("lead_score_distribution", payload)
        self.assertIn("pipeline", payload)

        status, payload = self.json_request(
            f"/api/accounts/{account_id}", "PUT",
            {"notes": "Called reception; asked for operations lead."},
        )
        self.assertEqual(status, 200, payload)
        self.assertEqual(payload["account"]["notes"],
                         "Called reception; asked for operations lead.")

    def test_review_accept_promotes_account_with_evidence(self):
        conn = database.connect(self.db_path)
        try:
            workspace_id = conn.execute(
                "SELECT id FROM workspaces ORDER BY created_at LIMIT 1"
            ).fetchone()[0]
            now = normalization.utc_now_iso()
            review_id = normalization.new_id()
            candidate = {
                "name": "Evidence Bakery",
                "website": "evidencebakery.co.ke",
                "category": "food",
                "location": "Nairobi",
                "description": "Bakery hiring staff and expanding to a second branch.",
                "source": "openai",
                "source_url": "https://evidencebakery.co.ke/about",
                "confidence": 0.8,
                "evidence_urls": ["https://evidencebakery.co.ke/about"],
                "signals": [
                    {"signal_type": "hiring",
                     "description": "Public text mentions 'hiring'",
                     "evidence": "We are hiring", "confidence": 0.55},
                ],
                "contacts": [{"name": "Jane", "role": "Owner",
                              "email": "jane@evidencebakery.co.ke"}],
            }
            conn.execute(
                "INSERT INTO review_queue (id, workspace_id, candidate_data, "
                "extracted_data, confidence, fit_score, intent_score, lead_score, "
                "status, matched_skills, matched_products, matched_documents, "
                "reasons, evidence, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    review_id, workspace_id, json.dumps(candidate),
                    json.dumps(candidate), 0.8, 65, 60, 63, "pending",
                    "[]", "[]", "[]", json.dumps(["Category match: food"]),
                    json.dumps(candidate["evidence_urls"]), now, now,
                ),
            )
        finally:
            conn.close()

        status, payload = self.json_request(
            f"/api/review/{review_id}/accept", "POST", {}
        )
        self.assertEqual(status, 200, payload)
        account = payload["account"]
        self.assertEqual(account["name"], "Evidence Bakery")
        self.assertEqual(account["qualification_status"], "accepted")
        self.assertEqual(account["fit_score"], 65)
        self.assertEqual(account["intent_score"], 60)
        self.assertEqual(account["lead_score"], 63)
        self.assertIn("Category match: food", json.loads(account["reasons"]))

        status, payload = self.json_request(f"/api/accounts/{account['id']}")
        self.assertEqual(status, 200)
        self.assertEqual(len(payload["contacts"]), 1)
        self.assertTrue(payload["signals"])
        self.assertIn("review_history", payload)

    def test_repair_promoted_account_scores(self):
        conn = database.connect(self.db_path)
        account_id = None
        review_id = None
        try:
            workspace_id = conn.execute(
                "SELECT id FROM workspaces ORDER BY created_at LIMIT 1"
            ).fetchone()[0]
            now = normalization.utc_now_iso()
            result = discovery.upsert_candidates(
                conn, workspace_id,
                [discovery.Candidate(
                    name="Repair Score Co",
                    website="repair-score.example",
                    category="logistics",
                    location="Nairobi",
                    description="Logistics business with a reviewed qualification.",
                    source="test",
                    confidence=0.8,
                )],
                activity_subject="Repair score test",
            )
            account_id = result["account_ids"][0]
            review_id = normalization.new_id()
            candidate = {
                "name": "Repair Score Co",
                "website": "repair-score.example",
                "category": "logistics",
                "location": "Nairobi",
                "description": "Logistics business with a reviewed qualification.",
                "confidence": 0.8,
            }
            reasons = [
                "Category matches ICP: logistics",
                "Location matches ICP: Nairobi",
                "Lead score 58 meets threshold 45",
            ]
            conn.execute(
                "INSERT INTO review_queue (id, workspace_id, candidate_data, "
                "extracted_data, confidence, fit_score, intent_score, lead_score, "
                "status, matched_skills, matched_products, matched_documents, "
                "reasons, evidence, promoted_account_id, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    review_id, workspace_id, json.dumps(candidate),
                    json.dumps(candidate), 0.8, 70, 40, 58, "accepted",
                    "[]", "[]", "[]", json.dumps(reasons), "[]",
                    account_id, now, now,
                ),
            )
            conn.commit()
            repaired = intelligence_api.repair_promoted_account_scores(conn)
            self.assertGreaterEqual(repaired, 1)
            row = conn.execute(
                "SELECT fit_score, intent_score, lead_score, reasons "
                "FROM accounts WHERE id = ?", (account_id,)
            ).fetchone()
            self.assertEqual(row["fit_score"], 70)
            self.assertEqual(row["intent_score"], 40)
            self.assertEqual(row["lead_score"], 58)
            stored_reasons = json.loads(row["reasons"])
            self.assertIn("Category matches ICP: logistics", stored_reasons)
        finally:
            if review_id:
                conn.execute("DELETE FROM review_queue WHERE id = ?", (review_id,))
            if account_id:
                conn.execute("DELETE FROM accounts WHERE id = ?", (account_id,))
            conn.commit()
            conn.close()

    def test_research_job_without_provider_fails_honestly(self):
        with mock.patch.dict(
            "os.environ",
            {"OPENAI_API_KEY": "", "OPENCODE_API_KEY": "",
             "SERPER_API_KEY": "", "BRIGHTDATA_API_KEY": "",
             "BRIGHTDATA_ZONE": "", "GOOGLE_PLACES_API_KEY": ""},
        ), mock.patch.object(config, "OPENAI_API_KEY", None), \
                mock.patch.object(config, "OPENCODE_API_KEY", None):
            status, payload = self.json_request(
                "/api/discovery/start", "POST",
                {"name": "No provider research", "category": "logistics",
                 "location": "Nairobi", "limit": 3, "providers": []},
            )
            self.assertEqual(status, 201, payload)
            job_id = payload["job"]["id"]
            final = None
            for _ in range(30):
                time.sleep(0.25)
                status, final = self.json_request(f"/api/research/jobs/{job_id}")
                if final["job"]["status"] in ("completed", "failed", "cancelled"):
                    break
            self.assertEqual(status, 200, final)
            self.assertEqual(final["job"]["status"], "failed")
            self.assertIn("No usable businesses", final["job"]["error"])

        status, payload = self.json_request("/api/review?status=pending")
        self.assertEqual(status, 200)
        self.assertIn("reviews", payload)

    def test_notifications_system_and_legacy_compatibility(self):
        status, payload = self.json_request("/api/notifications?limit=5")
        self.assertEqual(status, 200)
        self.assertIn("notifications", payload)
        self.assertIn("unread", payload)

        status, payload = self.json_request("/api/system/info")
        self.assertEqual(status, 200)
        self.assertGreaterEqual(payload["schema_version"], 4)
        self.assertIn("counts", payload)
        self.assertIn("providers", payload)
        self.assertIn("server", payload)
        self.assertEqual(payload["version"], config.APP_VERSION)
        self.assertIn("version_state", payload)
        self.assertTrue(payload["server"]["single_instance"])

        status, payload = self.json_request("/api/server/info")
        self.assertEqual(status, 200)
        self.assertEqual(payload.get("app"), "LeadForge")
        self.assertEqual(payload["version"], config.APP_VERSION)
        self.assertIn("version_state", payload)
        self.assertIn("server", payload)

        status, payload = self.json_request("/api/system/backups")
        self.assertEqual(status, 200)
        self.assertIn("backups", payload)

        status, payload = self.json_request("/api/system/backup", "POST", {})
        self.assertEqual(status, 201, payload)
        backup_name = payload["backup"]
        status, payload = self.json_request(
            "/api/system/restore", "POST", {"filename": backup_name}
        )
        self.assertEqual(status, 200, payload)
        self.assertGreaterEqual(payload["schema_version"], 4)

        status, payload = self.json_request("/api/legacy/flags")
        self.assertEqual(status, 200)
        self.assertIn("groups", payload)

        status, payload = self.json_request("/api/legacy/profile")
        self.assertEqual(status, 200)
        self.assertIn("profile", payload)

    def test_workspace_archive_preserves_data(self):
        status, payload = self.json_request(
            "/api/workspaces", "POST", {"name": "Temporary Workspace"}
        )
        workspace_id = payload["workspace"]["id"]
        status, payload = self.json_request(
            f"/api/workspaces/{workspace_id}", "DELETE"
        )
        self.assertEqual(status, 200)
        self.assertTrue(payload["workspace"]["archived"])
        status, payload = self.json_request(
            f"/api/workspaces/{workspace_id}/restore", "POST", {}
        )
        self.assertEqual(status, 200)
        self.assertFalse(payload["workspace"]["archived"])

        # The default workspace cannot be archived.
        status, payload = self.json_request("/api/workspaces", headers={"X-Workspace-Id": ""})
        default = next(item for item in payload["workspaces"] if item["is_default"])
        status, payload = self.json_request(
            f"/api/workspaces/{default['id']}", "DELETE"
        )
        self.assertEqual(status, 400)


if __name__ == "__main__":
    unittest.main()
