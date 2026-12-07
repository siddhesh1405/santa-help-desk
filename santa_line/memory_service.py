"""One retrieval path for voice and UI, with bounded, temporary inspection history."""

from collections import deque
from time import monotonic

import pymongo
from pymongo.errors import PyMongoError

from .storage.facts import keyword_facts, recall_limit
from .storage.models import normalize_key, utcnow
from .storage.mongo_facts import MEMORY_INDEX


class MemoryService:
    def __init__(self, repo):
        self.repo = repo
        self.activity = deque(maxlen=50)

    async def search(self, phone, name, query, limit=5, origin="dashboard"):
        started = monotonic()
        limit = recall_limit(limit)
        query = query.strip()[:300]
        mode, reason, pipeline = "recent", None, None
        facts = []
        if query and getattr(self.repo, "_vector_supported", False):
            pipeline = [{"$vectorSearch": {
                "index": MEMORY_INDEX, "path": "text", "query": {"text": query},
                "filter": {"caller_phone": phone, "name_key": normalize_key(name)},
                "numCandidates": 20 * limit, "limit": limit,
            }}, {"$project": {"_id": 1, "score": {"$meta": "vectorSearchScore"}}}]
            try:
                # Keep retrieval below the voice turn's 20s LLM budget. This is an
                # operation deadline, not a change to the application's shared pool.
                with pymongo.timeout(5):
                    facts = await self.repo._vector_recall(phone, name, query, limit)
                mode = "vector"
                if not facts:
                    reason = "Vector search returned no matches; new embeddings may still be pending."
            except PyMongoError as exc:
                reason = f"Vector search unavailable ({type(exc).__name__}); keyword fallback."
        elif query:
            reason = "No compatible vector index is available; keyword fallback."
        if not facts:
            facts = keyword_facts(await self.repo.list_memories(phone, name, 100), query, limit)
            mode = "keyword" if query else "recent"
        # Include the latest statement for each retrieved subject so an old semantic
        # hit is not mistaken for the caller's current preference.
        latest = {}
        for fact in await self.repo.list_memories(phone, name, 200):
            previous = latest.get(fact.subject)
            if previous is None or (previous.batch_id and not fact.batch_id):
                latest[fact.subject] = fact  # Caller-supplied facts take precedence over generated fiction.
        subjects = {fact.subject for fact in facts}
        result = {
            "mode": mode, "reason": reason, "query": query,
            "facts": [f.model_dump(mode="json") for f in facts],
            "latest_subject_facts": [latest[s].model_dump(mode="json") for s in sorted(subjects) if s in latest],
            "elapsed_ms": round((monotonic() - started) * 1000, 1), "pipeline": pipeline,
        }
        self.activity.append({"phone": phone, "name_key": normalize_key(name),
                              "at": monotonic(), "timestamp": utcnow().isoformat(),
                              "origin": origin, "query": query, "mode": mode,
                              "keys": [f.fact_key for f in facts]})
        return result

    def clear_activity(self, phone, name):
        self.activity = deque((entry for entry in self.activity
                               if (entry["phone"], entry["name_key"]) != (phone, normalize_key(name))), maxlen=50)

    async def recent_activity(self, phone, name):
        live = {f.fact_key: f.model_dump(mode="json") for f in await self.repo.list_memories(phone, name)}
        return [{"timestamp": e["timestamp"], "origin": e["origin"], "query": e["query"],
                 "mode": e["mode"], "facts": [live[k] for k in e["keys"] if k in live]}
                for e in self.activity if e["phone"] == phone and e["name_key"] == normalize_key(name)
                and monotonic() - e["at"] < 600]


def memory_service(repo):
    service = getattr(repo, "_memory_service", None)
    if service is None:
        service = MemoryService(repo)
        repo._memory_service = service
    return service
