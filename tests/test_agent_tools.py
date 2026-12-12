import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.agents.coder import CodingAgent
from app.agents.permissions import AgentPermissions
from app.agents.tools import AgentTools


class TestAgentTools(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temp.name)
        (self.workspace / "tests").mkdir()
        (self.workspace / "app.py").write_text("def ok():\n    return 1\n", encoding="utf-8")
        (self.workspace / "tests" / "test_sample.py").write_text(
            "import unittest\nfrom app import ok\n\nclass T(unittest.TestCase):\n    def test_ok(self):\n        self.assertEqual(ok(), 1)\n",
            encoding="utf-8"
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_execute_denied_without_permission(self):
        tools = AgentTools(self.workspace)
        with self.assertRaises(PermissionError):
            tools.run_command("ls", approved=True)

    def test_blocks_shell_injection_and_dangerous_commands(self):
        perms = AgentPermissions(read=True, write=False, execute=True)
        tools = AgentTools(self.workspace, perms)

        for bad in ("ls; rm -rf /", "python -c 'import os'", "rm -rf app.py", "git push", "sudo ls"):
            with self.assertRaises(PermissionError):
                tools.validate_command(bad)

    def test_run_tests_executes_real_unittest_in_workspace(self):
        perms = AgentPermissions(read=True, write=False, execute=True)
        tools = AgentTools(self.workspace, perms)
        res = tools.run_tests(approved=True)
        self.assertTrue(res["ok"])
        self.assertEqual(res["returncode"], 0)

    def test_analyze_code_detects_syntax_error(self):
        (self.workspace / "broken.py").write_text("def f(:\n    pass\n", encoding="utf-8")
        tools = AgentTools(self.workspace)
        report = tools.analyze_code()
        self.assertFalse(report["ok"])
        self.assertEqual(report["issues"][0]["file"], "broken.py")
        self.assertEqual(report["issues"][0]["line"], 1)

    def test_install_package_validation_and_execution(self):
        perms = AgentPermissions(read=True, write=False, execute=True)
        tools = AgentTools(self.workspace, perms)

        for invalid in ("--index-url=http://evil", "pkg;id", ""):
            with self.assertRaises(ValueError):
                tools.install_package(invalid, approved=True)

        completed = subprocess.CompletedProcess(["pip"], 0, "Successfully installed", "")
        with patch("subprocess.run", return_value=completed) as mock_run:
            res = tools.install_package("httpx==0.27.0", approved=True)
        self.assertTrue(res["ok"])
        self.assertIn("pip", mock_run.call_args.args[0])

    def test_diagnose_and_fix_returns_validated_patch(self):
        agent = CodingAgent(self.workspace)
        payload = {
            "summary": "Corregir retorno de ok()",
            "changes": [
                {
                    "path": "app.py",
                    "action": "modify",
                    "reason": "Retornar 2",
                    "content": "def ok():\n    return 2\n"
                }
            ]
        }
        fake_resp = {
            "provider": "openai",
            "model": "gpt-4o-mini",
            "response": json.dumps(payload),
        }
        with patch.object(agent.router, "ask", return_value=fake_resp):
            diag = agent.diagnose_and_fix("AssertionError: 1 != 2")
        self.assertEqual(len(diag["changes"]), 1)
        self.assertEqual(diag["changes"][0]["path"], "app.py")


if __name__ == "__main__":
    unittest.main()
