"""Contacts, signals, suppression, and enrichment tests."""
from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import api.contacts as contacts_api
import database
import enrichment
import normalization
import workspaces
from api.common import ApiError, RequestContext
from llm.web_search import SearchResult


class FakeEnrichmentClient:
    def __init__(self):
        self.calls = []

    def available(self):
        return True

    def structured(self, prompt, schema, **kwargs):
        self.calls.append(kwargs.get("name"))
        if kwargs.get("name") == "contacts":
            return SimpleNamespace(data={"contacts": [{
                "name": "Jane Doe",
                "role": "Operations Director",
                "email": "jane@acme.co.ke",
                "email_status": "verified",
                "phone": "+254700000000",
                "whatsapp": "",
                "linkedin_url": "",
                "source": "public website",
                "confidence": 0.8,
            }]})
        return SimpleNamespace(data={"signals": [{
            "signal_type": "hiring",
            "description": "Hiring an operations manager",
            "evidence": "Public job listing",
            "source_url": "https://acme.co.ke/careers",
            "observed_at": datetime.now(timezone.utc).isoformat(),
            "confidence": 0.9,
        }]})


def search_result():
    return SimpleNamespace(
        results=[SearchResult(
            title="Acme careers",
            url="https://acme.co.ke/careers",
            snippet="Hiring an operations manager",
            source="serper",
        )],
        errors=[],
    )


class ContactTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "contacts.db"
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

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def ctx(self, path, body=None, *, item_id=None, workspace_id=None):
        headers = {"x-workspace-id": workspace_id} if workspace_id else {}
        return RequestContext(
            method="POST",
            path=path,
            body=body or {},
            headers=headers,
            conn=self.conn,
            workspace_id=workspace_id or self.workspace_id,
            path_params={"id": item_id} if item_id else {"id": "acct-1"},
        )

    def test_contact_crud_primary_and_suppression(self):
        status, payload = contacts_api.create_contact(
            self.ctx(
                "/api/accounts/acct-1/contacts",
                {
                    "name": "Jane Doe",
                    "role": "Operations",
                    "email": "Jane@Acme.co.ke",
                    "email_status": "verified",
                    "is_primary": True,
                },
            )
        )
        self.assertEqual(status, 201)
        contact = payload["contact"]
        self.assertEqual(contact["email"], "jane@acme.co.ke")
        self.assertTrue(contact["is_primary"])
        self.assertFalse(contact["suppressed"])

        with self.assertRaises(ApiError) as raised:
            contacts_api.create_contact(
                self.ctx(
                    "/api/accounts/acct-1/contacts",
                    {"name": "Duplicate", "email": "jane@acme.co.ke"},
                )
            )
        self.assertEqual(raised.exception.status, 409)

        contacts_api.create_suppression(
            self.ctx("/api/suppressions", {"domain": "acme.co.ke", "reason": "opt out"})
        )
        listed = contacts_api.list_contacts(
            self.ctx("/api/accounts/acct-1/contacts")
        )["contacts"]
        self.assertTrue(listed[0]["suppressed"])

        updated = contacts_api.update_contact(
            self.ctx(
                "/api/contacts/x",
                {"name": "Jane Smith"},
                item_id=contact["id"],
            )
        )["contact"]
        self.assertEqual(updated["name"], "Jane Smith")

        contacts_api.delete_contact(
            self.ctx("/api/contacts/x", item_id=contact["id"])
        )
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM contacts").fetchone()[0], 0
        )

    def test_signal_create_dedupe_and_validation(self):
        status, payload = contacts_api.create_signal(
            self.ctx(
                "/api/accounts/acct-1/signals",
                {
                    "signal_type": "hiring",
                    "description": "Hiring operations staff",
                    "evidence": "Careers page",
                    "source_url": "https://acme.co.ke/careers",
                    "confidence": 0.8,
                },
            )
        )
        self.assertEqual(status, 201)
        self.assertTrue(payload["signal"]["fingerprint"])
        status, payload = contacts_api.create_signal(
            self.ctx(
                "/api/accounts/acct-1/signals",
                {
                    "signal_type": "hiring",
                    "description": "Hiring operations staff",
                    "evidence": "Careers page",
                    "source_url": "https://acme.co.ke/careers",
                },
            )
        )
        self.assertEqual(status, 200)
        self.assertTrue(payload["existing"])
        with self.assertRaises(ApiError):
            contacts_api.create_signal(
                self.ctx(
                    "/api/accounts/acct-1/signals",
                    {"signal_type": "nonsense", "description": "x"},
                )
            )

    def test_suppression_crud_and_check(self):
        status, payload = contacts_api.create_suppression(
            self.ctx(
                "/api/suppressions",
                {"email": "blocked@example.com", "reason": "request"},
            )
        )
        self.assertEqual(status, 201)
        suppression_id = payload["suppression"]["id"]
        check = contacts_api.check_suppression(
            self.ctx("/api/suppressions/check", {"email": "blocked@example.com"})
        )
        self.assertTrue(check["suppressed"])
        check = contacts_api.check_suppression(
            self.ctx("/api/suppressions/check", {"domain": "example.com"})
        )
        self.assertTrue(check["suppressed"])
        listed = contacts_api.list_suppressions(self.ctx("/api/suppressions"))
        self.assertEqual(len(listed["suppressions"]), 1)
        contacts_api.delete_suppression(
            self.ctx("/api/suppressions/x", item_id=suppression_id)
        )
        check = contacts_api.check_suppression(
            self.ctx("/api/suppressions/check", {"email": "blocked@example.com"})
        )
        self.assertFalse(check["suppressed"])

    def test_enrichment_persists_and_dedupes(self):
        account = self.conn.execute(
            "SELECT * FROM accounts WHERE id = 'acct-1'"
        ).fetchone()
        client = FakeEnrichmentClient()
        settings = {
            "enable_contact_finder": True,
            "enable_signal_collector": True,
            "enrichment_model": "gpt-4o-mini",
            "fallback_chain": ["serper"],
        }
        first = enrichment.enrich_account(
            self.conn,
            self.workspace_id,
            account,
            settings=settings,
            client=client,
            search_fn=lambda *args, **kwargs: search_result(),
        )
        self.assertEqual(first["contacts_found"], 1)
        self.assertEqual(first["signals_found"], 1)
        self.assertEqual(first["contacts"]["created"], 1)
        self.assertEqual(first["signals"]["created"], 1)
        second = enrichment.enrich_account(
            self.conn,
            self.workspace_id,
            account,
            settings=settings,
            client=client,
            search_fn=lambda *args, **kwargs: search_result(),
        )
        self.assertEqual(second["contacts"]["created"], 0)
        self.assertEqual(second["signals"]["created"], 0)
        self.assertEqual(second["contacts"]["updated"], 1)
        self.assertEqual(second["signals"]["existing"], 1)
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM contacts").fetchone()[0], 1
        )
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM signals").fetchone()[0], 1
        )

    def test_workspace_isolation_for_contacts(self):
        other = "ws-other"
        now = normalization.utc_now_iso()
        self.conn.execute(
            "INSERT INTO workspaces (id, name, slug, created_at, updated_at) "
            "VALUES (?,?,?,?,?)",
            (other, "Other", "other-contacts", now, now),
        )
        with self.assertRaises(ApiError) as raised:
            contacts_api.create_contact(
                self.ctx(
                    "/api/accounts/acct-1/contacts",
                    {"name": "Hijack", "email": "hijack@acme.co.ke"},
                    workspace_id=other,
                )
            )
        self.assertEqual(raised.exception.status, 404)


if __name__ == "__main__":
    unittest.main()
