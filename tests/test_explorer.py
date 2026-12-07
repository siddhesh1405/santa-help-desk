import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import numpy as np
import pytest
from bson.binary import Binary, BinaryVectorDtype

from test_app import client_for, make_settings
from santa_line.storage import MemoryRepository
from santa_line_ui.projection import atlas_projection, decode_vector, pca_points
from santa_line.storage.facts import make_fact
from test_memory_facts import Cursor

SCOPE = {"phone": "+15555550100", "name": "Priya"}
AUTH = {"Authorization": "Bearer organizer-secret"}


def test_explorer_auth_documents_search_and_assets():
    repo = MemoryRepository()

    async def seed():
        await repo.upsert_person(SCOPE["phone"], SCOPE["name"])
        await repo.set_memory_consent(SCOPE["phone"], SCOPE["name"], True)
        await repo.remember_fact(SCOPE["phone"], SCOPE["name"], "Enjoys hiking", subject="hobby")
        await repo.record_gift(SCOPE["phone"], SCOPE["name"], "Camera", 2024, "received", "workshop_fiction")
        await repo.remember_fact("other-phone", "Priya", "Other caller secret")
    asyncio.run(seed())
    client, _ = client_for(make_settings(enable_memory=True, workshop_demo=True, admin_token="organizer-secret"), repo=repo)
    with client:
        page = client.get("/memories")
        assert page.status_code == 200 and "Memory Explorer" in page.text
        assert "organizer-secret" not in page.text
        assert "frame-ancestors 'none'" in page.headers["Content-Security-Policy"]
        assert client.get("/memories/assets/app.js").status_code == 200
        assert client.post("/api/memory/snapshot", json=SCOPE).status_code == 401
        snapshot = client.post("/api/memory/snapshot", json=SCOPE, headers=AUTH)
        assert snapshot.headers["Cache-Control"] == "no-store"
        assert "Other caller secret" not in snapshot.text
        assert snapshot.json()["gifts"][0]["year"] == 2024
        result = client.post("/api/memory/search", json={**SCOPE, "query": "hiking"}, headers=AUTH).json()
        assert result["mode"] == "keyword" and result["facts"][0]["text"] == "Enjoys hiking"
        assert not client.post("/api/memory/projection", json=SCOPE, headers=AUTH).json()["available"]
        assert client.post("/api/memory/search", json={**SCOPE, "query": "x", "limit": 200}, headers=AUTH).status_code == 422


@pytest.mark.parametrize("memory,admin", [(False, "organizer-secret"), (True, None)])
def test_explorer_disabled_by_default(memory, admin):
    client, _ = client_for(make_settings(enable_memory=memory, admin_token=admin))
    with client:
        assert client.get("/memories").status_code == 404
        assert client.post("/api/memory/snapshot", json=SCOPE, headers=AUTH).status_code == 404


def test_projection_uses_actual_vector_geometry():
    vectors = [[1, .01, 0], [1, 0, 0], [0, 0, 1], [0, .01, 1]]
    points, explained = pca_points(vectors)
    assert np.linalg.norm(np.array(points[0]) - points[1]) < np.linalg.norm(np.array(points[0]) - points[2])
    assert 0 < explained <= 1
    encoded = Binary.from_vector([1, 2, -3], BinaryVectorDtype.INT8)
    assert decode_vector(encoded).tolist() == [1, 2, -3]
    with pytest.raises(ValueError):
        decode_vector([float("nan"), 1])


async def test_generated_embedding_reads_are_scoped_to_live_source_ids():
    facts = [make_fact(SCOPE["phone"], SCOPE["name"], f"Interest {i}") for i in range(3)]
    vectors = [[1, 0, .1], [.9, .1, 0], [0, 1, .2]]
    generated = Mock()
    generated.find.return_value = Cursor([
        {"_id": i, "_autoEmbed": {"text": Binary.from_vector(v, BinaryVectorDtype.FLOAT32)}}
        for i, v in enumerate(vectors)
    ])
    class Internal:
        list_collection_names = AsyncMock(return_value=["index123-generated"])
        def __getitem__(self, name):
            assert name == "index123-generated"
            return generated
    collection = Mock()
    collection.list_search_indexes = AsyncMock(return_value=Cursor([{"id": "index123", "queryable": True}]))
    collection.find.return_value = Cursor([{"_id": i, "fact_key": f.fact_key} for i, f in enumerate(facts)])
    repo = SimpleNamespace(memories=collection, _client={"__mdb_internal_search": Internal()},
                           _filter=lambda phone, name: {"caller_phone": phone, "name_key": name.lower()})
    result = await atlas_projection(repo, SCOPE["phone"], SCOPE["name"], facts)
    assert result["available"] and len(result["points"]) == 3
    scope = collection.find.call_args.args[0]
    assert scope["caller_phone"] == SCOPE["phone"] and scope["name_key"] == "priya"
    assert generated.find.call_args.args[0] == {"_id": {"$in": [0, 1, 2]}}
    assert {p["fact_key"] for p in result["points"]} == {f.fact_key for f in facts}
