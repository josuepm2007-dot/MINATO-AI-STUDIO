import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.core.conversations import ConversationManager, DEFAULT_CONVERSATION_TITLE
from app.core.router import AIRouter


class TestConversations(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp.name) / "minato.db"
        self.manager = ConversationManager(self.db_path)

    def tearDown(self):
        self.temp.cleanup()

    def test_default_conversation_created(self):
        convs = self.manager.list_conversations()
        self.assertEqual(len(convs), 1)
        self.assertEqual(convs[0]["title"], DEFAULT_CONVERSATION_TITLE)

    def test_create_rename_and_delete_conversations(self):
        c1 = self.manager.create_conversation("Proyecto Linux")
        self.manager.rename_conversation(c1["id"], "Kernel Debug")

        updated = self.manager.get_conversation(c1["id"])
        self.assertEqual(updated["title"], "Kernel Debug")

        next_id = self.manager.delete_conversation(c1["id"])
        self.assertIsNotNone(self.manager.get_conversation(next_id))
        self.assertIsNone(self.manager.get_conversation(c1["id"]))

    def test_delete_last_conversation_recreates_default(self):
        initial = self.manager.list_conversations()[0]["id"]
        next_id = self.manager.delete_conversation(initial)
        convs = self.manager.list_conversations()
        self.assertEqual(len(convs), 1)
        self.assertEqual(convs[0]["id"], next_id)

    def test_isolated_context_and_provider_model_metadata(self):
        c1 = self.manager.create_conversation("Chat A")
        c2 = self.manager.create_conversation("Chat B")

        self.manager.add_message(c1["id"], "user", "Hola A", "OpenAI", "gpt-4o-mini")
        self.manager.add_message(c1["id"], "assistant", "Resp A", "OpenAI", "gpt-4o-mini")
        self.manager.add_message(c2["id"], "user", "Hola B", "Groq", "llama-3.3-70b-versatile")

        ctx_a = self.manager.get_context_messages(c1["id"])
        ctx_b = self.manager.get_context_messages(c2["id"])

        self.assertEqual(
            ctx_a,
            [
                {"role": "user", "content": "Hola A"},
                {"role": "assistant", "content": "Resp A"},
            ]
        )
        self.assertEqual(ctx_b, [{"role": "user", "content": "Hola B"}])

        msgs_a = self.manager.get_messages(c1["id"])
        self.assertEqual(msgs_a[1]["provider"], "OpenAI")
        self.assertEqual(msgs_a[1]["model"], "gpt-4o-mini")

    def test_auto_title_on_first_user_message(self):
        c = self.manager.create_conversation()
        self.manager.add_message(c["id"], "user", "Analizar arquitectura modular de MINATO")
        conv = self.manager.get_conversation(c["id"])
        self.assertEqual(conv["title"], "Analizar arquitectura modular de MINATO")

    def test_legacy_db_migration_preserves_messages(self):
        legacy_db = Path(self.temp.name) / "legacy.db"
        with sqlite3.connect(legacy_db) as db:
            db.execute("""
                CREATE TABLE messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    role TEXT,
                    content TEXT,
                    provider TEXT,
                    created_at TEXT
                )
            """)
            db.execute(
                "INSERT INTO messages (role, content, provider, created_at) VALUES (?, ?, ?, ?)",
                ("user", "Mensaje antiguo", "OpenAI", "2026-01-01T00:00:00")
            )

        migrated = ConversationManager(legacy_db)
        convs = migrated.list_conversations()
        self.assertEqual(len(convs), 1)
        msgs = migrated.get_messages(convs[0]["id"])
        self.assertEqual(len(msgs), 1)
        self.assertEqual(msgs[0]["content"], "Mensaje antiguo")
        self.assertEqual(msgs[0]["provider"], "OpenAI")

    @patch("app.core.router.load_json")
    def test_router_returns_model_name(self, mock_config):
        mock_config.return_value = {
            "openai": {
                "key": "k",
                "model": "gpt-4o-mini",
                "url": "https://api.openai.com/v1/chat/completions",
                "enabled": True,
                "priority": 1
            }
        }
        router = AIRouter()
        with patch.object(router, "request", return_value="OK"):
            result = router.ask([{"role": "user", "content": "Hola"}])
        self.assertEqual(result["provider"], "openai")
        self.assertEqual(result["model"], "gpt-4o-mini")
        self.assertEqual(result["response"], "OK")


if __name__ == "__main__":
    unittest.main()
