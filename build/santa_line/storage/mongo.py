"""MongoDB repository, using PyMongo's native asyncio client.

Set MONGODB_URI (and optionally MONGODB_DB) to enable it. Indexes are created on
startup; all writes are single atomic updates so concurrent calls are safe.

WHERE THE MONGODB BACKEND NEEDS TO BE ADDED (RUNBOOK.md section 5):
  1. THIS FILE, 5.3 (your task): implement the three TODO(5.3) methods below,
     _ensure_person, add_wishes and remove_wish. Everything else here is done.
  2. storage/__init__.py, 5.3: create_repository() already returns MongoRepository
     when MONGODB_URI is set. No change needed; it is the switch.
   3. .env, 5.3: set MONGODB_URI (and optionally MONGODB_DB) to turn this on.
     Until then the app silently uses MemoryRepository and loses data on restart.
  4. main.py: the lifespan calls repo.init() at startup and repo.close() at shutdown,
     so a bad URI fails at boot rather than mid-call. No change needed.

SANTA'S LIST DASHBOARD, LIVE CODE (RUNBOOK.md section 5.6): near the bottom of the class,
three banner-marked regions hold finished code that is COMMENTED OUT, each with a stub in
front of it and an explanation of what it does:
  LIVE CODE 1  list_calls                                  (5.6.1)
  LIVE CODE 2  edit_wish, remove_good_deed, edit_good_deed (5.6.2)
  LIVE CODE 3  delete_person, rename_person                (5.6.3)
(LIVE CODE 4, mask_phone, is in santa_line/list_page.py.) Uncomment them during the session.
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
        # TODO(5.3): Upsert the person atomically and return it. See RUNBOOK.md 5.3.
        #   find_one_and_update(self._filter(...), {"$set": {...updated_at, team if given},
        #   "$setOnInsert": {name, wishes: [], good_deeds: [], created_at, team: None if not given}},
        #   upsert=True, return_document=ReturnDocument.AFTER). Never put the same field in
        #   both $set and $setOnInsert. Retry once on DuplicateKeyError.
        raise NotImplementedError("TODO 5.3: _ensure_person")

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
        # TODO(5.3): Ensure the person exists, then $push each new wish with a
        # {"wishes.key": {"$ne": key}} guard in the filter so duplicates are skipped
        # atomically. Skip empty keys and repeats within `items`. Return the updated person.
        raise NotImplementedError("TODO 5.3: add_wishes")

    async def remove_wish(
        self, caller_phone: str, name: str, item: str
    ) -> tuple[Person | None, str | None]:
        # TODO(5.3): Load the person (None, None if missing), pick the wish with
        # match_wish(person.wishes, item), then $pull {"wishes": {"key": wish.key}} and
        # return (updated person, wish.item). Return (person, None) when nothing matches.
        raise NotImplementedError("TODO 5.3: remove_wish")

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

    # ====================================================================================
    # LIVE CODE 1 of 4: list_calls  (RUNBOOK 5.6.1)
    #
    # WHAT IT DOES: returns the newest calls first. The Santa's List page uses it for the
    # 'Recent calls' table and for the calls listed on each person's card.
    #
    # WHAT TO EXPLAIN: a plain find() with no filter, sort() on started_at descending and
    # limit(). The `started_at` index created in init() makes that sort cheap. Compare it
    # with list_flagged_calls just below, which adds a filter on the first array element
    # ({'review_flags.0': {'$exists': True}}) to find only flagged calls.
    #
    # UNTIL ENABLED: the stub raises NotImplementedError. The page copes (no calls shown).
    # TO ENABLE: uncomment the block under the stub; being defined later it replaces the stub.
    # Then delete the stub. Check it with:  make test-build L=1
    # ====================================================================================

    async def list_calls(self, limit: int = 100) -> list[CallRecord]:
        raise NotImplementedError("LIVE CODE 1: list_calls (RUNBOOK 5.6.1)")

    # --- solution: uncomment (Cmd+/ or Ctrl+/) to enable, then delete the stub(s) above ---
    # async def list_calls(self, limit: int = 100) -> list[CallRecord]:
    #     cursor = self.calls.find({}).sort("started_at", DESCENDING).limit(limit)
    #     return [CallRecord.model_validate(_with_defaults(doc)) async for doc in cursor]
    #

    # ====================================================================================
    # LIVE CODE 2 of 4: editing inside arrays  (RUNBOOK 5.6.2)
    #
    # WHAT IT DOES: lets an organizer fix one wish or one good deed without rewriting the whole
    # person. Used by the pencil and bin buttons on the Santa's List page.
    #
    # WHAT TO EXPLAIN:
    #   - edit_wish / edit_good_deed use the FILTERED POSITIONAL OPERATOR: the update path
    #     'wishes.$[w].item' plus array_filters=[{'w.key': old_key}] changes exactly the matching
    #     array element in place, so the order is kept and nothing else is touched.
    #   - remove_good_deed uses $pull to take an element out. Putting the text in the FILTER too
    #     ("good_deeds.deed": deed) means matched_count says whether anything was really there;
    #     modified_count would be misleading because $set updated_at always 'modifies' the document.
    #   - The duplicate check happens before the write, and returns ValueError (HTTP 409).
    #
    # UNTIL ENABLED: the stubs raise NotImplementedError; the page answers 501 for these buttons.
    # TO ENABLE: uncomment the block under the stubs, delete the stubs.  Check: make test-build L=2
    # ====================================================================================

    async def edit_wish(self, caller_phone: str, name: str, old: str, new: str) -> Person | None:
        raise NotImplementedError("LIVE CODE 2: edit_wish (RUNBOOK 5.6.2)")

    async def remove_good_deed(self, caller_phone: str, name: str, deed: str) -> bool:
        raise NotImplementedError("LIVE CODE 2: remove_good_deed (RUNBOOK 5.6.2)")

    async def edit_good_deed(self, caller_phone: str, name: str, old: str, new: str) -> bool:
        raise NotImplementedError("LIVE CODE 2: edit_good_deed (RUNBOOK 5.6.2)")

    # --- solution: uncomment (Cmd+/ or Ctrl+/) to enable, then delete the stub(s) above ---
    # async def edit_wish(self, caller_phone: str, name: str, old: str, new: str) -> Person | None:
    #     old_key, new_key = normalize_key(old), normalize_key(new)
    #     if not new_key:
    #         raise ValueError("A wish can't be empty")
    #     person = await self.get_person(caller_phone, name)
    #     if person is None or not any(w.key == old_key for w in person.wishes):
    #         return None
    #     if new_key != old_key and any(w.key == new_key for w in person.wishes):
    #         raise ValueError("That wish is already on the list")
    #     doc = await self.people.find_one_and_update(
    #         {**self._filter(caller_phone, name), "wishes.key": old_key},
    #         {"$set": {"wishes.$[w].item": new.strip(), "wishes.$[w].key": new_key,
    #                   "updated_at": utcnow()}},
    #         array_filters=[{"w.key": old_key}],
    #         return_document=ReturnDocument.AFTER,
    #     )
    #     return self._to_person(doc)
    #
    # async def remove_good_deed(self, caller_phone: str, name: str, deed: str) -> bool:
    #     result = await self.people.update_one(
    #         {**self._filter(caller_phone, name), "good_deeds.deed": deed.strip()},
    #         {"$pull": {"good_deeds": {"deed": deed.strip()}}, "$set": {"updated_at": utcnow()}},
    #     )
    #     return result.matched_count > 0
    #
    # async def edit_good_deed(self, caller_phone: str, name: str, old: str, new: str) -> bool:
    #     if not new.strip():
    #         raise ValueError("A good deed can't be empty")
    #     result = await self.people.update_one(
    #         {**self._filter(caller_phone, name), "good_deeds.deed": old.strip()},
    #         {"$set": {"good_deeds.$[d].deed": new.strip(), "updated_at": utcnow()}},
    #         array_filters=[{"d.deed": old.strip()}],
    #     )
    #     return result.matched_count > 0
    #

    # ====================================================================================
    # LIVE CODE 3 of 4: changes that touch several collections  (RUNBOOK 5.6.3)
    #
    # WHAT IT DOES: delete_person removes someone and everything stored about them. rename_person
    # fixes a name the phone line misheard, merging into the right person if they already exist.
    #
    # WHAT TO EXPLAIN: one person is spread over several collections (people, memories, gifts,
    # demo_history) and call records. MongoDB has no foreign keys, so the code is what keeps them
    # consistent:
    #   - delete_person deletes from each collection by the same (caller_phone, name_key) scope and
    #     takes the name out of calls.people (the calls themselves stay).
    #   - rename_person re-keys memories and gifts to the new name_key. If the target already has
    #     the same record it keeps the target's. The unique index only exists when memory is on, so
    #     it checks for a clash explicitly and still catches DuplicateKeyError for races.
    #   - demo_history is keyed by a hash of the name, so it cannot be re-keyed and is dropped.
    #
    # UNTIL ENABLED: the stubs raise NotImplementedError; the page answers 501 for Delete/Rename.
    # TO ENABLE: uncomment the block under the stubs, delete the stubs.  Check: make test-build L=3
    # ====================================================================================

    async def delete_person(self, caller_phone: str, name: str) -> bool:
        raise NotImplementedError("LIVE CODE 3: delete_person (RUNBOOK 5.6.3)")

    async def rename_person(self, caller_phone: str, old: str, new: str) -> Person | None:
        raise NotImplementedError("LIVE CODE 3: rename_person (RUNBOOK 5.6.3)")

    # --- solution: uncomment (Cmd+/ or Ctrl+/) to enable, then delete the stub(s) above ---
    # async def delete_person(self, caller_phone: str, name: str) -> bool:
    #     scope = self._filter(caller_phone, name)
    #     result = await self.people.delete_one(scope)
    #     await self.memories.delete_many(scope)  # memory facts
    #     await self._db.gifts.delete_many(scope)
    #     await self._db.demo_history.delete_many(scope)
    #     # Take their name off call records; the calls themselves stay.
    #     async for doc in self.calls.find({"caller_phone": caller_phone, "people.0": {"$exists": True}},
    #                                      {"people": 1}):
    #         kept = [n for n in doc["people"] if normalize_key(n) != scope["name_key"]]
    #         if len(kept) != len(doc["people"]):
    #             await self.calls.update_one({"_id": doc["_id"]}, {"$set": {"people": kept}})
    #     return result.deleted_count > 0
    #
    # async def rename_person(self, caller_phone: str, old: str, new: str) -> Person | None:
    #     new_name, old_key, new_key = new.strip(), normalize_key(old), normalize_key(new)
    #     if not new_key:
    #         raise ValueError("A name can't be empty")
    #     person = await self.get_person(caller_phone, old)
    #     if person is None:
    #         return None
    #     old_scope = self._filter(caller_phone, old)
    #     now = utcnow()
    #     target = await self.get_person(caller_phone, new) if new_key != old_key else None
    #     if new_key == old_key:
    #         doc = await self.people.find_one_and_update(
    #             old_scope, {"$set": {"name": new_name, "updated_at": now}},
    #             return_document=ReturnDocument.AFTER)
    #     elif target is None:
    #         doc = await self.people.find_one_and_update(
    #             old_scope, {"$set": {"name": new_name, "name_key": new_key, "updated_at": now}},
    #             return_document=ReturnDocument.AFTER)
    #     else:
    #         have = {w.key for w in target.wishes}
    #         wishes = target.wishes + [w for w in person.wishes if w.key not in have]
    #         seen = {d.deed for d in target.good_deeds}
    #         deeds = target.good_deeds + [d for d in person.good_deeds if d.deed not in seen]
    #         doc = await self.people.find_one_and_update(
    #             self._filter(caller_phone, new),
    #             {"$set": {"wishes": [w.model_dump() for w in wishes],
    #                       "good_deeds": [d.model_dump() for d in deeds],
    #                       "team": target.team or person.team,
    #                       "created_at": min(target.created_at, person.created_at),
    #                       "updated_at": now}},
    #             return_document=ReturnDocument.AFTER)
    #         await self.people.delete_one(old_scope)
    #     if new_key != old_key:
    #         # Move memory over; where the target already has the same record, keep the target's.
    #         new_scope = {"caller_phone": caller_phone, "name_key": new_key}
    #         for collection, identity in ((self.memories, "fact_key"), (self._db.gifts, "gift_key")):
    #             async for record in collection.find(old_scope, {identity: 1}):
    #                 # The unique index only exists with memory enabled, so check explicitly too.
    #                 clash = await collection.find_one({**new_scope, identity: record[identity]}, {"_id": 1})
    #                 try:
    #                     if clash:
    #                         await collection.delete_one({"_id": record["_id"]})
    #                     else:
    #                         await collection.update_one({"_id": record["_id"]}, {"$set": {"name_key": new_key}})
    #                 except DuplicateKeyError:
    #                     await collection.delete_one({"_id": record["_id"]})
    #         # Generated demo history is keyed by a hash of the name, so it can't be re-keyed.
    #         await self._db.demo_history.delete_many(old_scope)
    #     async for call in self.calls.find({"caller_phone": caller_phone, "people.0": {"$exists": True}},
    #                                       {"people": 1}):
    #         names, seen_keys = [], set()
    #         for n in call["people"]:
    #             n = new_name if normalize_key(n) == old_key else n
    #             if normalize_key(n) not in seen_keys:
    #                 seen_keys.add(normalize_key(n))
    #                 names.append(n)
    #         if names != call["people"]:
    #             await self.calls.update_one({"_id": call["_id"]}, {"$set": {"people": names}})
    #     return self._to_person(doc)
    #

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
