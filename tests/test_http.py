"""HTTP-level tests for the new static surface and API security headers."""
from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

import config
import database
import web_app


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db_path = Path(cls.tmp.name) / "http-test.db"
        cls.db_patch = mock.patch.object(config, "DB_PATH", str(cls.db_path))
        cls.db_patch.start()
        cls.web_db_patch = mock.patch.object(web_app, "DB_PATH", cls.db_path)
        cls.web_db_patch.start()
        database.initialize(cls.db_path, Path(cls.tmp.name) / "backups")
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
        cls.web_db_patch.stop()
        cls.db_patch.stop()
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
            with urllib.request.urlopen(req, timeout=5) as response:
                return response.status, dict(response.headers), response.read().decode()
        except urllib.error.HTTPError as exc:
            try:
                return exc.code, dict(exc.headers), exc.read().decode()
            finally:
                exc.close()

    def test_leads_shell_and_legacy_promotion(self):
        for path, marker in [
            ("/", "leads-root"),
            ("/accounts", "leads-root"),
            ("/leadforge.js", "renderLeads"),
            ("/leads.css", ".lf-lead-item"),
            ("/pipeline", "pipeline-root"),
            ("/pipeline.js", "renderPipeline"),
            ("/pipeline.css", ".lf-pipeline-board"),
            ("/legacy", "JobSearch"),
            ("/index.html", "JobSearch"),
        ]:
            status, _, text = self.request(path)
            self.assertEqual(status, 200, path)
            self.assertIn(marker, text, path)

    def test_settings_page_and_modules_served(self):
        for path, marker in [
            ("/settings", "LeadForge"),
            ("/tokens.css", "--accent"),
            ("/components.css", ".lf-card"),
            ("/settings.js", "renderSettings"),
            ("/lib/dom.js", "export function toast"),
            ("/views/settings.js", "buildMarkup"),
            ("/favicon.svg", "<svg"),
        ]:
            status, headers, text = self.request(path)
            self.assertEqual(status, 200, path)
            self.assertIn(marker, text, path)

    def request_raw(self, path):
        with urllib.request.urlopen(self.base + path, timeout=5) as response:
            return response.status, dict(response.headers), response.read()

    def test_pwa_manifest_service_worker_and_icons(self):
        status, headers, text = self.request("/manifest.webmanifest")
        self.assertEqual(status, 200)
        self.assertIn("application/manifest+json", headers.get("Content-Type", ""))
        self.assertEqual(headers.get("Cache-Control"), "no-cache")
        manifest = json.loads(text)
        self.assertEqual(manifest["name"], "LeadForge")
        self.assertEqual(manifest["display"], "standalone")
        self.assertEqual(manifest["start_url"], "/overview?source=pwa")
        icon_sources = {icon["src"] for icon in manifest["icons"]}
        self.assertIn("/assets/icons/leadforge-512.png", icon_sources)
        self.assertIn("/assets/icons/leadforge-maskable-512.png", icon_sources)

        status, headers, text = self.request("/sw.js")
        self.assertEqual(status, 200)
        self.assertIn("application/javascript", headers.get("Content-Type", ""))
        self.assertEqual(headers.get("Service-Worker-Allowed"), "/")
        self.assertEqual(headers.get("Cache-Control"), "no-cache")
        self.assertIn(config.APP_VERSION, text)
        self.assertIn("leadforge-cache-", text)
        self.assertIn("/app.html", text)
        self.assertIn("/unified.js", text)
        self.assertIn("/views/app/settings.js", text)
        self.assertIn("SKIP_WAITING", text)

        status, _, body = self.request_raw("/favicon.ico")
        self.assertEqual(status, 200)
        self.assertGreater(len(body), 100)

        status, headers, body = self.request_raw("/assets/icons/leadforge-192.png")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("Content-Type"), "image/png")
        self.assertTrue(body.startswith(b"\x89PNG"))

        status, headers, body = self.request_raw("/apple-touch-icon.png")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("Content-Type"), "image/png")
        self.assertTrue(body.startswith(b"\x89PNG"))

        status, _, text = self.request("/overview")
        self.assertEqual(status, 200)
        self.assertIn("manifest.webmanifest", text)
        self.assertIn("lf-install-app", text)
        self.assertIn("apple-touch-icon", text)

    def test_settings_api_does_not_leak_secrets(self):
        status, _, text = self.request("/api/settings/global")
        self.assertEqual(status, 200)
        payload = json.loads(text)
        self.assertIn("settings", payload)
        self.assertIn("secrets", payload)
        self.assertNotIn("openai_api_key", payload["settings"])
        self.assertNotIn("sk-", text)

    def test_workspace_api_and_legacy_stats(self):
        status, _, text = self.request("/api/workspaces")
        self.assertEqual(status, 200)
        payload = json.loads(text)
        self.assertEqual(len(payload["workspaces"]), 1)
        self.assertEqual(payload["workspaces"][0]["slug"], "default")

        status, _, text = self.request("/api/stats")
        self.assertEqual(status, 200)
        self.assertIn("total", json.loads(text))

    def test_setup_page_and_crud_routes(self):
        for path, marker in [
            ("/setup", "Workspace setup"),
            ("/setup.js", "renderSetup"),
            ("/setup.css", ".lf-setup-item"),
            ("/views/setup.js", "campaignForm"),
        ]:
            status, _, text = self.request(path)
            self.assertEqual(status, 200, path)
            self.assertIn(marker, text, path)

        status, _, text = self.request(
            "/api/products",
            method="POST",
            body={"name": "HTTP Product", "features": ["A", "B"]},
        )
        self.assertEqual(status, 201, text)
        product = json.loads(text)["product"]
        self.assertEqual(product["features"], ["A", "B"])

        status, _, text = self.request("/api/products")
        self.assertEqual(status, 200)
        self.assertEqual(len(json.loads(text)["products"]), 1)

        status, _, text = self.request(
            f"/api/products/{product['id']}",
            method="PUT",
            body={"name": "HTTP Product 2", "active": False},
        )
        self.assertEqual(status, 200, text)
        self.assertEqual(json.loads(text)["product"]["name"], "HTTP Product 2")

        status, _, text = self.request(
            f"/api/products/{product['id']}", method="DELETE"
        )
        self.assertEqual(status, 200, text)
        self.assertTrue(json.loads(text)["product"]["active"] is False)

    def test_accounts_list_and_score_endpoint(self):
        status, _, text = self.request(
            "/api/import/csv",
            method="POST",
            body={"csv": "name,website,category,location\nScore Co,score.co.ke,logistics,Nairobi\n"},
        )
        self.assertEqual(status, 200, text)

        status, _, text = self.request(
            "/api/accounts/score", method="POST", body={}
        )
        self.assertEqual(status, 200, text)
        scored = json.loads(text)
        self.assertGreaterEqual(scored["scored"], 1)

        status, _, text = self.request("/api/accounts?limit=10")
        self.assertEqual(status, 200)
        payload = json.loads(text)
        self.assertGreaterEqual(payload["total"], 1)
        self.assertIn("lead_score", payload["accounts"][0])

    def test_contact_signal_and_suppression_routes(self):
        status, _, text = self.request(
            "/api/import/csv",
            method="POST",
            body={"csv": "name,website\nContacts Co,contacts.co.ke\n"},
        )
        self.assertEqual(status, 200, text)
        status, _, text = self.request("/api/accounts?q=Contacts")
        self.assertEqual(status, 200)
        account_id = json.loads(text)["accounts"][0]["id"]

        status, _, text = self.request(
            f"/api/accounts/{account_id}/contacts",
            method="POST",
            body={
                "name": "Jane",
                "email": "jane@contacts.co.ke",
                "email_status": "verified",
                "is_primary": True,
            },
        )
        self.assertEqual(status, 201, text)

        status, _, text = self.request(
            f"/api/accounts/{account_id}/signals",
            method="POST",
            body={
                "signal_type": "hiring",
                "description": "Hiring a sales lead",
                "source_url": "https://contacts.co.ke/careers",
            },
        )
        self.assertEqual(status, 201, text)

        status, _, text = self.request(
            "/api/suppressions",
            method="POST",
            body={"email": "jane@contacts.co.ke", "reason": "do not contact"},
        )
        self.assertEqual(status, 201, text)
        status, _, text = self.request(
            f"/api/accounts/{account_id}/contacts"
        )
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(text)["contacts"][0]["suppressed"])

    def test_stage_and_activity_routes(self):
        status, _, text = self.request(
            "/api/import/csv",
            method="POST",
            body={"csv": "name,website\nStage Co,stage.co.ke\n"},
        )
        self.assertEqual(status, 200, text)
        status, _, text = self.request("/api/accounts?q=Stage%20Co")
        account_id = json.loads(text)["accounts"][0]["id"]
        self.request(
            f"/api/accounts/{account_id}/contacts",
            method="POST",
            body={"name": "Stage Contact", "email": "stage@stage.co.ke",
                  "is_primary": True},
        )
        status, _, text = self.request(
            f"/api/accounts/{account_id}/stage",
            method="POST",
            body={"stage": "qualified", "note": "Looks relevant"},
        )
        self.assertEqual(status, 200, text)
        self.assertEqual(json.loads(text)["account"]["stage"], "qualified")

        status, _, text = self.request(
            f"/api/accounts/{account_id}/activities"
        )
        self.assertEqual(status, 200)
        self.assertGreaterEqual(len(json.loads(text)["activities"]), 1)

        status, _, text = self.request(
            "/api/suppressions",
            method="POST",
            body={"email": "stage@stage.co.ke"},
        )
        self.assertEqual(status, 201, text)
        status, _, text = self.request(
            f"/api/accounts/{account_id}/stage",
            method="POST",
            body={"stage": "contacted"},
        )
        self.assertEqual(status, 409, text)
        self.assertEqual(json.loads(text)["code"], "SUPPRESSED")

    def test_pitch_routes_and_fallback(self):
        status, _, text = self.request(
            "/api/import/csv",
            method="POST",
            body={"csv": "name,website,category,location\nPitch Co,pitch.co.ke,logistics,Nairobi\n"},
        )
        self.assertEqual(status, 200, text)
        status, _, text = self.request("/api/accounts?q=Pitch%20Co")
        account_id = json.loads(text)["accounts"][0]["id"]

        with mock.patch.dict(
            os.environ,
            {"OPENAI_API_KEY": "", "OPENCODE_API_KEY": ""},
        ), mock.patch.object(config, "OPENAI_API_KEY", None), \
                mock.patch.object(config, "OPENCODE_API_KEY", None):
            status, _, text = self.request(
                f"/api/accounts/{account_id}/pitch",
                method="POST",
                body={"style": "custom_build"},
            )
        self.assertEqual(status, 201, text)
        payload = json.loads(text)
        pitch = payload["pitch"]
        self.assertTrue(payload["draft_only"])
        self.assertTrue(pitch["fallback"])
        for marker in (
            "Hook:", "Identified business pain:", "Proposed solution:",
            "Value or proof:", "Clear call to action:",
        ):
            self.assertIn(marker, pitch["email_body"])
        self.assertTrue(pitch["sms"])
        self.assertTrue(pitch["whatsapp"])
        self.assertTrue(pitch["linkedin"])

        status, _, text = self.request(f"/api/accounts/{account_id}/pitches")
        self.assertEqual(status, 200)
        self.assertEqual(len(json.loads(text)["pitches"]), 1)

    def test_csv_import_and_discovery_routes(self):
        status, _, text = self.request(
            "/api/import/csv",
            method="POST",
            body={"csv": "name,website,category\nAcme,acme.co.ke,logistics\n"},
        )
        self.assertEqual(status, 200, text)
        self.assertEqual(json.loads(text)["created"], 1)

        status, _, text = self.request(
            "/api/campaigns",
            method="POST",
            body={"name": "Discovery route"},
        )
        self.assertEqual(status, 201, text)
        campaign_id = json.loads(text)["campaign"]["id"]

        with mock.patch.dict(
            os.environ,
            {
                "OPENAI_API_KEY": "",
                "OPENCODE_API_KEY": "",
                "SERPER_API_KEY": "",
                "BRIGHTDATA_API_KEY": "",
                "BRIGHTDATA_ZONE": "",
                "GOOGLE_PLACES_API_KEY": "",
            },
        ), mock.patch.object(config, "OPENAI_API_KEY", None), \
                mock.patch.object(config, "OPENCODE_API_KEY", None):
            status, _, text = self.request(
                f"/api/campaigns/{campaign_id}/discover",
                method="POST",
                body={"limit": 3},
            )
        self.assertEqual(status, 200, text)
        payload = json.loads(text)
        self.assertEqual(payload["provider"], "none")
        self.assertTrue(payload["errors"])

    def test_cross_origin_post_is_rejected(self):
        status, _, text = self.request(
            "/api/settings/global",
            method="POST",
            body={"settings": {}},
            headers={"Origin": "http://evil.example"},
        )
        self.assertEqual(status, 403)
        self.assertEqual(json.loads(text)["code"], "ORIGIN_REJECTED")

    def test_allowed_origin_gets_exact_cors_origin(self):
        origin = self.base
        status, headers, _ = self.request(
            "/api/settings/global",
            method="OPTIONS",
            headers={"Origin": origin},
        )
        self.assertEqual(status, 204)
        self.assertEqual(headers.get("Access-Control-Allow-Origin"), origin)
        self.assertNotEqual(headers.get("Access-Control-Allow-Origin"), "*")

    def test_unknown_api_route_is_404(self):
        status, _, text = self.request("/api/nope")
        self.assertEqual(status, 404)
        self.assertIn("Not found", text)

    def test_missing_static_file_is_404(self):
        status, _, _ = self.request("/views/nope.js")
        self.assertEqual(status, 404)


if __name__ == "__main__":
    unittest.main()
