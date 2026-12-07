import asyncio
import json
from uuid import uuid4

import httpx
from openai import AsyncOpenAI
import pytest

from test_app import client_for, make_settings
from santa_line.storage import MemoryRepository
from santa_line.storage.models import normalize_key
from santa_line.memory_service import memory_service
from santa_line_infra.demo_history import (
    DemoError, DemoService, Extraction, History, HistoryGenerator, annotate_history,
    historical_years, validate_evidence,
)

PHONE, NAME = "+15555550100", "Priya"
SCOPE = {"phone": PHONE, "name": NAME}
AUTH = {"Authorization": "Bearer demo-admin"}


class SyntheticGenerator:
    """Deterministic LLM stand-in for endpoint and real-browser tests."""
    def __init__(self):
        self.history_calls = self.extraction_calls = 0
        self.bad_source = False
        self.years = historical_years()

    async def conversations(self, theme, years):
        self.history_calls += 1
        self.years = years
        hobbies = ["birdwatching", "hiking", "cycling"]
        verbs = ["wished for", "ordered", "received"]
        return History.model_validate({"conversations": [
            {"year": year, "messages": [
                {"role": "santa", "text": "What are you enjoying these days?"},
                {"role": "caller", "text": f"I enjoy {hobbies[i]}."},
                {"role": "santa", "text": "Tell me about a gift."},
                {"role": "caller", "text": f"I {verbs[i]} a camera in {year}."},
            ]} for i, year in enumerate(years)]})

    async def extract(self, conversations):
        self.extraction_calls += 1
        facts = [{"quote": c["messages"][1]["text"], "subject": "hobby",
                  "source_message_id": c["messages"][1]["id"]} for c in conversations]
        if self.bad_source:
            facts[0]["source_message_id"] = "another-message"
        return Extraction.model_validate({"facts": facts, "gifts": [
            {"quote": c["messages"][3]["text"], "item": "a camera", "year": c["year"],
             "status": ["wished_for", "ordered", "received"][i], "source_message_id": c["messages"][3]["id"]}
            for i, c in enumerate(conversations)]})


async def setup_service(repo=None, generator=None):
    repo = repo or MemoryRepository()
    await repo.upsert_person(PHONE, NAME)
    await repo.set_memory_consent(PHONE, NAME, True)
    settings = make_settings(enable_memory=True, workshop_demo=True)
    return DemoService(repo, settings, normalize_key, generator=generator or SyntheticGenerator())


async def collect(service, batch_id=None, **kwargs):
    return [e async for e in service.events(PHONE, NAME, batch_id or str(uuid4()), "surprise", **kwargs)]


async def test_two_stages_preserve_evidence_and_idempotent_replay():
    service = await setup_service()
    batch_id = str(uuid4())
    events = await collect(service, batch_id)
    assert [e["stage"] for e in events if e["type"] == "stage"] == ["generating", "extracting", "saving"]
    assert events[-1]["type"] == "complete" and events[-1]["saved"] == {"facts": 3, "gifts": 3}
    facts = await service.repo.list_memories(PHONE, NAME)
    assert {f.year for f in facts} == set(historical_years())
    assert all(f.batch_id == batch_id and f.period == "past" and f.source_message_ids for f in facts)
    assert all(f.source == "workshop_fiction" for f in facts)
    assert {g.status for g in await service.repo.gift_history(PHONE, NAME)} == {"received", "ordered", "wished_for"}
    replay = await collect(service, batch_id)
    assert replay[-1]["reused"] is True
    assert service.generator.history_calls == service.generator.extraction_calls == 1
    assert len(await service.repo.list_memories(PHONE, NAME)) == 3


async def test_bad_extraction_writes_no_facts_and_retry_reuses_conversations():
    generator = SyntheticGenerator()
    generator.bad_source = True
    service = await setup_service(generator=generator)
    batch_id = str(uuid4())
    assert (await collect(service, batch_id))[-1]["type"] == "error"
    assert not await service.repo.list_memories(PHONE, NAME)
    assert not await service.repo.gift_history(PHONE, NAME)
    generator.bad_source = False
    assert (await collect(service, batch_id))[-1]["type"] == "complete"
    assert generator.history_calls == 1 and generator.extraction_calls == 2


