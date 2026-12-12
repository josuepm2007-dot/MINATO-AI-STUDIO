import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.workspace.manager import WorkspaceManager


class TestWorkspaceAdvanced(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.proj1 = self.root / "proj1"
        self.proj2 = self.root / "proj2"
        self.proj1.mkdir()
        self.proj2.mkdir()
        (self.proj1 / "app.py").write_text("print('1')\n", encoding="utf-8")
        (self.proj1 / "README.md").write_text("# Doc\n", encoding="utf-8")
        (self.proj1 / ".env").write_text("SECRET=123\n", encoding="utf-8")
        (self.proj2 / "main.py").write_text("print('2')\n", encoding="utf-8")

        self.config_dir = self.root / "config"
        self.config_dir.mkdir()
        self.backups_dir = self.root / "backups"
        self.ops_file = self.root / "data" / "operations.jsonl"

        self.paths_patch = patch("app.core.settings.PATHS", {
            "root": self.root,
            "config": self.config_dir,
            "data": self.root / "data",
            "backups": self.backups_dir,
            "logs": self.root / "logs",
        })
        self.paths_patch.start()
        self.manager = WorkspaceManager(
            operations_path=self.ops_file,
            backups_dir=self.backups_dir,
        )

    def tearDown(self):
        self.paths_patch.stop()
        self.temp.cleanup()

    def test_rejects_system_directory(self):
        with self.assertRaises(PermissionError):
            self.manager.authorize_project("/etc")

    def test_project_management_and_switching(self):
        self.manager.authorize_project(self.proj1)
        self.manager.authorize_project(self.proj2)
        projects = self.manager.list_projects()
        self.assertEqual(len(projects), 2)
        self.assertEqual(self.manager.get_active_path(), str(self.proj2.resolve()))

        self.manager.switch_project(self.proj1)
        self.assertEqual(self.manager.get_active_path(), str(self.proj1.resolve()))

        new_active = self.manager.remove_project(self.proj1)
        self.assertEqual(new_active, str(self.proj2.resolve()))

    def test_file_explorer_filter_and_symlink_and_sensitive_protection(self):
        self.manager.authorize_project(self.proj1)
        outside = self.root / "outside.txt"
        outside.write_text("NO", encoding="utf-8")
        (self.proj1 / "link.txt").symlink_to(outside)

        py_files = self.manager.list_files(query=".py")
        self.assertEqual([f["path"] for f in py_files], ["app.py"])

        with self.assertRaises(PermissionError):
            self.manager.safe_path("link.txt")

        with self.assertRaises(PermissionError):
            self.manager.read_file(".env")

    def test_create_and_save_require_permission_approval_and_log_operations(self):
        self.manager.authorize_project(self.proj1)

        with self.assertRaises(PermissionError):
            self.manager.create_file("nuevo.py", "x = 1\n", approved=True)

        self.manager.permissions.grant("write")
        self.manager.create_file("nuevo.py", "x = 1\n", approved=True)
        res = self.manager.save_file("nuevo.py", "x = 2\n", approved=True)

        self.assertTrue(Path(res["backup"]).is_file())
        self.assertEqual((self.proj1 / "nuevo.py").read_text(encoding="utf-8"), "x = 2\n")

        ops = self.manager.list_operations()
        actions = [op["action"] for op in ops]
        self.assertIn("authorize_project", actions)
        self.assertIn("create_file", actions)
        self.assertIn("save_file", actions)


if __name__ == "__main__":
    unittest.main()
