from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from .database import MemoryStore
from .models import Conversation, Message, MessageRole, utc_now

ROLE_ALIASES = {
    "human": MessageRole.USER,
    "user": MessageRole.USER,
    "assistant": MessageRole.ASSISTANT,
    "ai": MessageRole.ASSISTANT,
    "bot": MessageRole.ASSISTANT,
    "system": MessageRole.SYSTEM,
    "tool": MessageRole.TOOL,
}


def _parse_role(value: str) -> MessageRole:
    role = ROLE_ALIASES.get(value.lower())
    if role is None:
        raise ValueError(f"Unsupported message role: {value!r}")
    return role


def _parse_timestamp(value: str | None) -> datetime | None:
    if not value:
        return None
    normalized = value.replace("Z", "+00:00")
    return datetime.fromisoformat(normalized)


def _normalize_payload(payload: dict[str, Any]) -> dict[str, Any]:
    if "messages" in payload:
        return payload

    if "conversation" in payload and isinstance(payload["conversation"], dict):
        merged = dict(payload["conversation"])
        if "messages" in payload:
            merged["messages"] = payload["messages"]
        return merged

    if "transcript" in payload and isinstance(payload["transcript"], list):
        return {
            "title": payload.get("title") or payload.get("name") or "Imported transcript",
            "source": payload.get("source", "cursor"),
            "external_id": payload.get("id") or payload.get("bcId"),
            "messages": payload["transcript"],
        }

    raise ValueError(
        "Unsupported chat format. Expected top-level 'messages' or 'transcript'."
    )


def import_chat_file(store: MemoryStore, path: Path, *, source: str | None = None) -> Conversation:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("Chat file must contain a JSON object.")
    normalized = _normalize_payload(payload)
    return import_chat_payload(store, normalized, source=source or normalized.get("source", "import"))


def import_chat_payload(
    store: MemoryStore,
    payload: dict[str, Any],
    *,
    source: str = "import",
) -> Conversation:
    messages_raw = payload.get("messages")
    if not isinstance(messages_raw, list) or not messages_raw:
        raise ValueError("Chat payload must include a non-empty 'messages' list.")

    external_id = payload.get("external_id") or payload.get("id")
    resolved_source = payload.get("source") or source

    if external_id:
        existing = store.find_conversation_by_external(resolved_source, str(external_id))
        if existing and existing.id is not None:
            return existing

    title = payload.get("title") or _derive_title(messages_raw)
    conversation = store.create_conversation(
        Conversation(
            title=title,
            source=resolved_source,
            external_id=str(external_id) if external_id else None,
            metadata={"imported_at": utc_now().isoformat()},
        )
    )

    for index, item in enumerate(messages_raw):
        if not isinstance(item, dict):
            raise ValueError(f"Message at index {index} must be an object.")
        content = item.get("content") or item.get("text")
        if not content:
            raise ValueError(f"Message at index {index} is missing 'content'.")
        role_value = item.get("role") or item.get("author") or item.get("type") or "user"
        store.add_message(
            Message(
                conversation_id=conversation.id,
                role=_parse_role(str(role_value)),
                content=str(content).strip(),
                sequence=index,
                created_at=_parse_timestamp(item.get("timestamp") or item.get("created_at")),
                metadata={
                    key: value
                    for key, value in item.items()
                    if key not in {"role", "author", "type", "content", "text", "timestamp", "created_at"}
                },
            )
        )

    return conversation


def _derive_title(messages_raw: list[dict[str, Any]]) -> str:
    for item in messages_raw:
        role = str(item.get("role") or item.get("author") or "user").lower()
        content = str(item.get("content") or item.get("text") or "").strip()
        if role in {"user", "human"} and content:
            first_line = content.splitlines()[0]
            return first_line[:80] + ("..." if len(first_line) > 80 else "")
    return f"Conversation {utc_now().date().isoformat()}"
