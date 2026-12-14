"""Foundation tests for LeadForge Step 1.

Run from the project root:

    python -m unittest discover -s tests -v
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

import config
import database
import migrations
import normalization
import settings_store
import workspaces
from api.common import ApiError, RequestContext, require_workspace_entity
from api.router import Router
from bi_advisor import PLAYBOOK
from collectors.brightdata_maps import BrightDataMapsCollector
from llm.client import (
    LLMAuthError,
    LLMClient,
    LLMResponseError,
    LLMTimeoutError,
    LLMUnavailable,
    validate_structured,
)
from llm.fallbacks import empty_discovery_result, fallback_pitch, playbook_for
from llm.prompts import pitch_prompt
from llm.web_search import search_web


def make_legacy_db(path: Path) -> None:
    con = sqlite3.connect(path)
    try:
        con.execute(
            """
            CREATE TABLE jobs (
                fingerprint TEXT PRIMARY KEY,
                title TEXT,
                company TEXT,
                location TEXT,
                url TEXT,
                source TEXT,
                description TEXT,
                salary TEXT,
                posted_at TEXT,
                apply_url TEXT,
                email TEXT,
                score INTEGER,
                reasons TEXT,
                bi_recommendation TEXT,
                user_action TEXT,
                fetched_at TEXT
            )
            """
        )
        rows = [
            ("fp1", "Ops manager", "Acme Ltd", "Nairobi, Kenya",
             "https://www.acme.co.ke/jobs/1", "test",
             "Category: logistics | Warehouse operations", 80, "2026-01-01T10:00:00Z"),
            ("fp2", "Warehouse lead", "Acme Limited", "Nairobi",
             "https://acme.co.ke/about", "test",
             "Category: logistics | Fleet coordination", 70, "2026-01-02T10:00:00Z"),
            ("fp3", "Baker", "Beta Bakery", "Mombasa", "", "test",
             "Fresh bakery", 30, "2026-01-03T10:00:00Z"),
            ("fp4", "Sales", "Gamma Group", "Nairobi", "", "test",
             "Wholesale distribution", 55, "2026-01-04T10:00:00Z"),
            ("fp5", "Sales lead", "Gamma", "Nairobi", "", "test",
             "Wholesale distribution", 65, "2026-01-05T10:00:00Z"),
            ("fp6", "Unknown", "", "Nairobi", "", "test",
             "No company", 10, "2026-01-06T10:00:00Z"),
        ]
        con.executemany(
            "INSERT INTO jobs (fingerprint, title, company, location, url, source, "
            "description, score, fetched_at) VALUES (?,?,?,?,?,?,?,?,?)",
            rows,
        )
        con.commit()
    finally:
        con.close()


def make_letter_legacy_db(path: Path) -> None:
    """Create a very old jobs table that still uses the ``letter`` column."""
    con = sqlite3.connect(path)
    try:
        con.execute(
            """
            CREATE TABLE jobs (
                fingerprint TEXT PRIMARY KEY,
                title TEXT,
                company TEXT,
                location TEXT,
                url TEXT,
                source TEXT,
                description TEXT,
                salary TEXT,
                posted_at TEXT,
                apply_url TEXT,
                email TEXT,
                score INTEGER,
                reasons TEXT,
                letter TEXT,
                user_action TEXT,
                fetched_at TEXT
            )
            """
        )
        con.execute(
            "INSERT INTO jobs (fingerprint, title, company, location, url, "
            "source, description, score, letter, fetched_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                "old1",
                "Operations lead",
                "Legacy Co",
                "Nairobi",
                "https://legacy.co.ke/about",
                "test",
                "Category: logistics | Old row",
                64,
                "Legacy recommendation",
                "2025-01-01T10:00:00Z",
            ),
        )
        con.commit()
    finally:
        con.close()


class NormalizationTests(unittest.TestCase):
    def test_domains(self):
        self.assertEqual(
            normalization.normalize_domain("HTTPS://WWW.Example.co.ke/path?q=1"),
            "example.co.ke",
        )
        self.assertEqual(normalization.normalize_domain("example.co.ke"), "example.co.ke")
        self.assertEqual(normalization.normalize_domain("not a domain"), "")

    def test_names_and_locations(self):
        self.assertEqual(normalization.normalize_name("Acme Ltd."), "acme")
        self.assertEqual(normalization.normalize_name("Gamma Group"), "gamma")
        self.assertEqual(normalization.normalize_location("Nairobi, Kenya"), "nairobi")
        self.assertEqual(normalization.normalize_email(" A@B.COM "), "a@b.com")


class PreservedAssetsTests(unittest.TestCase):
    def test_org_categories_unchanged(self):
        digest = hashlib.sha256(
            json.dumps(config.ORG_CATEGORIES, sort_keys=True, ensure_ascii=False).encode()
        ).hexdigest()
        self.assertEqual(len(config.ORG_CATEGORIES), 93)
        self.assertEqual(
            digest, "e4baafd787110c968139ba9578d305813e90974b9e49b5f864fe8b26d4898ed4"
        )

    def test_playbook_unchanged(self):
        digest = hashlib.sha256(
            json.dumps(PLAYBOOK, sort_keys=True, ensure_ascii=False).encode()
        ).hexdigest()
        self.assertEqual(len(PLAYBOOK), 24)
        self.assertEqual(
            digest, "d72e7927a4dd0e1a1433c50078c0a92c00e789c38a5d54936229a56601dd3c3d"
        )

    def test_junk_filter_still_works(self):
        good = {"link": "https://acme.co.ke", "title": "Acme Ltd"}
        article = {"link": "https://www.linkedin.com/company/acme", "title": "Acme"}
        self.assertFalse(BrightDataMapsCollector._is_junk(object(), good, "Acme Ltd"))
        self.assertTrue(BrightDataMapsCollector._is_junk(object(), article, "Acme Ltd"))


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.db_path = self.root / "legacy.db"
        self.backup_dir = self.root / "backups"
        make_legacy_db(self.db_path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_migration_preserves_jobs_and_backs_up(self):
        info = database.initialize(self.db_path, self.backup_dir)
        self.assertTrue(info["existed"])
        self.assertTrue(info["backup"])
        self.assertTrue(Path(info["backup"]).exists())

        con = database.connect(self.db_path)
        try:
            self.assertEqual(database.current_version(con), migrations.LATEST_VERSION)
            self.assertEqual(con.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 6)
            self.assertEqual(
                con.execute("SELECT COUNT(*) FROM accounts").fetchone()[0], 3
            )
            self.assertEqual(
                con.execute("SELECT COUNT(*) FROM workspaces").fetchone()[0], 1
            )
            self.assertEqual(
                con.execute("SELECT COUNT(*) FROM jobs WHERE workspace_id IS NULL").fetchone()[0],
                0,
            )
            self.assertEqual(
                con.execute(
                    "SELECT COUNT(*) FROM jobs WHERE company <> '' AND account_id IS NULL"
                ).fetchone()[0],
                0,
            )
            acme = con.execute(
                "SELECT * FROM accounts WHERE name_norm = 'acme'"
            ).fetchone()
            self.assertIsNotNone(acme)
            self.assertEqual(acme["domain_norm"], "acme.co.ke")
            self.assertEqual(acme["lead_score"], 80)
            self.assertEqual(
                con.execute(
                    "SELECT COUNT(*) FROM jobs WHERE account_id = ?", (acme["id"],)
                ).fetchone()[0],
                2,
            )
            self.assertEqual(
                con.execute("SELECT COUNT(*) FROM leads").fetchone()[0], 3
            )
            lead = con.execute(
                "SELECT lead_id, account_id, lead_score FROM leads "
                "WHERE account_id = ?",
                (acme["id"],),
            ).fetchone()
            self.assertEqual(lead["lead_id"], acme["id"])
            self.assertEqual(lead["account_id"], acme["id"])
            self.assertEqual(lead["lead_score"], acme["lead_score"])
            gamma = con.execute(
                "SELECT * FROM accounts WHERE name_norm = 'gamma'"
            ).fetchone()
            self.assertIsNotNone(gamma)
            self.assertEqual(
                con.execute(
                    "SELECT COUNT(*) FROM jobs WHERE account_id = ?", (gamma["id"],)
                ).fetchone()[0],
                2,
            )
        finally:
            con.close()

        # The pre-migration backup still contains the original six jobs.
        backup = sqlite3.connect(info["backup"])
        try:
            self.assertEqual(backup.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 6)
        finally:
            backup.close()

    def test_migration_is_idempotent(self):
        database.initialize(self.db_path, self.backup_dir)
        info = database.initialize(self.db_path, self.backup_dir)
        self.assertIsNone(info["backup"])
        con = database.connect(self.db_path)
        try:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 6)
            self.assertEqual(con.execute("SELECT COUNT(*) FROM accounts").fetchone()[0], 3)
            self.assertEqual(database.current_version(con), migrations.LATEST_VERSION)
        finally:
            con.close()

    def test_legacy_letter_column_is_copied(self):
        letter_db = self.root / "letter.db"
        make_letter_legacy_db(letter_db)
        info = database.initialize(letter_db, self.backup_dir)
        self.assertTrue(info["backup"])
        con = database.connect(letter_db)
        try:
            self.assertEqual(database.current_version(con), migrations.LATEST_VERSION)
            row = con.execute(
                "SELECT letter, bi_recommendation FROM jobs WHERE fingerprint = 'old1'"
            ).fetchone()
            self.assertEqual(row["letter"], "Legacy recommendation")
            self.assertEqual(row["bi_recommendation"], "Legacy recommendation")
            self.assertIsNotNone(
                con.execute(
                    "SELECT account_id FROM jobs WHERE fingerprint = 'old1'"
                ).fetchone()["account_id"]
            )
        finally:
            con.close()

    def test_workspace_ownership_enforced(self):
        database.initialize(self.db_path, self.backup_dir)
        con = database.connect(self.db_path)
        try:
            ws1 = workspaces.ensure_default_workspace(con)
            now = normalization.utc_now_iso()
            con.execute(
                "INSERT INTO workspaces (id, name, slug, created_at, updated_at) "
                "VALUES (?,?,?,?,?)",
                ("ws-2", "Second", "second", now, now),
            )
            con.execute(
                "INSERT INTO accounts (id, workspace_id, name, first_seen, created_at, "
                "updated_at) VALUES (?,?,?,?,?,?)",
                ("acc-2", "ws-2", "Second Co", now, now, now),
            )
            self.assertEqual(
                con.execute(
                    "SELECT COUNT(*) FROM accounts WHERE workspace_id = ?", (ws1,)
                ).fetchone()[0],
                3,
            )
            self.assertEqual(
                con.execute(
                    "SELECT COUNT(*) FROM accounts WHERE workspace_id = 'ws-2'"
                ).fetchone()[0],
                1,
            )
            self.assertEqual(workspaces.resolve_workspace_id(con, "ws-2"), "ws-2")
            with self.assertRaises(workspaces.WorkspaceNotFound):
                workspaces.resolve_workspace_id(con, "missing")

            ctx = RequestContext(
                method="GET", path="/", conn=con, workspace_id=ws1
            )
            with self.assertRaises(ApiError) as raised:
                require_workspace_entity(ctx, "accounts", "acc-2")
            self.assertEqual(raised.exception.status, 404)
        finally:
            con.close()


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.settings_path = self.root / "settings.json"
        self.env_path = self.root / ".env"
        self.env_path.write_text(
            "# keep this comment\nOTHER=keep\nOPENAI_API_KEY=old-key\n",
            encoding="utf-8",
        )
        self._saved_env = dict(os.environ)
        self._saved_config = {
            key: value for key, value in vars(config).items() if key.isupper()
        }
        self.addCleanup(self._restore_globals)
        self.addCleanup(self.tmp.cleanup)

    def _restore_globals(self):
        os.environ.clear()
        os.environ.update(self._saved_env)
        for key in list(vars(config)):
            if key.isupper() and key not in self._saved_config:
                delattr(config, key)
        for key, value in self._saved_config.items():
            setattr(config, key, value)

    def test_secret_masked_and_never_in_settings_json(self):
        result = settings_store.save_payload(
            {
                "settings": {
                    "discovery_model": "gpt-4o",
                    "llm_timeout_seconds": 20,
                },
                "secrets": {"openai_api_key": "sk-test-1234567890"},
            },
            path=self.settings_path,
            env_path_override=self.env_path,
        )
        self.assertTrue(result["secrets"]["openai_api_key"]["configured"])
        self.assertNotEqual(
            result["secrets"]["openai_api_key"]["preview"], "sk-test-1234567890"
        )
        self.assertNotIn("sk-test", self.settings_path.read_text(encoding="utf-8"))
        env_text = self.env_path.read_text(encoding="utf-8")
        self.assertIn("OPENAI_API_KEY=sk-test-1234567890", env_text)
        self.assertIn("# keep this comment", env_text)
        self.assertIn("OTHER=keep", env_text)
        self.assertEqual(json.loads(self.settings_path.read_text())["llm_timeout_seconds"], 20)

    def test_clear_secret_removes_env_line(self):
        settings_store.save_payload(
            {"secrets": {"openai_api_key": "sk-test-1234567890"}},
            path=self.settings_path,
            env_path_override=self.env_path,
        )
        result = settings_store.save_payload(
            {"clear_secrets": ["openai_api_key"]},
            path=self.settings_path,
            env_path_override=self.env_path,
        )
        self.assertFalse(result["secrets"]["openai_api_key"]["configured"])
        self.assertNotIn("OPENAI_API_KEY", self.env_path.read_text(encoding="utf-8"))

    def test_secret_value_wins_over_conflicting_clear(self):
        result = settings_store.save_payload(
            {
                "secrets": {"openai_api_key": "sk-new-1234567890"},
                "clear_secrets": ["openai_api_key"],
            },
            path=self.settings_path,
            env_path_override=self.env_path,
        )
        self.assertTrue(result["secrets"]["openai_api_key"]["configured"])
        self.assertIn(
            "OPENAI_API_KEY=sk-new-1234567890",
            self.env_path.read_text(encoding="utf-8"),
        )

    def test_validation_rejects_unknown_and_bad_weights(self):
        with self.assertRaises(settings_store.SettingsError):
            settings_store.save_payload(
                {"settings": {"no_such_field": 1}},
                path=self.settings_path,
                env_path_override=self.env_path,
            )
        with self.assertRaises(settings_store.SettingsError):
            settings_store.save_payload(
                {"settings": {"fit_weight": 0.9, "intent_weight": 0.4}},
                path=self.settings_path,
                env_path_override=self.env_path,
            )
        with self.assertRaises(settings_store.SettingsError):
            settings_store.save_payload(
                {"settings": {"llm_timeout_seconds": 0}},
                path=self.settings_path,
                env_path_override=self.env_path,
            )


class FallbackPitchTests(unittest.TestCase):
    def test_playbook_is_reused_and_five_sections_are_present(self):
        playbook = playbook_for("logistics")
        self.assertIsNotNone(playbook)
        pitch = fallback_pitch(
            style="product_offer",
            account={
                "name": "Acme Logistics",
                "category": "logistics",
                "location": "Nairobi",
            },
            product={"name": "Ops Suite", "description": "A daily operations dashboard"},
            signals=[{"description": "Hiring two warehouse supervisors"}],
            sender={"name": "Alex"},
        )
        self.assertTrue(pitch["fallback"])
        self.assertEqual(pitch["style"], "product_offer")
        self.assertIn("Ops Suite", pitch["subject"])
        for section in (
            "Hook:",
            "Identified business pain:",
            "Proposed solution:",
            "Value or proof:",
            "Clear call to action:",
        ):
            self.assertIn(section, pitch["email_body"])
        self.assertTrue(pitch["sms"])
        self.assertTrue(pitch["whatsapp"])
        self.assertTrue(pitch["linkedin"])
        self.assertEqual(
            pitch["evidence_used"], ["Hiring two warehouse supervisors"]
        )

    def test_prompt_requires_five_sections_and_draft_variants(self):
        prompt = pitch_prompt(
            style="custom_build",
            account={"name": "Acme"},
            product=None,
            signals=[],
            sender={},
        )
        for phrase in ("Hook", "business pain", "Proposed solution",
                       "Value or proof", "call to action", "SMS", "WhatsApp",
                       "LinkedIn"):
            self.assertIn(phrase, prompt)

    def test_empty_discovery_is_honest(self):
        result = empty_discovery_result("no provider")
        self.assertEqual(result["businesses"], [])
        self.assertTrue(result["fallback"])


class RouterTests(unittest.TestCase):
    def test_route_match_methods_and_missing(self):
        router = Router()

        def handler(ctx):
            return {"ok": True, "id": ctx.path_params["id"]}

        router.add("GET", "/api/things/{id}", handler)
        ctx = RequestContext(method="GET", path="/api/things/42")
        status, payload = router.dispatch(ctx)
        self.assertEqual(status, 200)
        self.assertEqual(payload["id"], "42")

        status, _ = router.dispatch(RequestContext(method="POST", path="/api/things/42"))
        self.assertEqual(status, 405)
        self.assertIsNone(router.dispatch(RequestContext(method="GET", path="/nope")))


class FakeHandler(BaseHTTPRequestHandler):
    statuses: list[int] = []
    bodies: list[dict] = []
    calls: list[str] = []

    def log_message(self, *_args):
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0) or 0)
        if length:
            self.rfile.read(length)
        index = len(type(self).calls)
        type(self).calls.append(self.path)
        status = type(self).statuses[index] if index < len(type(self).statuses) else 200
        payload = type(self).bodies[index] if index < len(type(self).bodies) else {}
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class LLMTests(unittest.TestCase):
    def setUp(self):
        self.log_patch = mock.patch("llm.client.LLMClient._log_usage")
        self.log_patch.start()
        self.addCleanup(self.log_patch.stop)

        FakeHandler.statuses = []
        FakeHandler.bodies = []
        FakeHandler.calls = []
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeHandler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base_url = f"http://127.0.0.1:{self.server.server_address[1]}/v1"
        self.addCleanup(self._stop_server)

    def _stop_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def client(self, **overrides):
        settings = {
            "llm_max_retries": 0,
            "llm_timeout_seconds": 5,
        }
        settings.update(overrides.pop("settings", {}))
        return LLMClient(
            settings=settings,
            api_key=overrides.pop("api_key", "test-key"),
            base_url=self.base_url,
            **overrides,
        )

    @staticmethod
    def success(text="OK"):
        return {
            "choices": [{"message": {"content": text}}],
            "model": "gpt-4o",
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        }

    def test_success_and_ping(self):
        FakeHandler.statuses = [200, 200]
        FakeHandler.bodies = [self.success("OK"), self.success("OK")]
        client = self.client()
        result = client.complete("hi")
        self.assertEqual(result.text, "OK")
        self.assertEqual(result.attempts, 1)
        ping = client.ping()
        self.assertTrue(ping["ok"])
        self.assertEqual(ping["model"], "gpt-4o")

    def test_empty_reasoning_response_explains_token_limit(self):
        FakeHandler.statuses = [200]
        FakeHandler.bodies = [{
            "choices": [{
                "message": {"content": "", "reasoning_content": "thinking..."},
                "finish_reason": "length",
            }],
            "model": "deepseek-v4.1-flash",
            "usage": {"prompt_tokens": 5, "completion_tokens": 8, "total_tokens": 13},
        }]
        client = self.client()
        with self.assertRaisesRegex(LLMResponseError, "max_tokens"):
            client.complete("hi", max_tokens=8)

    def test_retry_then_success(self):
        FakeHandler.statuses = [500, 200]
        FakeHandler.bodies = [{}, self.success("OK")]
        client = self.client(settings={"llm_max_retries": 1})
        with mock.patch("llm.client.time.sleep"):
            result = client.complete("hi")
        self.assertEqual(result.attempts, 2)
        self.assertEqual(len(FakeHandler.calls), 2)

    def test_auth_error_is_not_retried(self):
        FakeHandler.statuses = [401]
        FakeHandler.bodies = [{"error": {"message": "bad key"}}]
        client = self.client(settings={"llm_max_retries": 3})
        with self.assertRaises(LLMAuthError):
            client.complete("hi")
        self.assertEqual(len(FakeHandler.calls), 1)

    def test_timeout_error(self):
        class TimeoutSession:
            def post(self, *_args, **_kwargs):
                raise __import__("requests").exceptions.Timeout()

        client = LLMClient(
            settings={"llm_max_retries": 0, "llm_timeout_seconds": 1},
            api_key="test-key",
            base_url=self.base_url,
            session=TimeoutSession(),
        )
        with self.assertRaises(LLMTimeoutError):
            client.complete("hi")

    def test_unavailable_without_key(self):
        client = self.client(api_key="")
        self.assertFalse(client.available())
        with self.assertRaises(LLMUnavailable):
            client.complete("hi")

    def test_structured_output(self):
        schema = {
            "type": "object",
            "additionalProperties": False,
            "required": ["answer"],
            "properties": {"answer": {"type": "string"}},
        }
        FakeHandler.statuses = [200]
        FakeHandler.bodies = [self.success(json.dumps({"answer": "ok"}))]
        result = self.client().structured("question", schema)
        self.assertEqual(result.data, {"answer": "ok"})

    def test_structured_rejects_invalid_json(self):
        schema = {
            "type": "object",
            "additionalProperties": False,
            "required": ["answer"],
            "properties": {"answer": {"type": "string"}},
        }
        FakeHandler.statuses = [200, 200]
        FakeHandler.bodies = [self.success("not json"), self.success("still not json")]
        with self.assertRaises(LLMResponseError):
            self.client().structured("question", schema)
        self.assertEqual(len(FakeHandler.calls), 2)

    def test_validate_structured_rejects_extra_field(self):
        schema = {
            "type": "object",
            "additionalProperties": False,
            "required": ["answer"],
            "properties": {"answer": {"type": "string"}},
        }
        with self.assertRaises(LLMResponseError):
            validate_structured({"answer": "ok", "extra": True}, schema)

    def test_search_without_provider_is_honest(self):
        settings = settings_store.coerce_settings({})
        with mock.patch.dict(
            os.environ,
            {
                "SERPER_API_KEY": "",
                "BRIGHTDATA_API_KEY": "",
                "BRIGHTDATA_ZONE": "",
                "GOOGLE_PLACES_API_KEY": "",
            },
            clear=False,
        ):
            result = search_web("test query", providers=["serper"], settings=settings)
        self.assertEqual(result.results, [])
        self.assertEqual(len(result.errors), 1)
        self.assertEqual(result.errors[0]["provider"], "serper")


if __name__ == "__main__":
    unittest.main()
