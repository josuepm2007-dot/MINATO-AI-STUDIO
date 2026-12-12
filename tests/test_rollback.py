import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.workspace.rollback import RollbackManager


class TestRollback(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

        self.workspace = self.root / "project"
        self.workspace.mkdir()

        self.backups = self.root / "backups"
        self.backups.mkdir()

        self.target = self.workspace / "test.py"
        self.target.write_text("VERSION NUEVA", encoding="utf-8")

        self.backup = self.backups / "20261212_120000" / "test.py"
        self.backup.parent.mkdir()
        self.backup.write_text("VERSION ANTIGUA", encoding="utf-8")

        self.manager = RollbackManager(self.workspace)

    def tearDown(self):
        self.temp.cleanup()

    def test_restore_requires_approval(self):
        with patch("app.workspace.rollback.BACKUPS", self.backups):
            with self.assertRaises(PermissionError):
                self.manager.restore(self.backup, approved=False)

    def test_restore_creates_safety_backup(self):
        with patch("app.workspace.rollback.BACKUPS", self.backups):
            result = self.manager.restore(
                self.backup, approved=True
            )

        self.assertEqual(
            self.target.read_text(encoding="utf-8"),
            "VERSION ANTIGUA"
        )

        self.assertTrue(Path(result["safety_backup"]).is_file())

    def test_list_backups(self):
        with patch("app.workspace.rollback.BACKUPS", self.backups):
            records = self.manager.list_backups()

        self.assertTrue(any(
            item["relative_path"] == "test.py"
            for item in records
        ))


if __name__ == "__main__":
    unittest.main()
