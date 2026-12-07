"""MongoDB repository, using PyMongo's native asyncio client.

Set MONGODB_URI (and optionally MONGODB_DB) to enable it. Indexes are created on
startup; all writes are single atomic updates so concurrent calls are safe.
"""

from __future__ import annotations

from typing import Any

from pymongo import ASCENDING, DESCENDING, AsyncMongoClient, ReturnDocument
from pymongo.errors import DuplicateKeyError

from .mongo_facts import MongoFacts

from .models import (
    CallRecord,
    Person,
    GoodDeed,
    ReviewFlag,
    TranscriptLine,
    Wish,
    match_wish,
    normalize_key,
    utcnow,
)


class MongoRepository(MongoFacts):
    def __init__(
        self,
        uri: str,
        db_name: str | None = None,
        client: AsyncMongoClient | None = None,
        *,
        enable_memory: bool = False,
        memory_embed_model: str = "voyage-4",
    ) -> None:
        self._client = client or AsyncMongoClient(
            uri, tz_aware=True, appname="santa-line", serverSelectionTimeoutMS=5000
        )
        self._db = (
            self._client[db_name]
            if db_name
            else self._client.get_default_database(default="santa_line")
        )
        self.people = self._db["people"]
        self.calls = self._db["calls"]
        self.memories = self._db["memories"]
        self._enable_memory = enable_memory
        self._memory_embed_model = memory_embed_model
        self._vector_supported = False

    async def init(self) -> None:
        await self._client.admin.command("ping")
        await self.people.create_index(
            [("caller_phone", ASCENDING), ("name_key", ASCENDING)],
            unique=True,
            name="caller_phone_name_key",
        )
        await self.people.create_index([("created_at", ASCENDING)], name="created_at")
        await self.calls.create_index([("call_sid", ASCENDING)], unique=True, name="call_sid")
        await self.calls.create_index([("started_at", DESCENDING)], name="started_at")
        if self._enable_memory:
            await self.init_memory()

    async def ping(self) -> None:
        await self._client.admin.command("ping")

    async def close(self) -> None:
        await self._client.close()

    @staticmethod
    def _filter(caller_phone: str, name: str) -> dict[str, Any]:
        return {"caller_phone": caller_phone, "name_key": normalize_key(name)}

    @staticmethod
    def _to_person(doc: dict[str, Any] | None) -> Person | None:
        return Person.model_validate(doc) if doc else None

    async def _ensure_person(
        self, caller_phone: str, name: str, team: str | None = None
    ) -> Person:
        now = utcnow()
        set_fields: dict[str, Any] = {"updated_at": now}
        if team is not None:
            set_fields["team"] = team
        on_insert: dict[str, Any] = {
            "name": name.strip(),
            "wishes": [],
            "good_deeds": [],
            "created_at": now,
        }
        if team is None:
            on_insert["team"] = None
        update = {"$set": set_fields, "$setOnInsert": on_insert}
        query = self._filter(caller_phone, name)
        try:
            doc = await self.people.find_one_and_update(
                query, update, upsert=True, return_document=ReturnDocument.AFTER
            )
        except DuplicateKeyError:
            # Two concurrent upserts both tried to insert; the loser now matches the winner.
            # MongoDB 4.2+ retries this itself for exact unique-key filters; this covers
            # older servers and backends that don't.
            doc = await self.people.find_one_and_update(
                query, update, upsert=True, return_document=ReturnDocument.AFTER
            )
        return Person.model_validate(doc)

    async def find_people(self, caller_phone: str) -> list[Person]:
        cursor = self.people.find({"caller_phone": caller_phone}).sort("created_at", ASCENDING)
        return [Person.model_validate(doc) async for doc in cursor]

    async def get_person(self, caller_phone: str, name: str) -> Person | None:
        return self._to_person(await self.people.find_one(self._filter(caller_phone, name)))

    async def upsert_person(
        self, caller_phone: str, name: str, team: str | None = None
    ) -> Person:
        return await self._ensure_person(caller_phone, name, team)

    async def add_wishes(self, caller_phone: str, name: str, items: list[str]) -> Person:
        person = await self._ensure_person(caller_phone, name)
        query = self._filter(caller_phone, name)
        seen: set[str] = set()
        for item in items:
            key = normalize_key(item)
            if not key or key in seen:
                continue
            seen.add(key)
            wish = Wish(item=item.strip(), key=key)
            # The "$ne" guard makes the de-duplication atomic per wish.
            await self.people.update_one(
                {**query, "wishes.key": {"$ne": key}},
                {"$push": {"wishes": wish.model_dump()}, "$set": {"updated_at": utcnow()}},
            )
        return self._to_person(await self.people.find_one(query)) or person

    async def remove_wish(
        self, caller_phone: str, name: str, item: str
    ) -> tuple[Person | None, str | None]:
        query = self._filter(caller_phone, name)
        person = self._to_person(await self.people.find_one(query))
        if person is None:
            return None, None
        wish = match_wish(person.wishes, item)
        if wish is None:
            return person, None
        doc = await self.people.find_one_and_update(
            query,
            {"$pull": {"wishes": {"key": wish.key}}, "$set": {"updated_at": utcnow()}},
            return_document=ReturnDocument.AFTER,
        )
        return self._to_person(doc), wish.item

    async def add_good_deed(self, caller_phone: str, name: str, deed: str) -> Person:
        await self._ensure_person(caller_phone, name)
        doc = await self.people.find_one_and_update(
            self._filter(caller_phone, name),
            {
                "$push": {"good_deeds": GoodDeed(deed=deed.strip()).model_dump()},
                "$set": {"updated_at": utcnow()},
            },
            return_document=ReturnDocument.AFTER,
        )
        return Person.model_validate(doc)

    async def list_people(self, limit: int = 100, skip: int = 0) -> list[Person]:
        cursor = self.people.find({}).sort("created_at", ASCENDING).skip(skip).limit(limit)
        return [Person.model_validate(doc) async for doc in cursor]

    async def start_call(self, call_sid: str, caller_phone: str) -> None:
        record = CallRecord(call_sid=call_sid, caller_phone=caller_phone)
        await self.calls.update_one(
            {"call_sid": call_sid},
            {
                "$setOnInsert": record.model_dump(
                    exclude={"call_sid", "caller_phone", "people", "review_flags"}
                ),
                # Set (not setOnInsert) so a flag that raced ahead of start_call keeps the phone.
                "$set": {"caller_phone": caller_phone},
            },
            upsert=True,
        )

    async def add_person_to_call(self, call_sid: str, name: str) -> None:
        await self.calls.update_one(
            {"call_sid": call_sid},
            {"$addToSet": {"people": name}},
            upsert=True,
        )

    async def flag_call(self, call_sid: str, concern: str) -> None:
        await self.calls.update_one(
            {"call_sid": call_sid},
            {"$push": {"review_flags": ReviewFlag(concern=concern).model_dump()}},
            upsert=True,
        )

    async def end_call(
        self,
        call_sid: str,
        outcome: str,
        transcript: list[TranscriptLine] | None = None,
    ) -> None:
        fields: dict[str, Any] = {"ended_at": utcnow(), "outcome": outcome}
        if transcript is not None:
            fields["transcript"] = [line.model_dump() for line in transcript]
        await self.calls.update_one({"call_sid": call_sid}, {"$set": fields}, upsert=True)

    async def delete_person(self, caller_phone: str, name: str) -> bool:
        scope = self._filter(caller_phone, name)
        result = await self.people.delete_one(scope)
        await self.memories.delete_many(scope)  # memory facts
        await self._db.gifts.delete_many(scope)
        await self._db.demo_history.delete_many(scope)
        # Take their name off call records; the calls themselves stay.
        async for doc in self.calls.find({"caller_phone": caller_phone, "people.0": {"$exists": True}},
                                         {"people": 1}):
            kept = [n for n in doc["people"] if normalize_key(n) != scope["name_key"]]
            if len(kept) != len(doc["people"]):
                await self.calls.update_one({"_id": doc["_id"]}, {"$set": {"people": kept}})
        return result.deleted_count > 0

    async def edit_wish(self, caller_phone: str, name: str, old: str, new: str) -> Person | None:
        old_key, new_key = normalize_key(old), normalize_key(new)
        if not new_key:
            raise ValueError("A wish can't be empty")
        person = await self.get_person(caller_phone, name)
        if person is None or not any(w.key == old_key for w in person.wishes):
            return None
        if new_key != old_key and any(w.key == new_key for w in person.wishes):
            raise ValueError("That wish is already on the list")
        doc = await self.people.find_one_and_update(
            {**self._filter(caller_phone, name), "wishes.key": old_key},
            {"$set": {"wishes.$[w].item": new.strip(), "wishes.$[w].key": new_key,
                      "updated_at": utcnow()}},
            array_filters=[{"w.key": old_key}],
            return_document=ReturnDocument.AFTER,
        )
        return self._to_person(doc)

    async def remove_good_deed(self, caller_phone: str, name: str, deed: str) -> bool:
        result = await self.people.update_one(
            {**self._filter(caller_phone, name), "good_deeds.deed": deed.strip()},
            {"$pull": {"good_deeds": {"deed": deed.strip()}}, "$set": {"updated_at": utcnow()}},
        )
        return result.matched_count > 0

    async def edit_good_deed(self, caller_phone: str, name: str, old: str, new: str) -> bool:
        if not new.strip():
            raise ValueError("A good deed can't be empty")
        result = await self.people.update_one(
            {**self._filter(caller_phone, name), "good_deeds.deed": old.strip()},
            {"$set": {"good_deeds.$[d].deed": new.strip(), "updated_at": utcnow()}},
            array_filters=[{"d.deed": old.strip()}],
        )
        return result.matched_count > 0

    async def rename_person(self, caller_phone: str, old: str, new: str) -> Person | None:
        new_name, old_key, new_key = new.strip(), normalize_key(old), normalize_key(new)
        if not new_key:
            raise ValueError("A name can't be empty")
        person = await self.get_person(caller_phone, old)
        if person is None:
            return None
        old_scope = self._filter(caller_phone, old)
        now = utcnow()
        target = await self.get_person(caller_phone, new) if new_key != old_key else None
        if new_key == old_key:
            doc = await self.people.find_one_and_update(
                old_scope, {"$set": {"name": new_name, "updated_at": now}},
                return_document=ReturnDocument.AFTER)
        elif target is None:
            doc = await self.people.find_one_and_update(
                old_scope, {"$set": {"name": new_name, "name_key": new_key, "updated_at": now}},
                return_document=ReturnDocument.AFTER)
        else:
            have = {w.key for w in target.wishes}
            wishes = target.wishes + [w for w in person.wishes if w.key not in have]
            seen = {d.deed for d in target.good_deeds}
            deeds = target.good_deeds + [d for d in person.good_deeds if d.deed not in seen]
            doc = await self.people.find_one_and_update(
                self._filter(caller_phone, new),
                {"$set": {"wishes": [w.model_dump() for w in wishes],
                          "good_deeds": [d.model_dump() for d in deeds],
                          "team": target.team or person.team,
                          "created_at": min(target.created_at, person.created_at),
                          "updated_at": now}},
                return_document=ReturnDocument.AFTER)
            await self.people.delete_one(old_scope)
        if new_key != old_key:
            # Move memory over; where the target already has the same record, keep the target's.
            new_scope = {"caller_phone": caller_phone, "name_key": new_key}
            for collection, identity in ((self.memories, "fact_key"), (self._db.gifts, "gift_key")):
                async for record in collection.find(old_scope, {identity: 1}):
                    # The unique index only exists with memory enabled, so check explicitly too.
                    clash = await collection.find_one({**new_scope, identity: record[identity]}, {"_id": 1})
                    try:
                        if clash:
                            await collection.delete_one({"_id": record["_id"]})
                        else:
                            await collection.update_one({"_id": record["_id"]}, {"$set": {"name_key": new_key}})
                    except DuplicateKeyError:
                        await collection.delete_one({"_id": record["_id"]})
            # Generated demo history is keyed by a hash of the name, so it can't be re-keyed.
            await self._db.demo_history.delete_many(old_scope)
        async for call in self.calls.find({"caller_phone": caller_phone, "people.0": {"$exists": True}},
                                          {"people": 1}):
            names, seen_keys = [], set()
            for n in call["people"]:
                n = new_name if normalize_key(n) == old_key else n
                if normalize_key(n) not in seen_keys:
                    seen_keys.add(normalize_key(n))
                    names.append(n)
            if names != call["people"]:
                await self.calls.update_one({"_id": call["_id"]}, {"$set": {"people": names}})
        return self._to_person(doc)

    async def list_calls(self, limit: int = 100) -> list[CallRecord]:
        cursor = self.calls.find({}).sort("started_at", DESCENDING).limit(limit)
        return [CallRecord.model_validate(_with_defaults(doc)) async for doc in cursor]

    async def list_flagged_calls(self, limit: int = 100) -> list[CallRecord]:
        cursor = (
            self.calls.find({"review_flags.0": {"$exists": True}})
            .sort("started_at", DESCENDING)
            .limit(limit)
        )
        return [CallRecord.model_validate(_with_defaults(doc)) async for doc in cursor]


def _with_defaults(doc: dict[str, Any]) -> dict[str, Any]:
    # Call documents created by an upsert that raced ahead of start_call lack these.
    doc.setdefault("caller_phone", "")
    doc.setdefault("started_at", doc.get("ended_at") or utcnow())
    return doc
