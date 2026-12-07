"""Section 5.4: two MongoDB exercises; index setup and fallback are pre-built."""

import logging
from hashlib import sha256

from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError, OperationFailure
from pymongo.operations import SearchIndexModel

from .facts import FALLBACK_WINDOW, Gift, MemoryFact, make_fact, make_gift, keyword_facts, recall_limit
from .models import normalize_key, utcnow

log = logging.getLogger(__name__)
MEMORY_INDEX = "memories_vector"


def memory_index_definition(model: str) -> dict:
    return {"fields": [
        {"type": "autoEmbed", "path": "text", "model": model, "modality": "text"},
        {"type": "filter", "path": "caller_phone"},
        {"type": "filter", "path": "name_key"},
    ]}


def index_matches(index: dict, model: str) -> bool:
    fields = index.get("latestDefinition", {}).get("fields", [])
    return index.get("type") == "vectorSearch" and all(
        any(all(actual.get(k) == v for k, v in wanted.items()) for actual in fields)
        for wanted in memory_index_definition(model)["fields"]
    )


class MongoFacts:
    """Uses the MongoRepository's existing client and memories collection."""

    async def init_memory(self) -> None:
        self._vector_supported = False
        await self._db.gifts.create_index(
            [("caller_phone", 1), ("name_key", 1), ("gift_key", 1)], unique=True, name="gift_identity"
        )
        await self.memories.create_index(
            [("caller_phone", 1), ("name_key", 1), ("fact_key", 1)],
            unique=True, name="memory_identity",
        )
        await self.memories.create_index(
            [("caller_phone", 1), ("name_key", 1), ("updated_at", -1)],
            name="recent_memories",
        )
        try:
            indexes = await (await self.memories.list_search_indexes(name=MEMORY_INDEX)).to_list()
            if not indexes:
                await self.memories.create_search_index(SearchIndexModel(
                    name=MEMORY_INDEX, type="vectorSearch",
                    definition=memory_index_definition(self._memory_embed_model),
                ))
            elif not index_matches(indexes[0], self._memory_embed_model):
                log.warning("Memory index definition differs; review it before enabling vector recall")
                return
            self._vector_supported = True
        except OperationFailure as exc:
            log.warning("Memory search index unavailable (code %s); keyword fallback active", exc.code)

    async def remember_fact(self, caller_phone: str, name: str, text: str, **metadata) -> MemoryFact:
        # TODO(5.4): make_fact(phone, name, text, **metadata) validates and makes a key.
        # Upsert by self._filter(phone, name) plus fact_key=fact.fact_key.
        # $set fact.model_dump(exclude={caller_phone, name_key, fact_key, created_at, score})
        # plus text_key=normalize_key(fact.text); $setOnInsert created_at.
        # ReturnDocument.AFTER, upsert=True; retry DuplicateKeyError once.
        # Return MemoryFact.model_validate(doc). See the finished file.
        raise NotImplementedError("TODO 5.4: remember_fact upsert")

    async def _vector_recall(self, caller_phone: str, name: str, query: str, limit: int) -> list[MemoryFact]:
        # TODO(5.4): First stage $vectorSearch: index=MEMORY_INDEX, path=text,
        # query={text: query}, filter=self._filter(phone, name), limit=recall_limit(limit),
        # numCandidates=20*limit. Project _id and score={$meta: vectorSearchScore}.
        # Await aggregate, then iterate.
        # Re-read those IDs from memories with the SAME caller/name scope so deleted
        # facts aren't returned by a stale search index. Preserve rank and scores.
        # Auto-embedding needs neither queryVector nor an application embedding field.
        raise NotImplementedError("TODO 5.4: vector recall")

    async def recall_facts(
        self, caller_phone: str, name: str, query: str = "", limit: int = 5
    ) -> list[MemoryFact]:
        if query.strip() and self._vector_supported:
            try:
                facts = await self._vector_recall(caller_phone, name, query, limit)
                if facts:
                    return facts
            except OperationFailure as exc:
                log.warning("Vector recall unavailable (code %s); using keywords", exc.code)
        cursor = self.memories.find(self._filter(caller_phone, name)).sort("updated_at", -1).limit(FALLBACK_WINDOW)
        facts = [MemoryFact.model_validate(doc) async for doc in cursor]
        return keyword_facts(facts, query, limit)

    async def forget_fact(self, caller_phone: str, name: str, text: str) -> bool:
        result = await self.memories.delete_many({
            **self._filter(caller_phone, name),
            "$or": [{"text_key": normalize_key(text)}, {"subject": normalize_key(text)}],
        })
        return bool(result.deleted_count)

    async def list_memories(self, caller_phone: str, name: str, limit: int = 200) -> list[MemoryFact]:
        cursor = self.memories.find(self._filter(caller_phone, name)).sort("updated_at", -1).limit(limit)
        return [MemoryFact.model_validate(doc) async for doc in cursor]

    async def set_memory_consent(self, caller_phone: str, name: str, allowed: bool) -> None:
        await self.people.update_one(self._filter(caller_phone, name), {"$set": {"memory_consent": allowed}})

    async def record_gift(self, caller_phone: str, name: str, item: str, year: int | None,
                          status: str, source: str = "caller_reported", **metadata) -> Gift:
        gift = make_gift(caller_phone, name, item, year, status, source, **metadata)
        query = {**self._filter(caller_phone, name), "gift_key": gift.gift_key}
        fields = gift.model_dump(exclude={"caller_phone", "name_key", "gift_key"})
        try:
            await self._db.gifts.update_one(query, {"$set": fields}, upsert=True)
        except DuplicateKeyError:
            await self._db.gifts.update_one(query, {"$set": fields}, upsert=True)
        return gift

    async def gift_history(self, caller_phone: str, name: str, limit: int = 100) -> list[Gift]:
        cursor = self._db.gifts.find(self._filter(caller_phone, name)).sort([("year", -1), ("updated_at", -1)]).limit(limit)
        return [Gift.model_validate(doc) async for doc in cursor]

    def _demo_filter(self, phone: str, name: str, batch_id: str) -> dict:
        identity = sha256(f"{phone}|{normalize_key(name)}|{batch_id}".encode()).hexdigest()
        return {"_id": identity, **self._filter(phone, name), "batch_id": batch_id}

    async def get_demo_batch(self, phone: str, name: str, batch_id: str) -> dict | None:
        return await self._db.demo_history.find_one(self._demo_filter(phone, name, batch_id),
                                                    {"_id": 0, "caller_phone": 0, "name_key": 0})

    async def save_demo_batch(self, phone: str, name: str, batch: dict) -> None:
        await self._db.demo_history.update_one(self._demo_filter(phone, name, batch["batch_id"]),
                                               {"$set": batch}, upsert=True)

    async def list_demo_batches(self, phone: str, name: str) -> list[dict]:
        cursor = self._db.demo_history.find({**self._filter(phone, name), "status": {"$ne": "cleared"}},
                                            {"_id": 0, "caller_phone": 0, "name_key": 0}).sort("created_at", -1).limit(3)
        return [doc async for doc in cursor]

    async def clear_demo_history(self, phone: str, name: str) -> dict:
        scope = self._filter(phone, name)
        generated = {**scope, "batch_id": {"$type": "string"}, "source": "workshop_fiction"}
        facts = await self.memories.delete_many(generated)
        gifts = await self._db.gifts.delete_many(generated)
        await self._db.demo_history.update_many(scope, {"$set": {"status": "cleared"},
            "$unset": {"conversations": "", "extraction": "", "error": "", "saved": ""}})
        return {"facts": facts.deleted_count, "gifts": gifts.deleted_count}
