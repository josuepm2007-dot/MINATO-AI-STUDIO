import sqlite3
from datetime import datetime
from pathlib import Path

from app.core.settings import PATHS


DEFAULT_CONVERSATION_TITLE = "Nueva conversación"
MIGRATED_CONVERSATION_TITLE = "Conversación inicial"


class ConversationManager:

    def __init__(self, db_path=None):
        self.db_path = Path(db_path) if db_path else (PATHS["data"] / "minato.db")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_database()

    def _connect(self):
        return sqlite3.connect(self.db_path)

    def init_database(self):
        now = datetime.now().isoformat()

        with self._connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS conversations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)

            db.execute("""
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    conversation_id INTEGER,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    provider TEXT DEFAULT '',
                    model TEXT DEFAULT '',
                    created_at TEXT NOT NULL
                )
            """)

            columns = {
                row[1]
                for row in db.execute("PRAGMA table_info(messages)").fetchall()
            }

            if "conversation_id" not in columns:
                db.execute("ALTER TABLE messages ADD COLUMN conversation_id INTEGER")

            if "model" not in columns:
                db.execute("ALTER TABLE messages ADD COLUMN model TEXT DEFAULT ''")

            orphan_count = db.execute(
                "SELECT COUNT(*) FROM messages WHERE conversation_id IS NULL"
            ).fetchone()[0]

            first_conv = db.execute(
                "SELECT id FROM conversations ORDER BY id ASC LIMIT 1"
            ).fetchone()

            if orphan_count > 0:
                if first_conv is None:
                    cursor = db.execute(
                        "INSERT INTO conversations (title, created_at, updated_at) VALUES (?, ?, ?)",
                        (MIGRATED_CONVERSATION_TITLE, now, now)
                    )
                    target_id = cursor.lastrowid
                else:
                    target_id = first_conv[0]

                db.execute(
                    "UPDATE messages SET conversation_id = ? WHERE conversation_id IS NULL",
                    (target_id,)
                )
            elif first_conv is None:
                db.execute(
                    "INSERT INTO conversations (title, created_at, updated_at) VALUES (?, ?, ?)",
                    (DEFAULT_CONVERSATION_TITLE, now, now)
                )

    def ensure_default_conversation(self):
        with self._connect() as db:
            row = db.execute(
                "SELECT id FROM conversations ORDER BY updated_at DESC, id DESC LIMIT 1"
            ).fetchone()
            if row:
                return row[0]

        created = self.create_conversation(DEFAULT_CONVERSATION_TITLE)
        return created["id"]

    def list_conversations(self):
        with self._connect() as db:
            rows = db.execute("""
                SELECT
                    c.id,
                    c.title,
                    c.created_at,
                    c.updated_at,
                    COUNT(m.id) AS message_count
                FROM conversations c
                LEFT JOIN messages m ON m.conversation_id = c.id
                GROUP BY c.id
                ORDER BY c.updated_at DESC, c.id DESC
            """).fetchall()

        return [
            {
                "id": row[0],
                "title": row[1],
                "created_at": row[2],
                "updated_at": row[3],
                "message_count": row[4],
            }
            for row in rows
        ]

    def get_conversation(self, conversation_id):
        with self._connect() as db:
            row = db.execute(
                "SELECT id, title, created_at, updated_at FROM conversations WHERE id = ?",
                (conversation_id,)
            ).fetchone()

        if not row:
            return None

        return {
            "id": row[0],
            "title": row[1],
            "created_at": row[2],
            "updated_at": row[3],
        }

    def create_conversation(self, title=None):
        clean_title = (title or DEFAULT_CONVERSATION_TITLE).strip()
        if not clean_title:
            raise ValueError("El título de la conversación no puede estar vacío.")

        now = datetime.now().isoformat()
        with self._connect() as db:
            cursor = db.execute(
                "INSERT INTO conversations (title, created_at, updated_at) VALUES (?, ?, ?)",
                (clean_title, now, now)
            )
            conv_id = cursor.lastrowid

        return {
            "id": conv_id,
            "title": clean_title,
            "created_at": now,
            "updated_at": now,
        }

    def rename_conversation(self, conversation_id, new_title):
        clean_title = (new_title or "").strip()
        if not clean_title:
            raise ValueError("El título de la conversación no puede estar vacío.")

        now = datetime.now().isoformat()
        with self._connect() as db:
            cursor = db.execute(
                "UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?",
                (clean_title, now, conversation_id)
            )
            if cursor.rowcount == 0:
                raise ValueError("Conversación no encontrada.")

        return True

    def delete_conversation(self, conversation_id):
        with self._connect() as db:
            db.execute(
                "DELETE FROM messages WHERE conversation_id = ?",
                (conversation_id,)
            )
            cursor = db.execute(
                "DELETE FROM conversations WHERE id = ?",
                (conversation_id,)
            )
            if cursor.rowcount == 0:
                raise ValueError("Conversación no encontrada.")

        return self.ensure_default_conversation()

    def add_message(self, conversation_id, role, content, provider="", model=""):
        if not self.get_conversation(conversation_id):
            raise ValueError("Conversación no encontrada.")

        now = datetime.now().isoformat()
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO messages (conversation_id, role, content, provider, model, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (conversation_id, role, content, provider or "", model or "", now)
            )

            if role == "user":
                row = db.execute(
                    "SELECT title FROM conversations WHERE id = ?",
                    (conversation_id,)
                ).fetchone()
                if row and row[0] == DEFAULT_CONVERSATION_TITLE:
                    first_line = " ".join(content.strip().splitlines()).strip()
                    if first_line:
                        auto_title = first_line[:45] + ("..." if len(first_line) > 45 else "")
                        db.execute(
                            "UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?",
                            (auto_title, now, conversation_id)
                        )
                        return

            db.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ?",
                (now, conversation_id)
            )

    def get_messages(self, conversation_id, limit=None):
        with self._connect() as db:
            if limit is not None:
                rows = db.execute(
                    """
                    SELECT id, conversation_id, role, content, provider, model, created_at
                    FROM (
                        SELECT id, conversation_id, role, content, provider, model, created_at
                        FROM messages
                        WHERE conversation_id = ?
                        ORDER BY id DESC
                        LIMIT ?
                    )
                    ORDER BY id ASC
                    """,
                    (conversation_id, int(limit))
                ).fetchall()
            else:
                rows = db.execute(
                    """
                    SELECT id, conversation_id, role, content, provider, model, created_at
                    FROM messages
                    WHERE conversation_id = ?
                    ORDER BY id ASC
                    """,
                    (conversation_id,)
                ).fetchall()

        return [
            {
                "id": row[0],
                "conversation_id": row[1],
                "role": row[2],
                "content": row[3],
                "provider": row[4] or "",
                "model": row[5] or "",
                "created_at": row[6],
            }
            for row in rows
        ]

    def get_context_messages(self, conversation_id, limit=20):
        messages = self.get_messages(conversation_id, limit=limit)
        return [
            {"role": item["role"], "content": item["content"]}
            for item in messages
        ]
