import tempfile
import unittest
from pathlib import Path

from app.agents.coder import CodingAgent


class TestAgentPreview(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temp.name)
        (self.workspace / "test.py").write_text(
            "print('Hola')\n", encoding="utf-8"
        )
        self.agent = CodingAgent(self.workspace)

    def tearDown(self):
        self.temp.cleanup()

    def test_preview_without_modifying_file(self):
        change = self.agent.prepare_change(
            "test.py", "print('MINATO')\n"
        )
        diff = self.agent.preview_change(change)

        self.assertTrue(any("MINATO" in line for line in diff))
        self.assertEqual(
            (self.workspace / "test.py").read_text(),
            "print('Hola')\n"
        )

    def test_preview_rejects_changed_file(self):
        change = self.agent.prepare_change(
            "test.py", "print('MINATO')\n"
        )
        (self.workspace / "test.py").write_text(
            "print('Otro')\n", encoding="utf-8"
        )

        with self.assertRaises(RuntimeError):
            self.agent.preview_change(change)


if __name__ == "__main__":
    unittest.main()
