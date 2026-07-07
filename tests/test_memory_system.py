import json
from pathlib import Path

from leo_memory.database import MemoryStore
from leo_memory.ingest import import_chat_file
from leo_memory.processor import process_conversation
from leo_memory.search import search


def test_import_process_and_search(tmp_path: Path) -> None:
    db_path = tmp_path / "memory.db"
    store = MemoryStore(db_path)
    store.initialize()

    sample = Path(__file__).resolve().parents[1] / "examples" / "sample_chat.json"
    conversation = import_chat_file(store, sample, source="test")
    assert conversation.id is not None

    created = process_conversation(store, conversation.id)
    assert len(created) >= 2

    hits = search(store, "记忆系统")
    assert hits
    assert any(hit.kind == "message" for hit in hits)

    stats = store.stats()
    assert stats["conversations"] == 1
    assert stats["messages"] == 3
    assert stats["memories"] >= 2


def test_idempotent_import_by_external_id(tmp_path: Path) -> None:
    db_path = tmp_path / "memory.db"
    store = MemoryStore(db_path)
    store.initialize()

    payload = {
        "title": "Test",
        "source": "unit",
        "external_id": "same-id",
        "messages": [
            {"role": "user", "content": "hello"},
            {"role": "assistant", "content": "hi"},
        ],
    }
    path = tmp_path / "chat.json"
    path.write_text(json.dumps(payload), encoding="utf-8")

    first = import_chat_file(store, path)
    second = import_chat_file(store, path)
    assert first.id == second.id
    assert store.stats()["conversations"] == 1
