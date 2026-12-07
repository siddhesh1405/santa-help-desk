"""Section 5.4 checks run against BOTH app copies; no scaffold skip guard."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError, OperationFailure

from santa_line.memory_service import memory_service
from santa_line.prompts import memory_rules, welcome_greeting
from santa_line.storage import MemoryRepository
from santa_line.storage.facts import make_fact
from santa_line.storage.mongo import MongoRepository
from santa_line.storage.mongo_facts import memory_index_definition
from santa_line.tools import CallContext, execute_tool, tool_definitions

PHONE = "+15555550100"


async def run(ctx, tool, **args):
    return json.loads(await execute_tool(ctx, tool, json.dumps(args)))


async def test_dated_memory_and_forgetting_are_scoped(repo):
    await repo.remember_fact(PHONE, "Priya", "Enjoyed birdwatching", subject="hobby", period="past", year=2025)
    await repo.remember_fact(PHONE, "Priya", "Enjoys cycling", subject="hobby", year=2026)
    await repo.remember_fact(PHONE, "Bob", "Enjoys cycling", subject="hobby")
    await repo.remember_fact("+15555550101", "Priya", "Enjoys cycling", subject="hobby")
    assert len(await repo.list_memories(PHONE, "priya.")) == 2
    assert [f.text for f in await repo.recall_facts(PHONE, "Priya", "cycling")] == ["Enjoys cycling"]
    assert await repo.forget_fact(PHONE, "Priya", "hobby")
    assert await repo.list_memories(PHONE, "Priya") == []
    assert len(await repo.list_memories(PHONE, "Bob")) == 1
    assert len(await repo.list_memories("+15555550101", "Priya")) == 1


async def test_gifts_preserve_year_status_and_source(repo):
    await repo.record_gift(PHONE, "Priya", "Binoculars", 2025, "wished_for", "workshop_fiction")
    await repo.record_gift(PHONE, "Priya", "Binoculars", 2025, "received", "workshop_fiction")
    await repo.record_gift(PHONE, "Priya", "Binoculars", 2026, "wished_for", "workshop_fiction")
    await repo.record_gift(PHONE, "Priya", "Camera", None, "ordered")
    gifts = await repo.gift_history(PHONE, "Priya")
    assert [(g.year, g.status) for g in gifts] == [(2026, "wished_for"), (2025, "received"), (None, "ordered")]
    assert gifts[1].source == "workshop_fiction"
    assert not await repo.gift_history(PHONE, "Bob")


async def test_two_calls_permission_and_recent_history():
    repo = MemoryRepository()
    ctx = CallContext("CA1", PHONE, repo, enable_memory=True, workshop_demo=True)
    assert (await run(ctx, "save_person", name="Priya"))["memory_consent"] is False
    args = {"name": "Priya", "fact": "Enjoys cycling", "subject": "hobby", "period": "current", "year": 2026}
    assert "error" in await run(ctx, "remember_fact", **args)
    await run(ctx, "set_memory_consent", name="Priya", allowed=True)
    assert (await run(ctx, "remember_fact", **args))["remembered"]["source"] == "workshop_fiction"
    await run(ctx, "record_gift", name="Priya", item="Camera", year=2024, status="received")
    returning = CallContext("CA2", PHONE, repo, enable_memory=True, workshop_demo=True)
    saved = await run(returning, "save_person", name="Priya")
    assert saved["returning_caller"] and saved["memory_consent"]
    assert saved["recent_facts"][0]["text"] == "Enjoys cycling"
    assert saved["gift_history"][0]["year"] == 2024
    assert "error" in await run(returning, "recall_facts", name="Bob", query="cycling")
    assert (await run(returning, "recall_facts", name="Priya", query="cycling"))["mode"] == "keyword"
    await run(returning, "set_memory_consent", name="Priya", allowed=False)
    assert "error" in await run(returning, "recall_facts", name="Priya", query="cycling")
    assert (await run(returning, "forget_fact", name="Priya", fact="hobby"))["forgotten"]
    assert not await memory_service(repo).recent_activity(PHONE, "Priya")


async def test_memory_off_and_invalid_arguments():
    ctx = CallContext("CA1", PHONE, MemoryRepository())
    await run(ctx, "save_person", name="Priya")
    assert "remember_fact" not in {t["name"] for t in tool_definitions(helper_available=False)}
    assert "error" in await run(ctx, "set_memory_consent", name="Priya", allowed=True)
    ctx.enable_memory = True
    assert "error" in await run(ctx, "set_memory_consent", name="Priya", allowed="yes")
    await run(ctx, "set_memory_consent", name="Priya", allowed=True)
    assert "error" in await run(ctx, "record_gift", name="Priya", item="Camera", year=True, status="received")
    assert "error" in await run(ctx, "record_gift", name="Priya", item="Camera", year=2025, status="delivered")
    assert not await ctx.repo.gift_history(PHONE, "Priya")


def test_memory_prompt_is_prebuilt_and_conditional():
    assert memory_rules(False, True) == ""
    assert "invent your Christmas history" in memory_rules(True, True)
    assert "invent your Christmas history" not in memory_rules(True, False)
    assert "permission" in welcome_greeting(True)
    assert "permission" not in welcome_greeting(False)


class Cursor:
    def __init__(self, docs):
        self.docs = docs

    def __aiter__(self):
        async def iterate():
            for doc in self.docs:
                yield doc
        return iterate()

    async def to_list(self):
        return self.docs

    def sort(self, *args):
        return self

    def limit(self, n):
        self.docs = self.docs[:n]
        return self


def mongo_stub():
    repo = object.__new__(MongoRepository)
    repo.memories = Mock()
    repo._vector_supported = True
    repo._memory_embed_model = "voyage-4"
    return repo


async def test_checkpoint_remember_upsert_retries_duplicate_and_keeps_identity():
    repo = mongo_stub()
    fact = make_fact(PHONE, "Priya", "Enjoys cycling", subject="hobby", year=2026)
    repo.memories.find_one_and_update = AsyncMock(side_effect=[DuplicateKeyError("race"), fact.model_dump()])
    stored = await repo.remember_fact(PHONE, "Priya", "Enjoys cycling", subject="hobby", year=2026)
    assert stored.text == fact.text
    calls = repo.memories.find_one_and_update.call_args_list
    assert len(calls) == 2 and calls[0] == calls[1]
    query, update = calls[0].args
    assert query == {"caller_phone": PHONE, "name_key": "priya", "fact_key": fact.fact_key}
    assert not (set(update["$set"]) & set(update["$setOnInsert"]))
    assert update["$set"]["year"] == 2026
    assert update["$set"]["text_key"] == "enjoys cycling"
    assert calls[0].kwargs == {"upsert": True, "return_document": ReturnDocument.AFTER}


async def test_checkpoint_vector_query_scopes_and_rechecks_deleted_documents():
    repo = mongo_stub()
    fact = make_fact(PHONE, "Priya", "Enjoys hiking").model_dump()
    repo.memories.aggregate = AsyncMock(return_value=Cursor([{"_id": "deleted", "score": .99}, {"_id": "live", "score": .8}]))
    repo.memories.find = Mock(return_value=Cursor([{**fact, "_id": "live"}]))
    result = await repo._vector_recall(PHONE, "Priya", "outdoors", 5)
    assert len(result) == 1 and result[0].score == .8
    pipeline = repo.memories.aggregate.call_args.args[0]
    vector = pipeline[0]["$vectorSearch"]
    assert vector["query"] == {"text": "outdoors"} and vector["path"] == "text"
    assert "queryVector" not in vector
    assert vector["filter"] == {"caller_phone": PHONE, "name_key": "priya"}
    hydration = repo.memories.find.call_args.args[0]
    assert hydration["caller_phone"] == PHONE and hydration["name_key"] == "priya"


async def test_index_creation_and_plain_mongo_fallback():
    repo = mongo_stub()
    repo._db = SimpleNamespace(gifts=SimpleNamespace(create_index=AsyncMock()))
    repo.memories.create_index = AsyncMock()
    repo.memories.list_search_indexes = AsyncMock(return_value=Cursor([]))
    repo.memories.create_search_index = AsyncMock()
    await repo.init_memory()
    model = repo.memories.create_search_index.call_args.args[0].document
    assert model == {"name": "memories_vector", "type": "vectorSearch", "definition": memory_index_definition("voyage-4")}
    repo._vector_supported = False
    repo.memories.list_search_indexes.side_effect = OperationFailure("unsupported", code=59)
    await repo.init_memory()
    assert not repo._vector_supported


async def test_search_fallback_is_labelled_and_keeps_latest_context():
    repo = MemoryRepository()
    await repo.remember_fact(PHONE, "Priya", "Enjoys hiking", subject="hobby", year=2025)
    await repo.remember_fact(PHONE, "Priya", "Enjoys cycling", subject="hobby", year=2026)
    repo._vector_supported = True
    repo._vector_recall = AsyncMock(side_effect=OperationFailure("index building"))
    result = await memory_service(repo).search(PHONE, "Priya", "hiking")
    assert result["mode"] == "keyword" and result["facts"][0]["score"] is None
    assert result["latest_subject_facts"][0]["text"] == "Enjoys cycling"
    assert result["reason"]
