from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import app_version_state
import config
import database
import workspaces

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "set_app_version.py"


class VersioningTests(unittest.TestCase):
    def test_updates_app_version_and_public_labels(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "site").mkdir()
            (root / "config.py").write_text('APP_VERSION = "2.1.0"\n', encoding="utf-8")
            (root / "README.md").write_text(
                "**LeadForge 2.1**\n\nSee LEADFORGE_2.1.md.\n", encoding="utf-8"
            )
            (root / "site" / "index.html").write_text(
                '<p>LeadForge 2.1</p><a href="docs/LEADFORGE_2.1.md">2.1 notes</a>\n',
                encoding="utf-8",
            )

            result = subprocess.run(
                [sys.executable, str(SCRIPT), "2.2.0", "--root", str(root)],
                check=True,
                capture_output=True,
                text=True,
            )

            self.assertIn("2.2.0", result.stdout)
            self.assertIn(
                'APP_VERSION = "2.2.0"',
                (root / "config.py").read_text(encoding="utf-8"),
            )
            readme = (root / "README.md").read_text(encoding="utf-8")
            self.assertIn("LeadForge 2.2.0", readme)
            self.assertIn("LEADFORGE_2.1.md", readme)
            site = (root / "site" / "index.html").read_text(encoding="utf-8")
            self.assertIn("LeadForge 2.2.0", site)
            self.assertIn("2.1 notes", site)

    def test_rejects_invalid_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "config.py").write_text('APP_VERSION = "2.1.0"\n', encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(SCRIPT), "not-a-version", "--root", str(root)],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(
                'APP_VERSION = "2.1.0"',
                (root / "config.py").read_text(encoding="utf-8"),
            )


class AppVersionStateTests(unittest.TestCase):
    def test_startup_upgrade_notifies_once_and_records_previous_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db_path = root / "version-state.db"
            state_path = root / "app_version.json"
            database.initialize(db_path, root / "backups")
            conn = database.connect(db_path)
            try:
                workspaces.ensure_default_workspace(conn)
                state_path.write_text(
                    json.dumps({
                        "version": "2.1.0",
                        "previous_version": "2.1.0",
                        "notified_version": "2.1.0",
                        "startup_upgraded": False,
                    }),
                    encoding="utf-8",
                )
                with (
                    mock.patch.object(app_version_state, "STATE_PATH", state_path),
                    mock.patch.object(config, "APP_VERSION", "2.2.0"),
                ):
                    result = app_version_state.record_startup(conn)
                    self.assertTrue(result["startup_upgraded"])
                    self.assertEqual(result["previous_version"], "2.1.0")
                    self.assertEqual(result["version"], "2.2.0")
                    self.assertEqual(result["notifications_created"], 1)

                    rows = conn.execute(
                        "SELECT workspace_id, type, title, body, link FROM notifications"
                    ).fetchall()
                    self.assertEqual(len(rows), 1)
                    self.assertEqual(rows[0]["type"], "app_update")
                    self.assertIn("2.2.0", rows[0]["title"])
                    self.assertIn("2.1.0", rows[0]["body"])
                    self.assertEqual(rows[0]["link"], "/settings?section=app")

                    state = app_version_state.info()
                    self.assertEqual(state["version"], "2.2.0")
                    self.assertEqual(state["previous_version"], "2.1.0")
                    self.assertTrue(state["startup_upgraded"])

                    again = app_version_state.record_startup(conn)
                    self.assertFalse(again["startup_upgraded"])
                    self.assertEqual(again["notifications_created"], 0)
                    count = conn.execute(
                        "SELECT COUNT(*) FROM notifications"
                    ).fetchone()[0]
                    self.assertEqual(count, 1)
            finally:
                conn.close()

    def test_first_startup_does_not_notify(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db_path = root / "first.db"
            state_path = root / "first-version.json"
            database.initialize(db_path, root / "backups")
            conn = database.connect(db_path)
            try:
                workspaces.ensure_default_workspace(conn)
                with (
                    mock.patch.object(app_version_state, "STATE_PATH", state_path),
                    mock.patch.object(config, "APP_VERSION", "2.2.0"),
                ):
                    result = app_version_state.record_startup(conn)
                    self.assertFalse(result["startup_upgraded"])
                    self.assertEqual(result["notifications_created"], 0)
                    count = conn.execute(
                        "SELECT COUNT(*) FROM notifications"
                    ).fetchone()[0]
                    self.assertEqual(count, 0)
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main()
