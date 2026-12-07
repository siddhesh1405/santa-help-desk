"""Admin-only data APIs for the shared, pre-built Memory Explorer."""

from collections import OrderedDict
from time import monotonic
import json
from uuid import UUID

import pymongo
from fastapi import Depends, HTTPException, Response
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from santa_line_ui import ASSETS
from santa_line_ui.projection import atlas_projection
from santa_line_infra.demo_history import DemoError, DemoService, Theme
from .memory_service import memory_service
from .storage.models import normalize_key


class Scope(BaseModel):
    phone: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=60)


class Search(Scope):
    query: str = Field(min_length=1, max_length=300)
    limit: int = Field(default=5, ge=1, le=10)


class Generate(Scope):
    batch_id: UUID
    theme: Theme = "surprise"


def install_explorer(app, settings, repo, require_admin):
    service = memory_service(repo)
    cache = OrderedDict()
    demo = DemoService(repo, settings, normalize_key)
    app.state.demo_service = demo

    def enabled():
        if not settings.enable_memory or not settings.admin_token:
            raise HTTPException(404)

    def guard(response: Response):
        enabled()
        response.headers["Cache-Control"] = "no-store"

    dependencies = [Depends(require_admin), Depends(guard)]

    @app.get("/memories")
    async def page():
        enabled()
        return FileResponse(ASSETS / "index.html", headers={"Cache-Control": "no-store",
            "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; object-src 'none'; frame-ancestors 'none'"})

    @app.get("/memories/assets/{asset}")
    async def asset_file(asset: str):
        enabled()
        if asset not in {"app.js", "style.css"}:
            raise HTTPException(404)
        return FileResponse(ASSETS / asset)

    @app.get("/api/memory/people", dependencies=dependencies)
    async def people():
        return [{"name": p.name, "phone": p.caller_phone, "memory_consent": p.memory_consent}
                for p in await repo.list_people(limit=200)]

    @app.post("/api/memory/snapshot", dependencies=dependencies)
    async def snapshot(scope: Scope):
        facts = await repo.list_memories(scope.phone, scope.name, 200)
        gifts = await repo.gift_history(scope.phone, scope.name, 100)
        person = await repo.get_person(scope.phone, scope.name)
        state = "in-process (no vector index)"
        if hasattr(repo, "memories"):
            try:
                with pymongo.timeout(5):
                    indexes = await (await repo.memories.list_search_indexes(name="memories_vector")).to_list()
                state = indexes[0].get("status", "unknown") if indexes else "missing"
            except Exception as exc:
                state = f"unavailable ({type(exc).__name__})"
        return {"facts": [f.model_dump(mode="json") for f in facts],
                "gifts": [g.model_dump(mode="json") for g in gifts],
                "wishes": [w.model_dump(mode="json") for w in person.wishes] if person else [],
                "memory_consent": bool(person and person.memory_consent), "index_status": state,
                "model": settings.memory_embed_model, "workshop_demo": settings.workshop_demo,
                "demo_batches": [{k: v for k, v in b.items() if k != "extraction"}
                                 for b in await repo.list_demo_batches(scope.phone, scope.name)],
                "demo_running": demo.is_active(scope.phone, scope.name),
                "activity": await service.recent_activity(scope.phone, scope.name),
                "limits": "Showing at most 200 facts, 100 gifts and the last 10 minutes of retrieval activity."}

    @app.post("/api/memory/search", dependencies=dependencies)
    async def search(scope: Search):
        person = await repo.get_person(scope.phone, scope.name)
        if not person or not person.memory_consent:
            raise HTTPException(409, "This caller has not granted memory permission.")
        return await service.search(scope.phone, scope.name, scope.query, scope.limit)

    @app.post("/api/memory/demo/generate", dependencies=dependencies)
    async def generate(scope: Generate):
        if not settings.workshop_demo:
            raise HTTPException(404)
        try:
            await demo.authorize(scope.phone, scope.name)
            if demo.is_active(scope.phone, scope.name):
                raise DemoError("A generation is already running for this caller.")
        except DemoError as exc:
            raise HTTPException(409, str(exc)) from None

        async def progress():
            async for event in demo.events(scope.phone, scope.name, str(scope.batch_id), scope.theme):
                yield json.dumps(event) + "\n"
        return StreamingResponse(progress(), media_type="application/x-ndjson",
                                 headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

    @app.post("/api/memory/demo/clear", dependencies=dependencies)
    async def clear_generated(scope: Scope):
        if not settings.workshop_demo:
            raise HTTPException(404)
        try:
            removed = await demo.clear(scope.phone, scope.name)
        except DemoError as exc:
            raise HTTPException(409, str(exc)) from None
        service.clear_activity(scope.phone, scope.name)
        cache.clear()
        return {"removed": removed}

    @app.post("/api/memory/projection", dependencies=dependencies)
    async def projection(scope: Scope):
        facts = await repo.list_memories(scope.phone, scope.name, 200)
        fingerprint = tuple((f.fact_key, f.updated_at.isoformat()) for f in facts)
        key = (scope.phone, scope.name, fingerprint)
        now = monotonic()
        if key in cache and now - cache[key][0] < 15:
            return cache[key][1]
        try:
            with pymongo.timeout(5):
                result = await atlas_projection(repo, scope.phone, scope.name, facts)
        except Exception as exc:
            result = {"available": False, "points": [],
                      "message": f"Embedding map unavailable ({type(exc).__name__}). Check index readiness and read permissions for generated embeddings. Search still works independently."}
        cache[key] = (now, result)
        cache.move_to_end(key)
        while len(cache) > 16:
            cache.popitem(last=False)
        return result
