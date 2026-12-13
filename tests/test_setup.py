"""Workspace setup API tests: products, ICPs, campaigns, and isolation."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import api.setup as setup
import database
import normalization
import workspaces
from api.common import ApiError, RequestContext


class SetupApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "setup.db"
        database.initialize(self.db_path)
        self.conn = database.connect(self.db_path)
        self.workspace_id = workspaces.ensure_default_workspace(self.conn)

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def ctx(self, body=None, *, item_id=None, workspace_id=None):
        headers = (
            {"x-workspace-id": workspace_id} if workspace_id else {}
        )
        return RequestContext(
            method="POST",
            path="/api/test",
            body=body or {},
            headers=headers,
            conn=self.conn,
            path_params={"id": item_id} if item_id else {},
        )

    def second_workspace(self) -> str:
        now = normalization.utc_now_iso()
        self.conn.execute(
            "INSERT INTO workspaces (id, name, slug, created_at, updated_at) "
            "VALUES (?,?,?,?,?)",
            ("ws-second", "Second", "second", now, now),
        )
        return "ws-second"

    def test_product_crud_and_string_features(self):
        status, created = setup.create_product(
            self.ctx(
                {
                    "name": "Ops Suite Ltd",
                    "type": "product",
                    "description": "Daily operations visibility",
                    "features": "Sales dashboard\nSupplier tracking",
                    "pricing": "From KES 25,000",
                }
            )
        )
        self.assertEqual(status, 201)
        product = created["product"]
        self.assertEqual(product["features"], ["Sales dashboard", "Supplier tracking"])
        self.assertTrue(product["active"])
        self.assertEqual(product["name_norm"], "ops suite")

        listed = setup.list_products(self.ctx())
        self.assertEqual(len(listed["products"]), 1)

        updated = setup.update_product(
            self.ctx(
                {"name": "Ops Suite", "active": False},
                item_id=product["id"],
            )
        )["product"]
        self.assertEqual(updated["name"], "Ops Suite")
        self.assertFalse(updated["active"])
        self.assertEqual(
            updated["features"], ["Sales dashboard", "Supplier tracking"]
        )

        archived = setup.archive_product(self.ctx(item_id=product["id"]))
        self.assertFalse(archived["product"]["active"])

    def test_icp_default_is_unique_and_campaign_count(self):
        _, first = setup.create_icp(
            self.ctx(
                {
                    "name": "Logistics",
                    "categories": "logistics\nwarehousing",
                    "locations": ["Nairobi", "Mombasa", "Nairobi"],
                    "signals": ["hiring", "expansion"],
                    "qualification_threshold": 52,
                    "is_default": True,
                }
            )
        )
        _, second = setup.create_icp(
            self.ctx({"name": "Retail", "is_default": True})
        )
        listed = setup.list_icps(self.ctx())["icps"]
        by_id = {item["id"]: item for item in listed}
        self.assertFalse(by_id[first["icp"]["id"]]["is_default"])
        self.assertTrue(by_id[second["icp"]["id"]]["is_default"])
        self.assertEqual(by_id[first["icp"]["id"]]["locations"], ["Nairobi", "Mombasa"])
        self.assertEqual(by_id[first["icp"]["id"]]["qualification_threshold"], 52)
        self.assertEqual(by_id[first["icp"]["id"]]["campaign_count"], 0)

    def test_campaign_lifecycle_and_icp_link(self):
        _, icp = setup.create_icp(self.ctx({"name": "Logistics"}))
        status, created = setup.create_campaign(
            self.ctx(
                {
                    "name": "Nairobi logistics",
                    "icp_id": icp["icp"]["id"],
                    "target_count": 25,
                    "providers": ["serper", "brightdata"],
                }
            )
        )
        self.assertEqual(status, 201)
        campaign = created["campaign"]
        self.assertEqual(campaign["status"], "draft")
        self.assertEqual(campaign["icp_name"], "Logistics")
        self.assertEqual(campaign["providers"], ["serper", "brightdata"])

        running = setup.update_campaign(
            self.ctx({"status": "running"}, item_id=campaign["id"])
        )["campaign"]
        self.assertEqual(running["status"], "running")
        self.assertIsNotNone(running["started_at"])

        with self.assertRaises(ApiError) as raised:
            setup.delete_campaign(self.ctx(item_id=campaign["id"]))
        self.assertEqual(raised.exception.status, 409)

        cancelled = setup.update_campaign(
            self.ctx({"status": "cancelled"}, item_id=campaign["id"])
        )["campaign"]
        self.assertIsNotNone(cancelled["finished_at"])
        setup.delete_icp(self.ctx(item_id=icp["icp"]["id"]))
        listed = setup.list_campaigns(self.ctx())["campaigns"]
        self.assertEqual(len(listed), 1)
        self.assertIsNone(listed[0]["icp_id"])
        self.assertIsNone(listed[0]["icp_name"])

    def test_campaign_rejects_foreign_icp_and_bad_provider(self):
        other = self.second_workspace()
        _, foreign = setup.create_icp(
            self.ctx({"name": "Foreign ICP"}, workspace_id=other)
        )
        with self.assertRaises(ApiError) as raised:
            setup.create_campaign(
                self.ctx({"name": "Bad", "icp_id": foreign["icp"]["id"]})
            )
        self.assertEqual(raised.exception.status, 404)

        with self.assertRaises(ApiError) as raised:
            setup.create_campaign(
                self.ctx({"name": "Bad", "providers": ["unknown"]})
            )
        self.assertEqual(raised.exception.code, "INVALID_FIELD")

    def test_workspace_isolation_for_products(self):
        _, mine = setup.create_product(self.ctx({"name": "Mine"}))
        other = self.second_workspace()
        self.assertEqual(
            setup.list_products(self.ctx(workspace_id=other))["products"], []
        )
        with self.assertRaises(ApiError) as raised:
            setup.update_product(
                self.ctx({"name": "Hijack"}, item_id=mine["product"]["id"],
                         workspace_id=other)
            )
        self.assertEqual(raised.exception.status, 404)

        _, theirs = setup.create_product(
            self.ctx({"name": "Theirs"}, workspace_id=other)
        )
        self.assertEqual(theirs["product"]["workspace_id"], other)
        self.assertEqual(
            len(setup.list_products(self.ctx())["products"]), 1
        )


if __name__ == "__main__":
    unittest.main()
