from __future__ import annotations

import re

from .database import MemoryStore
from .models import Memory, MemoryKind, MessageRole

PREFERENCE_PATTERNS = (
    re.compile(r"(?:我|用户)?(?:希望|想要| prefer|需要|要求|总是|务必|不要)(.{4,120})", re.IGNORECASE),
    re.compile(r"(?:always|never|must|should not)\s+(.{4,120})", re.IGNORECASE),
)


def process_conversation(store: MemoryStore, conversation_id: int) -> list[Memory]:
    messages = store.list_messages(conversation_id)
    if not messages:
        return []

    created: list[Memory] = []
    created.extend(_replace_summary(store, conversation_id, messages))
    created.extend(_extract_topics(store, conversation_id, messages))
    created.extend(_extract_preferences(store, conversation_id, messages))
    return created


def process_all(store: MemoryStore) -> int:
    total = 0
    for conversation in store.list_conversations(limit=10_000):
        if conversation.id is None:
            continue
        total += len(process_conversation(store, conversation.id))
    return total


def _replace_summary(store: MemoryStore, conversation_id: int, messages) -> list[Memory]:
    existing = [
        memory
        for memory in store.list_memories(conversation_id=conversation_id, limit=1000)
        if memory.kind == MemoryKind.SUMMARY
    ]
    summary = _build_summary(messages)
    if existing:
        return []

    memory = store.add_memory(
        Memory(
            conversation_id=conversation_id,
            kind=MemoryKind.SUMMARY,
            content=summary,
            metadata={"message_count": len(messages)},
        )
    )
    return [memory]


def _build_summary(messages) -> str:
    user_messages = [message.content for message in messages if message.role == MessageRole.USER]
    assistant_messages = [
        message.content for message in messages if message.role == MessageRole.ASSISTANT
    ]
    opening = user_messages[0][:160] if user_messages else "Empty conversation"
    if len(opening) == 160:
        opening += "..."
    return (
        f"共 {len(messages)} 条消息（用户 {len(user_messages)} / 助手 {len(assistant_messages)}）。"
        f" 起始话题：{opening}"
    )


def _extract_topics(store: MemoryStore, conversation_id: int, messages) -> list[Memory]:
    existing_topics = {
        memory.content
        for memory in store.list_memories(conversation_id=conversation_id, limit=1000)
        if memory.kind == MemoryKind.TOPIC
    }
    created: list[Memory] = []
    for message in messages:
        if message.role != MessageRole.USER:
            continue
        for line in message.content.splitlines():
            cleaned = line.strip(" #-*\t")
            if not cleaned or len(cleaned) < 8:
                continue
            if cleaned.endswith("?") or cleaned.endswith("？"):
                topic = cleaned.rstrip("?？")
                if topic in existing_topics:
                    continue
                memory = store.add_memory(
                    Memory(
                        conversation_id=conversation_id,
                        source_message_id=message.id,
                        kind=MemoryKind.TOPIC,
                        content=topic,
                    )
                )
                existing_topics.add(topic)
                created.append(memory)
    return created


def _extract_preferences(store: MemoryStore, conversation_id: int, messages) -> list[Memory]:
    existing = {
        memory.content
        for memory in store.list_memories(conversation_id=conversation_id, limit=1000)
        if memory.kind == MemoryKind.PREFERENCE
    }
    created: list[Memory] = []
    for message in messages:
        if message.role != MessageRole.USER:
            continue
        for pattern in PREFERENCE_PATTERNS:
            for match in pattern.finditer(message.content):
                preference = match.group(0).strip()
                if preference in existing or len(preference) < 6:
                    continue
                memory = store.add_memory(
                    Memory(
                        conversation_id=conversation_id,
                        source_message_id=message.id,
                        kind=MemoryKind.PREFERENCE,
                        content=preference,
                    )
                )
                existing.add(preference)
                created.append(memory)
    return created
