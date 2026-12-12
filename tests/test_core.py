import unittest

from app.agents.coder import CodingAgent
from app.core.router import AIRouter
from app.workspace.rollback import RollbackManager


class TestMinatoCore(unittest.TestCase):

    def test_agent(self):
        self.assertTrue(callable(CodingAgent))

    def test_router(self):
        self.assertTrue(callable(AIRouter))

    def test_rollback(self):
        self.assertTrue(callable(RollbackManager))


if __name__ == "__main__":
    unittest.main()
