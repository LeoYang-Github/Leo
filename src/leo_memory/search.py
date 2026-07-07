from __future__ import annotations

import sqlite3

from .database import MemoryStore
from .models import SearchHit


def search(store: MemoryStore, query: str, *, limit: int = 20) -> list[SearchHit]:
    query = query.strip()
    if not query:
        return []

    fts_query = _to_fts_query(query)
    hits: list[SearchHit] = []

    with store.connect() as conn:
        hits.extend(_search_messages(conn, fts_query, limit))
        hits.extend(_search_memories(conn, fts_query, limit))

    hits.sort(key=lambda item: item.score, reverse=True)
    return hits[:limit]


def _to_fts_query(query: str) -> str:
    stripped = query.strip()
    if not stripped:
        return query
    if " " in stripped:
        tokens = [token for token in stripped.split() if token]
        return " OR ".join(f'"{token}"' for token in tokens)
    return f'"{stripped}"'


def _search_messages(conn: sqlite3.Connection, fts_query: str, limit: int) -> list[SearchHit]:
    rows = conn.execute(
        """
        SELECT
            m.message_id AS record_id,
            m.conversation_id,
            c.title,
            m.role,
            snippet(messages_fts, 0, '[', ']', '…', 12) AS snippet,
            bm25(messages_fts) AS score
        FROM messages_fts m
        JOIN conversations c ON c.id = m.conversation_id
        WHERE messages_fts MATCH ?
        ORDER BY score
        LIMIT ?
        """,
        (fts_query, limit),
    ).fetchall()

    return [
        SearchHit(
            kind="message",
            record_id=row["record_id"],
            conversation_id=row["conversation_id"],
            title=row["title"],
            snippet=row["snippet"],
            score=float(-row["score"]),
            role=row["role"],
        )
        for row in rows
    ]


def _search_memories(conn: sqlite3.Connection, fts_query: str, limit: int) -> list[SearchHit]:
    rows = conn.execute(
        """
        SELECT
            m.memory_id AS record_id,
            m.conversation_id,
            c.title,
            m.kind AS role,
            snippet(memories_fts, 0, '[', ']', '…', 12) AS snippet,
            bm25(memories_fts) AS score
        FROM memories_fts m
        LEFT JOIN conversations c ON c.id = m.conversation_id
        WHERE memories_fts MATCH ?
        ORDER BY score
        LIMIT ?
        """,
        (fts_query, limit),
    ).fetchall()

    return [
        SearchHit(
            kind="memory",
            record_id=row["record_id"],
            conversation_id=row["conversation_id"],
            title=row["title"],
            snippet=row["snippet"],
            score=float(-row["score"]),
            role=row["role"],
        )
        for row in rows
    ]
