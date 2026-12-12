import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.agents.coder import CodingAgent


class TestCodingAgentStage3(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temp.name)
        (self.workspace / "app").mkdir()
        (self.workspace / "app" / "calc.py").write_text(
            "def suma(a, b):\n    return a + b\n",
            encoding="utf-8"
        )
        self.agent = CodingAgent(self.workspace)

    def tearDown(self):
        self.temp.cleanup()

    def test_explore_and_select_relevant_files_blocks_symlinks(self):
        outside = self.workspace.parent / "secret_outside.txt"
        outside.write_text("SECRET", encoding="utf-8")
        try:
            (self.workspace / "leak.txt").symlink_to(outside)
            entries = self.agent.explore_project()
            paths = [e["path"] for e in entries]
            self.assertIn("app/calc.py", paths)
            self.assertNotIn("leak.txt", paths)

            selected = self.agent.select_relevant_files("revisar calc suma")
            self.assertEqual([f["path"] for f in selected], ["app/calc.py"])
        finally:
            outside.unlink(missing_ok=True)

    def test_propose_changes_parses_fenced_json_and_filters_unsafe_paths(self):
        payload = {
            "summary": "Agregar resta y helper",
            "changes": [
                {
                    "path": "app/calc.py",
                    "action": "modify",
                    "reason": "Añadir resta",
                    "content": "def suma(a, b):\n    return a + b\n\ndef resta(a, b):\n    return a - b\n"
                },
                {
                    "path": "app/new_helper.py",
                    "action": "create",
                    "reason": "Nuevo módulo",
                    "content": "VALUE = 42\n"
                },
            ]
        }
        fake_response = {
            "provider": "openai",
            "model": "gpt-4o-mini",
            "response": f"```json\n{json.dumps(payload)}\n```"
        }

        with patch.object(self.agent.router, "ask", return_value=fake_response):
            result = self.agent.propose_changes("Agrega resta y un helper")

        self.assertEqual(result["provider"], "openai")
        self.assertEqual(result["model"], "gpt-4o-mini")
        self.assertEqual(len(result["changes"]), 2)
        self.assertEqual(result["changes"][0]["action"], "modify")
        self.assertEqual(result["changes"][1]["action"], "create")

    def test_propose_changes_rejects_path_traversal(self):
        payload = {
            "summary": "Intento inválido",
            "changes": [
                {
                    "path": "../outside.py",
                    "action": "create",
                    "reason": "Escape",
                    "content": "bad"
                }
            ]
        }
        fake_response = {
            "provider": "openai",
            "model": "gpt-4o-mini",
            "response": json.dumps(payload)
        }
        with patch.object(self.agent.router, "ask", return_value=fake_response):
            with self.assertRaises(PermissionError):
                self.agent.propose_changes("Escape")

    def test_prepare_preview_and_apply_creation_with_approval(self):
        change = self.agent.prepare_creation("app/nuevo.py", "print('MINATO')\n")
        diff = self.agent.preview_change(change)
        self.assertTrue(any("+print('MINATO')" in line for line in diff))

        with self.assertRaises(PermissionError):
            self.agent.apply_change(change, approved=True)

        self.agent.permissions.grant("write")
        res = self.agent.apply_change(change, approved=True)
        self.assertEqual(res["action"], "create")
        self.assertEqual(
            (self.workspace / "app" / "nuevo.py").read_text(encoding="utf-8"),
            "print('MINATO')\n"
        )


if __name__ == "__main__":
    unittest.main()
