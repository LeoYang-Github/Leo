from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Iterator

from .models import Conversation, Memory, MemoryKind, Message, MessageRole, utc_now

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS conversations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'manual',
    external_id TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_conversations_external
    ON conversations(source, external_id)
    WHERE external_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    sequence INTEGER NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    UNIQUE(conversation_id, sequence)
);

CREATE TABLE IF NOT EXISTS memories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id INTEGER REFERENCES conversations(id) ON DELETE SET NULL,
    source_message_id INTEGER REFERENCES messages(id) ON DELETE SET NULL,
    kind TEXT NOT NULL,
    content TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts USING fts5(
    content,
    role,
    conversation_id UNINDEXED,
    message_id UNINDEXED,
    tokenize = 'trigram'
);

CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(
    content,
    kind,
    memory_id UNINDEXED,
    conversation_id UNINDEXED,
    tokenize = 'trigram'
);
"""


def _iso(dt: datetime | None) -> str:
    value = dt or utc_now()
    return value.astimezone().isoformat()


def _parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value)


class MemoryStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def initialize(self) -> None:
        with self.connect() as conn:
            conn.executescript(SCHEMA)

    def create_conversation(self, conversation: Conversation) -> Conversation:
        now = _iso(utc_now())
        with self.connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO conversations (title, source, external_id, metadata_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    conversation.title,
                    conversation.source,
                    conversation.external_id,
                    json.dumps(conversation.metadata, ensure_ascii=False),
                    now,
                    now,
                ),
            )
            conversation.id = int(cursor.lastrowid)
            conversation.created_at = _parse_iso(now)
            conversation.updated_at = conversation.created_at
            return conversation

    def find_conversation_by_external(self, source: str, external_id: str) -> Conversation | None:
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM conversations
                WHERE source = ? AND external_id = ?
                """,
                (source, external_id),
            ).fetchone()
            return self._row_to_conversation(row) if row else None

    def add_message(self, message: Message) -> Message:
        created_at = _iso(message.created_at)
        with self.connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO messages (conversation_id, role, content, sequence, metadata_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    message.conversation_id,
                    message.role.value,
                    message.content,
                    message.sequence,
                    json.dumps(message.metadata, ensure_ascii=False),
                    created_at,
                ),
            )
            message.id = int(cursor.lastrowid)
            message.created_at = _parse_iso(created_at)
            conn.execute(
                """
                INSERT INTO messages_fts (content, role, conversation_id, message_id)
                VALUES (?, ?, ?, ?)
                """,
                (message.content, message.role.value, message.conversation_id, message.id),
            )
            conn.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ?",
                (_iso(utc_now()), message.conversation_id),
            )
            return message

    def add_memory(self, memory: Memory) -> Memory:
        created_at = _iso(memory.created_at)
        with self.connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO memories (conversation_id, source_message_id, kind, content, metadata_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    memory.conversation_id,
                    memory.source_message_id,
                    memory.kind.value,
                    memory.content,
                    json.dumps(memory.metadata, ensure_ascii=False),
                    created_at,
                ),
            )
            memory.id = int(cursor.lastrowid)
            memory.created_at = _parse_iso(created_at)
            conn.execute(
                """
                INSERT INTO memories_fts (content, kind, memory_id, conversation_id)
                VALUES (?, ?, ?, ?)
                """,
                (memory.content, memory.kind.value, memory.id, memory.conversation_id),
            )
            return memory

    def list_conversations(self, limit: int = 50) -> list[Conversation]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT c.*, COUNT(m.id) AS message_count
                FROM conversations c
                LEFT JOIN messages m ON m.conversation_id = c.id
                GROUP BY c.id
                ORDER BY c.updated_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            results: list[Conversation] = []
            for row in rows:
                conversation = self._row_to_conversation(row)
                conversation.metadata["message_count"] = row["message_count"]
                results.append(conversation)
            return results

    def get_conversation(self, conversation_id: int) -> Conversation | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM conversations WHERE id = ?",
                (conversation_id,),
            ).fetchone()
            return self._row_to_conversation(row) if row else None

    def list_messages(self, conversation_id: int) -> list[Message]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM messages
                WHERE conversation_id = ?
                ORDER BY sequence ASC, id ASC
                """,
                (conversation_id,),
            ).fetchall()
            return [self._row_to_message(row) for row in rows]

    def list_memories(self, conversation_id: int | None = None, limit: int = 100) -> list[Memory]:
        query = "SELECT * FROM memories"
        params: list[object] = []
        if conversation_id is not None:
            query += " WHERE conversation_id = ?"
            params.append(conversation_id)
        query += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        with self.connect() as conn:
            rows = conn.execute(query, params).fetchall()
            return [self._row_to_memory(row) for row in rows]

    def stats(self) -> dict[str, int]:
        with self.connect() as conn:
            conversations = conn.execute("SELECT COUNT(*) FROM conversations").fetchone()[0]
            messages = conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
            memories = conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
            return {
                "conversations": int(conversations),
                "messages": int(messages),
                "memories": int(memories),
            }

    def _row_to_conversation(self, row: sqlite3.Row) -> Conversation:
        return Conversation(
            id=row["id"],
            title=row["title"],
            source=row["source"],
            external_id=row["external_id"],
            metadata=json.loads(row["metadata_json"]),
            created_at=_parse_iso(row["created_at"]),
            updated_at=_parse_iso(row["updated_at"]),
        )

    def _row_to_message(self, row: sqlite3.Row) -> Message:
        return Message(
            id=row["id"],
            conversation_id=row["conversation_id"],
            role=MessageRole(row["role"]),
            content=row["content"],
            sequence=row["sequence"],
            metadata=json.loads(row["metadata_json"]),
            created_at=_parse_iso(row["created_at"]),
        )

    def _row_to_memory(self, row: sqlite3.Row) -> Memory:
        return Memory(
            id=row["id"],
            conversation_id=row["conversation_id"],
            source_message_id=row["source_message_id"],
            kind=MemoryKind(row["kind"]),
            content=row["content"],
            metadata=json.loads(row["metadata_json"]),
            created_at=_parse_iso(row["created_at"]),
        )
