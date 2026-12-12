import unittest

from app.agents.change_preview import ChangePreview


class TestChangePreview(unittest.TestCase):

    def test_detect_changes(self):
        self.assertTrue(
            ChangePreview.has_changes("A", "B")
        )

    def test_no_changes(self):
        self.assertFalse(
            ChangePreview.has_changes("A", "A")
        )

    def test_generate_diff(self):
        diff = ChangePreview.generate(
            "print('Hola')\n",
            "print('MINATO')\n",
            "test.py"
        )
        self.assertTrue(diff)
        self.assertTrue(any("MINATO" in line for line in diff))


if __name__ == "__main__":
    unittest.main()
