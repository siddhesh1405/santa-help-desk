"""Strict live check: never accept keyword fallback as evidence of vector support."""

import asyncio
import os
import time
import uuid

import pytest

from santa_line.storage.mongo import MongoRepository
from santa_line.storage.mongo_facts import index_matches
from santa_line_infra.ephemeral import resolve_test_uri
from dotenv import load_dotenv
from conftest import cleanup_test_database

pytestmark = [pytest.mark.atlas, pytest.mark.timeout(600)]


async def test_atlas_autoembedding_create_query_and_delete(request):
    if not request.config.getoption("--run-atlas"):
        pytest.skip("Live Atlas check: make test-atlas provisions/reuses an ephemeral cluster automatically")
    load_dotenv()
    uri = await asyncio.to_thread(resolve_test_uri, auto_provision=True)
    db = "santa_line_vector_test_" + uuid.uuid4().hex[:12]
    repo = MongoRepository(uri, db, enable_memory=True,
                           memory_embed_model=os.environ.get("MEMORY_EMBED_MODEL", "voyage-4"))
    try:
        await repo.init()
        assert repo._vector_supported, "Atlas rejected autoEmbed/create_search_index; fallback is not a passing result"
        await repo.remember_fact("test-phone", "Test", "Enjoys photographing birds in forests", subject="hobby")
        await repo.remember_fact("other-phone", "Test", "Enjoys photographing birds in forests", subject="hobby")
        await repo.remember_fact("test-phone", "Other", "Enjoys photographing birds in forests", subject="hobby")
        deadline = time.monotonic() + 180
        result = []
        while time.monotonic() < deadline:
            indexes = await (await repo.memories.list_search_indexes(name="memories_vector")).to_list()
            if indexes and indexes[0].get("queryable"):
                assert index_matches(indexes[0], repo._memory_embed_model)
                result = await repo._vector_recall("test-phone", "Test", "wildlife camera outdoors", 5)
                if result:
                    break
            await asyncio.sleep(5)
        assert result, "Index/embeddings did not become queryable within 180 seconds"
        assert len(result) == 1 and result[0].score is not None
        assert result[0].caller_phone == "test-phone" and result[0].name_key == "test"
        assert await repo.forget_fact("test-phone", "Test", "hobby")
        assert not await repo._vector_recall("test-phone", "Test", "wildlife camera outdoors", 5)
    finally:
        try:
            await cleanup_test_database(repo, db)
        finally:
            await repo.close()
