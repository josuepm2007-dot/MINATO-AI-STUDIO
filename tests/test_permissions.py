import tempfile
import unittest
from pathlib import Path

from app.agents.coder import CodingAgent
from app.agents.permissions import AgentPermissions


class TestAgentPermissions(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "test.py").write_text("print('MINATO')")

    def tearDown(self):
        self.temp.cleanup()

    def test_read_allowed(self):
        agent = CodingAgent(self.root)
        self.assertTrue(agent.read_project())

    def test_write_denied_by_default(self):
        agent = CodingAgent(self.root)
        change = {
            "path": "test.py",
            "original_hash": "invalid",
            "new_content": "modified"
        }

        with self.assertRaises(PermissionError):
            agent.apply_change(change, approved=True)

    def test_write_permission(self):
        permissions = AgentPermissions()
        permissions.grant("write")
        self.assertTrue(permissions.check("write"))

    def test_execute_denied(self):
        permissions = AgentPermissions()

        with self.assertRaises(PermissionError):
            permissions.check("execute")


if __name__ == "__main__":
    unittest.main()
