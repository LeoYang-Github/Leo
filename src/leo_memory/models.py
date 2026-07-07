from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class MessageRole(str, Enum):
    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"
    TOOL = "tool"


class MemoryKind(str, Enum):
    SUMMARY = "summary"
    FACT = "fact"
    PREFERENCE = "preference"
    TOPIC = "topic"


@dataclass
class Conversation:
    title: str
    source: str = "manual"
    external_id: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    id: int | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass
class Message:
    role: MessageRole
    content: str
    conversation_id: int | None = None
    sequence: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)
    id: int | None = None
    created_at: datetime | None = None


@dataclass
class Memory:
    kind: MemoryKind
    content: str
    conversation_id: int | None = None
    source_message_id: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    id: int | None = None
    created_at: datetime | None = None


@dataclass
class SearchHit:
    kind: str
    record_id: int
    conversation_id: int | None
    title: str | None
    snippet: str
    score: float
    role: str | None = None
