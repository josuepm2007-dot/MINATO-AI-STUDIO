import tempfile
import unittest
from pathlib import Path

from app.agents.coder import CodingAgent


class TestWorkspaceSecurity(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "test.py").write_text("print('MINATO')")

        self.agent = CodingAgent(self.root)

    def tearDown(self):
        self.temp.cleanup()

    def test_valid_path(self):
        self.assertEqual(
            self.agent.safe_path("test.py"),
            self.root / "test.py"
        )


    def test_symlink_blocked(self):
        outside = self.root.parent / "minato_outside_test"
        outside.write_text("privado")

        try:
            link = self.root / "external"
            link.symlink_to(outside)

            with self.assertRaises(PermissionError):
                self.agent.safe_path("external")
        finally:
            outside.unlink(missing_ok=True)

    def test_path_traversal(self):
        with self.assertRaises((ValueError, PermissionError)):
            self.agent.safe_path("../outside.txt")


if __name__ == "__main__":
    unittest.main()
