from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .database import MemoryStore
from .ingest import import_chat_file
from .models import Conversation, Memory, MemoryKind, Message, MessageRole
from .processor import process_all, process_conversation
from .search import search

DEFAULT_DB = Path.home() / ".leo" / "memory.db"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="leo-memory",
        description="Store, process, and search your AI chat history locally.",
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=DEFAULT_DB,
        help=f"SQLite database path (default: {DEFAULT_DB})",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    init_parser = subparsers.add_parser("init", help="Create or upgrade the local database.")
    init_parser.set_defaults(func=cmd_init)

    import_parser = subparsers.add_parser("import", help="Import a JSON chat export.")
    import_parser.add_argument("path", type=Path, help="Path to a JSON chat file.")
    import_parser.add_argument("--source", default="import", help="Source label stored with the conversation.")
    import_parser.add_argument(
        "--process",
        action="store_true",
        help="Extract summaries, topics, and preferences after import.",
    )
    import_parser.set_defaults(func=cmd_import)

    add_parser = subparsers.add_parser("add", help="Append one message to a conversation.")
    add_parser.add_argument("--conversation-id", type=int, required=True)
    add_parser.add_argument("--role", choices=[role.value for role in MessageRole], required=True)
    add_parser.add_argument("--content", required=True)
    add_parser.set_defaults(func=cmd_add)

    list_parser = subparsers.add_parser("list", help="List stored conversations.")
    list_parser.add_argument("--limit", type=int, default=20)
    list_parser.set_defaults(func=cmd_list)

    show_parser = subparsers.add_parser("show", help="Show one conversation and its messages.")
    show_parser.add_argument("conversation_id", type=int)
    show_parser.add_argument("--json", action="store_true", help="Print raw JSON.")
    show_parser.set_defaults(func=cmd_show)

    search_parser = subparsers.add_parser("search", help="Full-text search across messages and memories.")
    search_parser.add_argument("query")
    search_parser.add_argument("--limit", type=int, default=20)
    search_parser.set_defaults(func=cmd_search)

    process_parser = subparsers.add_parser(
        "process",
        help="Extract summaries, topics, and preferences from stored chats.",
    )
    process_parser.add_argument("--conversation-id", type=int, help="Process one conversation only.")
    process_parser.set_defaults(func=cmd_process)

    memories_parser = subparsers.add_parser("memories", help="List extracted semantic memories.")
    memories_parser.add_argument("--conversation-id", type=int)
    memories_parser.add_argument("--kind", choices=[kind.value for kind in MemoryKind])
    memories_parser.add_argument("--limit", type=int, default=50)
    memories_parser.set_defaults(func=cmd_memories)

    stats_parser = subparsers.add_parser("stats", help="Show database statistics.")
    stats_parser.set_defaults(func=cmd_stats)

    context_parser = subparsers.add_parser(
        "context",
        help="Build a prompt context block from relevant memories and messages.",
    )
    context_parser.add_argument("query")
    context_parser.add_argument("--limit", type=int, default=8)
    context_parser.set_defaults(func=cmd_context)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    store = MemoryStore(args.db)
    store.initialize()
    return int(args.func(args, store))


def cmd_init(args: argparse.Namespace, store: MemoryStore) -> int:
    store.initialize()
    print(f"Initialized database at {store.db_path}")
    return 0


def cmd_import(args: argparse.Namespace, store: MemoryStore) -> int:
    conversation = import_chat_file(store, args.path, source=args.source)
    if args.process and conversation.id is not None:
        created = process_conversation(store, conversation.id)
        print(
            f"Imported conversation #{conversation.id} ({conversation.title}); "
            f"extracted {len(created)} memories."
        )
    else:
        print(f"Imported conversation #{conversation.id} ({conversation.title})")
    return 0


