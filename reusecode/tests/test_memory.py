"""Tests for durable memory: notes, chat transcripts and recall context."""

from __future__ import annotations

from reusecode.memory.store import MemoryStore, SecretLeakError


def test_notes_roundtrip(store: MemoryStore) -> None:
    store.append_note("user prefers FastAPI over Flask")
    store.append_note("chose repo acme/widgets for the dashboard")
    notes = store.recent_notes()
    assert [n["text"] for n in notes] == [
        "user prefers FastAPI over Flask",
        "chose repo acme/widgets for the dashboard",
    ]
    assert all(n["ts"] for n in notes)


def test_recent_notes_respects_limit(store: MemoryStore) -> None:
    for i in range(5):
        store.append_note(f"note {i}")
    assert len(store.recent_notes(limit=2)) == 2


def test_chat_turns_persist_per_session(store: MemoryStore) -> None:
    store.save_chat_turn("sess-1", "user", "hello")
    store.save_chat_turn("sess-1", "assistant", "hi there")
    store.save_chat_turn("sess-2", "user", "other chat")
    history = store.chat_history("sess-1")
    assert [t["role"] for t in history] == ["user", "assistant"]
    assert store.chat_history("sess-2")[0]["content"] == "other chat"
    assert store.chat_history("missing") == []


def test_recall_context_includes_notes(store: MemoryStore) -> None:
    store.append_note("remember this")
    ctx = store.recall_context()
    assert ctx["notes"] and ctx["notes"][-1]["text"] == "remember this"
    assert "recent_ideas" in ctx


def test_message_history_roundtrip(store: MemoryStore) -> None:
    raw = '[{"kind":"request","parts":[]},{"kind":"response","parts":[]}]'
    store.save_message_history("sess-1", raw)
    assert store.load_message_history("sess-1") == raw
    assert store.load_message_history("other") is None


def test_notes_reject_secret_shaped_keys(store: MemoryStore) -> None:
    # The guard inspects payload keys; a note record only has ts/text, so a
    # normal note is fine - but a crafted dict would be rejected.
    import pytest

    with pytest.raises(SecretLeakError):
        store._write_json(store.paths.memory_dir / "bad.json", {"api_key": "x"})
