import pytest

from nova.memory.conversations import ConversationStore
from nova.memory.store import (
    MAX_CONTENT_CHARS,
    MemoryStore,
    MemoryValidationError,
    SecretRejected,
)


async def test_add_list_update_delete(sessions):
    store = MemoryStore(sessions)
    item = await store.add("I prefer short answers", kind="preference")
    assert item.id > 0
    assert item.kind == "preference"

    assert [i.content for i in await store.list()] == ["I prefer short answers"]
    updated = await store.update(item.id, "I prefer very short answers")
    assert updated is not None
    assert updated.content == "I prefer very short answers"
    assert await store.update(9999, "nothing") is None

    assert await store.delete(item.id) is True
    assert await store.delete(item.id) is False
    assert await store.list() == []


async def test_list_filters_by_kind(sessions):
    store = MemoryStore(sessions)
    await store.add("likes tea", kind="preference")
    await store.add("project uses Python", kind="project")
    assert [i.content for i in await store.list(kind="project")] == ["project uses Python"]


async def test_invalid_input_is_rejected(sessions):
    store = MemoryStore(sessions)
    with pytest.raises(MemoryValidationError):
        await store.add("   ")
    with pytest.raises(MemoryValidationError):
        await store.add("x" * (MAX_CONTENT_CHARS + 1))
    with pytest.raises(MemoryValidationError):
        await store.add("fine", kind="nonsense")


async def test_secrets_are_refused_on_add_and_update(sessions):
    store = MemoryStore(sessions)
    with pytest.raises(SecretRejected):
        await store.add("my key is sk-abcdefghijklmnopqrstuvwx")
    item = await store.add("safe note")
    with pytest.raises(SecretRejected):
        await store.update(item.id, "password = correcthorsebattery")
    assert [i.content for i in await store.list()] == ["safe note"]


async def test_relevant_ranks_by_shared_words(sessions):
    store = MemoryStore(sessions)
    await store.add("favorite tea is green tea")
    await store.add("the project database is SQLite")
    await store.add("unrelated note about hiking")

    assert await store.relevant("what tea do I like") == ["favorite tea is green tea"]
    assert await store.relevant("project database tea") == [
        "the project database is SQLite",
        "favorite tea is green tea",
    ]
    assert await store.relevant("zzz qqq") == []
    assert await store.relevant("a b") == []  # words shorter than 3 characters are ignored


async def test_relevant_respects_limit(sessions):
    store = MemoryStore(sessions)
    for number in range(4):
        await store.add(f"tea note {number}")
    assert len(await store.relevant("tea", limit=2)) == 2


async def test_conversation_history_round_trip(sessions):
    log = ConversationStore(sessions)
    await log.add("c1", "user", "first")
    await log.add("c1", "assistant", "second")
    await log.add("c1", "user", "third")
    await log.add("c2", "user", "other conversation")

    assert await log.recent("c1") == [("user", "first"), ("assistant", "second"), ("user", "third")]
    assert await log.recent("c1", limit=2) == [("assistant", "second"), ("user", "third")]


async def test_conversation_redacts_secrets_and_validates_role(sessions):
    log = ConversationStore(sessions)
    await log.add("c1", "user", "use sk-abcdefghijklmnopqrstuvwx please")
    assert await log.recent("c1") == [("user", "use [REDACTED] please")]
    with pytest.raises(ValueError):
        await log.add("c1", "system", "nope")


async def test_conversation_clear(sessions):
    log = ConversationStore(sessions)
    await log.add("c1", "user", "a")
    await log.add("c1", "assistant", "b")
    assert await log.clear("c1") == 2
    assert await log.recent("c1") == []
    assert await log.clear("c1") == 0