async def test_partial_storage_retry_after_service_restart_does_not_repeat_llm_calls():
    class FailsOnce(MemoryRepository):
        attempts = 0
        async def remember_fact(self, *args, **kwargs):
            self.attempts += 1
            if self.attempts == 2:
                raise ConnectionError("synthetic storage failure")
            return await super().remember_fact(*args, **kwargs)
    service = await setup_service(FailsOnce())
    batch_id = str(uuid4())
    assert (await collect(service, batch_id))[-1]["type"] == "error"
    assert len(await service.repo.list_memories(PHONE, NAME)) == 1
    restarted = await setup_service(service.repo)
    assert (await collect(restarted, batch_id))[-1]["type"] == "complete"
    assert restarted.generator.history_calls == restarted.generator.extraction_calls == 0
    assert len(await service.repo.list_memories(PHONE, NAME)) == 3


async def test_gift_status_must_match_exact_caller_evidence():
    generator = SyntheticGenerator()
    history = annotate_history(await generator.conversations("surprise", historical_years()), historical_years())
    extraction = await generator.extract(history)
    extraction.gifts[0].status = "received"  # Source only says wished for.
    with pytest.raises(DemoError, match="disagreed"):
        validate_evidence(extraction, history)
    extraction = await generator.extract(history)
    extraction.facts[0].source_message_id = "c0-m0"  # Santa's question isn't a caller fact.
    with pytest.raises(DemoError, match="caller-message"):
        validate_evidence(extraction, history)


async def test_only_one_job_per_normalized_caller_and_clear_waits():
    service = await setup_service()
    running = service.events(PHONE, NAME, str(uuid4()), "surprise")
    assert (await anext(running))["stage"] == "generating"
    duplicate = [e async for e in service.events(PHONE, "priya.", str(uuid4()), "surprise")]
    assert duplicate[-1]["type"] == "error"
    with pytest.raises(DemoError, match="Wait"):
        await service.clear(PHONE, NAME)
    await running.aclose()
    assert not service.active


async def test_permission_and_batch_limit_are_enforced():
    service = await setup_service()
    await service.repo.set_memory_consent(PHONE, NAME, False)
    assert (await collect(service))[-1]["type"] == "error"
    assert service.generator.history_calls == 0
    await service.repo.set_memory_consent(PHONE, NAME, True)
    for _ in range(3):
        assert (await collect(service))[-1]["type"] == "complete"
    assert (await collect(service))[-1]["type"] == "error"
    assert service.generator.history_calls == 3


async def test_batch_namespacing_and_reset_preserve_caller_and_other_tenant_data(repo):
    years = historical_years()
    batch_id = str(uuid4())
    # Exact content/year collisions must not overwrite existing records or provenance.
    original = await repo.remember_fact(PHONE, NAME, "I enjoy birdwatching.", subject="hobby", period="past", year=years[0])
    await repo.record_gift(PHONE, NAME, "a camera", years[0], "received", "caller_reported")
    generated = await repo.remember_fact(PHONE, NAME, original.text, subject="hobby", period="past", year=years[0],
                                         batch_id=batch_id, source="workshop_fiction", source_message_ids=["c0-m1"])
    await repo.record_gift(PHONE, NAME, "a camera", years[0], "wished_for", "workshop_fiction", batch_id=batch_id)
    await repo.remember_fact("other-phone", NAME, "Other caller fact", batch_id=batch_id, source="workshop_fiction")
    await repo.save_demo_batch(PHONE, NAME, {"batch_id": batch_id, "status": "complete", "theme": "surprise",
                                           "created_at": "2026-11-18T00:00:00Z", "conversations": [{"fictional": True}]})
    assert original.fact_key != generated.fact_key
    assert (await repo.get_demo_batch(PHONE, NAME, batch_id))["status"] == "complete"
    assert await repo.get_demo_batch("other-phone", NAME, batch_id) is None
    assert await repo.clear_demo_history(PHONE, NAME) == {"facts": 1, "gifts": 1}
    assert [f.fact_key for f in await repo.list_memories(PHONE, NAME)] == [original.fact_key]
    assert (await repo.gift_history(PHONE, NAME))[0].status == "received"
    assert len(await repo.list_memories("other-phone", NAME)) == 1
    assert (await repo.get_demo_batch(PHONE, NAME, batch_id))["status"] == "cleared"
    assert not await repo.list_demo_batches(PHONE, NAME)


