from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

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


if __name__ == "__main__":
    unittest.main()