def cmd_add(args: argparse.Namespace, store: MemoryStore) -> int:
    conversation = store.get_conversation(args.conversation_id)
    if conversation is None:
        print(f"Conversation #{args.conversation_id} not found.", file=sys.stderr)
        return 1

    messages = store.list_messages(args.conversation_id)
    message = store.add_message(
        Message(
            conversation_id=args.conversation_id,
            role=MessageRole(args.role),
            content=args.content,
            sequence=len(messages),
        )
    )
    print(f"Added message #{message.id} to conversation #{args.conversation_id}")
    return 0


def cmd_list(args: argparse.Namespace, store: MemoryStore) -> int:
    conversations = store.list_conversations(limit=args.limit)
    if not conversations:
        print("No conversations stored yet.")
        return 0

    for conversation in conversations:
        count = conversation.metadata.get("message_count", 0)
        updated = conversation.updated_at.isoformat() if conversation.updated_at else "-"
        print(f"[{conversation.id}] {conversation.title} ({count} messages, {updated})")
    return 0


def cmd_show(args: argparse.Namespace, store: MemoryStore) -> int:
    conversation = store.get_conversation(args.conversation_id)
    if conversation is None:
        print(f"Conversation #{args.conversation_id} not found.", file=sys.stderr)
        return 1

    messages = store.list_messages(args.conversation_id)
    if args.json:
        payload = {
            "conversation": {
                "id": conversation.id,
                "title": conversation.title,
                "source": conversation.source,
                "external_id": conversation.external_id,
                "metadata": conversation.metadata,
            },
            "messages": [
                {
                    "id": message.id,
                    "role": message.role.value,
                    "content": message.content,
                    "sequence": message.sequence,
                }
                for message in messages
            ],
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    print(f"#{conversation.id} {conversation.title}")
    print(f"source={conversation.source} messages={len(messages)}")
    print("-" * 60)
    for message in messages:
        print(f"{message.role.value}: {message.content}")
        print()
    return 0


def cmd_search(args: argparse.Namespace, store: MemoryStore) -> int:
    hits = search(store, args.query, limit=args.limit)
    if not hits:
        print("No matches.")
        return 0

    for hit in hits:
        title = hit.title or "untitled"
        print(
            f"[{hit.kind}#{hit.record_id}] conv={hit.conversation_id} "
            f"score={hit.score:.2f} title={title}"
        )
        print(f"  {hit.snippet}")
    return 0


def cmd_process(args: argparse.Namespace, store: MemoryStore) -> int:
    if args.conversation_id is not None:
        created = process_conversation(store, args.conversation_id)
        print(f"Extracted {len(created)} memories for conversation #{args.conversation_id}.")
        return 0

    total = process_all(store)
    print(f"Extracted {total} memories across all conversations.")
    return 0


def cmd_memories(args: argparse.Namespace, store: MemoryStore) -> int:
    memories = store.list_memories(conversation_id=args.conversation_id, limit=args.limit)
    if args.kind:
        memories = [memory for memory in memories if memory.kind.value == args.kind]

    if not memories:
        print("No memories found.")
        return 0

    for memory in memories:
        print(f"[{memory.kind.value}#{memory.id}] conv={memory.conversation_id}")
        print(f"  {memory.content}")
    return 0


def cmd_stats(args: argparse.Namespace, store: MemoryStore) -> int:
    stats = store.stats()
    print(f"leo-memory v{__version__}")
    print(f"database: {store.db_path}")
    print(f"conversations: {stats['conversations']}")
    print(f"messages: {stats['messages']}")
    print(f"memories: {stats['memories']}")
    return 0


def cmd_context(args: argparse.Namespace, store: MemoryStore) -> int:
    hits = search(store, args.query, limit=args.limit)
    if not hits:
        print("No relevant context found.")
        return 0

    print("# Relevant memory context")
    print()
    for hit in hits:
        label = hit.kind
        if hit.role:
            label = f"{hit.kind}/{hit.role}"
        print(f"- ({label}) {hit.snippet}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