async def test_cleared_request_id_cannot_resurrect_and_real_facts_take_precedence():
    service = await setup_service()
    await service.repo.remember_fact(PHONE, NAME, "My current hobby is pottery", subject="hobby")
    batch_id = str(uuid4())
    await collect(service, batch_id)
    result = await memory_service(service.repo).search(PHONE, NAME, "hiking")
    assert result["latest_subject_facts"][0]["text"] == "My current hobby is pottery"
    await service.clear(PHONE, NAME)
    assert (await collect(service, batch_id))[-1]["type"] == "error"
    assert len(await service.repo.list_memories(PHONE, NAME)) == 1


def test_authenticated_api_progress_snapshot_and_reset():
    repo = MemoryRepository()
    asyncio.run(repo.upsert_person(PHONE, NAME))
    asyncio.run(repo.set_memory_consent(PHONE, NAME, True))
    client, _ = client_for(make_settings(enable_memory=True, workshop_demo=True, admin_token="demo-admin"), repo=repo)
    client.app.state.demo_service.generator = SyntheticGenerator()
    batch_id = str(uuid4())
    body = {**SCOPE, "batch_id": batch_id, "theme": "surprise"}
    with client:
        assert client.post("/api/memory/demo/generate", json=body).status_code == 401
        assert client.post("/api/memory/demo/generate", json={**body, "batch_id": "invalid"}, headers=AUTH).status_code == 422
        result = client.post("/api/memory/demo/generate", json=body, headers=AUTH)
        assert result.headers["Cache-Control"] == "no-store"
        assert "application/x-ndjson" in result.headers["Content-Type"]
        events = [json.loads(line) for line in result.text.splitlines()]
        assert events[-1]["type"] == "complete"
        snapshot = client.post("/api/memory/snapshot", json=SCOPE, headers=AUTH).json()
        assert snapshot["demo_batches"][0]["conversations"][0]["fictional"]
        assert "extraction" not in snapshot["demo_batches"][0]
        assert client.post("/api/memory/demo/clear", json=SCOPE).status_code == 401
        assert client.post("/api/memory/demo/clear", json=SCOPE, headers=AUTH).json()["removed"] == {"facts": 3, "gifts": 3}


def test_generation_api_hidden_outside_workshop_and_requires_caller_permission():
    for workshop in (False, True):
        client, _ = client_for(make_settings(enable_memory=True, workshop_demo=workshop, admin_token="demo-admin"))
        with client:
            response = client.post("/api/memory/demo/generate", headers=AUTH,
                                   json={**SCOPE, "batch_id": str(uuid4()), "theme": "surprise"})
            assert response.status_code == (409 if workshop else 404)


async def test_two_real_sdk_requests_use_configured_provider_and_no_caller_identity(monkeypatch):
    import santa_line_infra.demo_history as module
    fake = SyntheticGenerator()
    history = await fake.conversations("surprise", historical_years())
    extraction = await fake.extract(annotate_history(history, historical_years()))
    outputs = iter([history.model_dump(), extraction.model_dump()])
    requests = []
    def handler(request):
        assert str(request.url) == "https://provider.invalid/v1/responses"
        payload = json.loads(request.content)
        requests.append(payload)
        assert payload["store"] is False and payload["model"] == "test-model"
        assert payload["tool_choice"] == {"type": "function", "name": "emit_result"}
        assert PHONE not in request.content.decode() and NAME not in request.content.decode()
        return httpx.Response(200, json={"id": "response-test", "object": "response", "created_at": 1,
            "status": "completed", "model": "test-model", "output": [{"type": "function_call", "name": "emit_result",
                "id": "fc-test", "call_id": "call-test", "arguments": json.dumps(next(outputs)), "status": "completed"}]})
    monkeypatch.setattr(module, "AsyncOpenAI", lambda **kwargs: AsyncOpenAI(**kwargs,
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))))
    generator = HistoryGenerator(make_settings(openai_base_url="https://provider.invalid/v1"))
    service = await setup_service(generator=generator)
    assert (await collect(service))[-1]["type"] == "complete"
    assert len(requests) == 2
