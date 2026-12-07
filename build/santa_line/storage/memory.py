"""In-process repository. Data is lost on restart; use it for local runs and tests."""

from __future__ import annotations

import asyncio
from copy import deepcopy

from .facts import Gift, MemoryFact, make_fact, make_gift, keyword_facts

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


class MemoryRepository:
    def __init__(self) -> None:
        self._people: dict[tuple[str, str], Person] = {}
        self._calls: dict[str, CallRecord] = {}
        self._facts: dict[tuple[str, str, str], MemoryFact] = {}
        self._gifts: dict[tuple[str, str, str], Gift] = {}
        self._demo_batches: dict[tuple[str, str, str], dict] = {}
        self._lock = asyncio.Lock()

    async def init(self) -> None:
        return None

    async def close(self) -> None:
        return None

    def _get_or_create(self, caller_phone: str, name: str) -> Person:
        key = (caller_phone, normalize_key(name))
        person = self._people.get(key)
        if person is None:
            person = Person(
                caller_phone=caller_phone,
                name=name.strip(),
                name_key=key[1],
            )
            self._people[key] = person
        return person

    async def find_people(self, caller_phone: str) -> list[Person]:
        async with self._lock:
            found = [c for (phone, _), c in self._people.items() if phone == caller_phone]
            return [c.model_copy(deep=True) for c in sorted(found, key=lambda c: c.created_at)]

    async def get_person(self, caller_phone: str, name: str) -> Person | None:
        async with self._lock:
            person = self._people.get((caller_phone, normalize_key(name)))
            return person.model_copy(deep=True) if person else None

    async def upsert_person(
        self, caller_phone: str, name: str, team: str | None = None
    ) -> Person:
        async with self._lock:
            person = self._get_or_create(caller_phone, name)
            if team is not None:
                person.team = team
            person.updated_at = utcnow()
            return person.model_copy(deep=True)

    async def add_wishes(self, caller_phone: str, name: str, items: list[str]) -> Person:
        async with self._lock:
            person = self._get_or_create(caller_phone, name)
            existing = {w.key for w in person.wishes}
            for item in items:
                key = normalize_key(item)
                if key and key not in existing:
                    person.wishes.append(Wish(item=item.strip(), key=key))
                    existing.add(key)
            person.updated_at = utcnow()
            return person.model_copy(deep=True)

    async def remove_wish(
        self, caller_phone: str, name: str, item: str
    ) -> tuple[Person | None, str | None]:
        async with self._lock:
            person = self._people.get((caller_phone, normalize_key(name)))
            if person is None:
                return None, None
            wish = match_wish(person.wishes, item)
            if wish is None:
                return person.model_copy(deep=True), None
            person.wishes = [w for w in person.wishes if w.key != wish.key]
            person.updated_at = utcnow()
            return person.model_copy(deep=True), wish.item

    async def add_good_deed(self, caller_phone: str, name: str, deed: str) -> Person:
        async with self._lock:
            person = self._get_or_create(caller_phone, name)
            person.good_deeds.append(GoodDeed(deed=deed.strip()))
            person.updated_at = utcnow()
            return person.model_copy(deep=True)

    async def list_people(self, limit: int = 100, skip: int = 0) -> list[Person]:
        async with self._lock:
            ordered = sorted(self._people.values(), key=lambda c: c.created_at)
            return [c.model_copy(deep=True) for c in ordered[skip : skip + limit]]

    async def remember_fact(self, caller_phone: str, name: str, text: str, **metadata) -> MemoryFact:
        fact = make_fact(caller_phone, name, text, **metadata)
        key = (caller_phone, fact.name_key, fact.fact_key)
        async with self._lock:
            if key in self._facts:
                fact.created_at = self._facts[key].created_at
            self._facts[key] = fact
            return fact.model_copy(deep=True)

    async def recall_facts(
        self, caller_phone: str, name: str, query: str = "", limit: int = 5
    ) -> list[MemoryFact]:
        async with self._lock:
            facts = [f for (phone, who, _), f in self._facts.items()
                     if phone == caller_phone and who == normalize_key(name)]
            return [f.model_copy(deep=True) for f in keyword_facts(facts, query, limit)]

    async def forget_fact(self, caller_phone: str, name: str, text: str) -> bool:
        async with self._lock:
            keys = [k for k, f in self._facts.items() if k[:2] == (caller_phone, normalize_key(name))
                    and (normalize_key(f.text) == normalize_key(text) or f.subject == normalize_key(text))]
            for key in keys:
                del self._facts[key]
            return bool(keys)

    async def list_memories(self, caller_phone: str, name: str, limit: int = 200) -> list[MemoryFact]:
        async with self._lock:
            facts = [f for (phone, who, _), f in self._facts.items()
                     if phone == caller_phone and who == normalize_key(name)]
            return [f.model_copy(deep=True) for f in sorted(facts, key=lambda f: f.updated_at, reverse=True)[:limit]]

    async def set_memory_consent(self, caller_phone: str, name: str, allowed: bool) -> None:
        async with self._lock:
            self._get_or_create(caller_phone, name).memory_consent = allowed

    async def record_gift(self, caller_phone: str, name: str, item: str, year: int | None,
                          status: str, source: str = "caller_reported", **metadata) -> Gift:
        gift = make_gift(caller_phone, name, item, year, status, source, **metadata)
        async with self._lock:
            self._gifts[(caller_phone, gift.name_key, gift.gift_key)] = gift
            return gift.model_copy(deep=True)

    async def gift_history(self, caller_phone: str, name: str, limit: int = 100) -> list[Gift]:
        async with self._lock:
            gifts = [g for (phone, who, _), g in self._gifts.items()
                     if phone == caller_phone and who == normalize_key(name)]
            return [g.model_copy(deep=True) for g in sorted(gifts, key=lambda g: (g.year or 0, g.updated_at), reverse=True)[:limit]]

    async def get_demo_batch(self, phone: str, name: str, batch_id: str) -> dict | None:
        async with self._lock:
            return deepcopy(self._demo_batches.get((phone, normalize_key(name), batch_id)))

    async def save_demo_batch(self, phone: str, name: str, batch: dict) -> None:
        async with self._lock:
            self._demo_batches[(phone, normalize_key(name), batch["batch_id"])] = deepcopy(batch)

    async def list_demo_batches(self, phone: str, name: str) -> list[dict]:
        async with self._lock:
            batches = [b for (p, n, _), b in self._demo_batches.items()
                       if (p, n) == (phone, normalize_key(name)) and b["status"] != "cleared"]
            return deepcopy(sorted(batches, key=lambda b: b["created_at"], reverse=True)[:3])

    async def clear_demo_history(self, phone: str, name: str) -> dict:
        scope = (phone, normalize_key(name))
        counts = {}
        async with self._lock:
            for label, store in (("facts", self._facts), ("gifts", self._gifts)):
                keys = [k for k, record in store.items() if k[:2] == scope
                        and record.batch_id and record.source == "workshop_fiction"]
                for key in keys:
                    del store[key]
                counts[label] = len(keys)
            for key, batch in self._demo_batches.items():
                if key[:2] == scope:
                    self._demo_batches[key] = {"batch_id": batch["batch_id"], "status": "cleared",
                                               "created_at": batch["created_at"]}
        return counts

    async def start_call(self, call_sid: str, caller_phone: str) -> None:
        async with self._lock:
            self._call(call_sid).caller_phone = caller_phone

    def _call(self, call_sid: str) -> CallRecord:
        return self._calls.setdefault(call_sid, CallRecord(call_sid=call_sid, caller_phone=""))

    async def add_person_to_call(self, call_sid: str, name: str) -> None:
        async with self._lock:
            call = self._call(call_sid)
            if name not in call.people:
                call.people.append(name)

    async def flag_call(self, call_sid: str, concern: str) -> None:
        async with self._lock:
            self._call(call_sid).review_flags.append(ReviewFlag(concern=concern))

    async def end_call(
        self,
        call_sid: str,
        outcome: str,
        transcript: list[TranscriptLine] | None = None,
    ) -> None:
        async with self._lock:
            call = self._call(call_sid)
            call.ended_at = utcnow()
            call.outcome = outcome
            if transcript is not None:
                call.transcript = transcript

    async def delete_person(self, caller_phone: str, name: str) -> bool:
        scope = (caller_phone, normalize_key(name))
        async with self._lock:
            existed = self._people.pop(scope, None) is not None
            for store in (self._facts, self._gifts, self._demo_batches):
                for key in [k for k in store if k[:2] == scope]:
                    del store[key]
            for call in self._calls.values():
                if call.caller_phone == caller_phone:
                    call.people = [n for n in call.people if normalize_key(n) != scope[1]]
            return existed

    async def edit_wish(self, caller_phone: str, name: str, old: str, new: str) -> Person | None:
        old_key, new_key = normalize_key(old), normalize_key(new)
        if not new_key:
            raise ValueError("A wish can't be empty")
        async with self._lock:
            person = self._people.get((caller_phone, normalize_key(name)))
            wish = next((w for w in person.wishes if w.key == old_key), None) if person else None
            if wish is None:
                return None
            if new_key != old_key and any(w.key == new_key for w in person.wishes):
                raise ValueError("That wish is already on the list")
            wish.item, wish.key = new.strip(), new_key
            person.updated_at = utcnow()
            return person.model_copy(deep=True)

    async def remove_good_deed(self, caller_phone: str, name: str, deed: str) -> bool:
        async with self._lock:
            person = self._people.get((caller_phone, normalize_key(name)))
            if person is None:
                return False
            kept = [d for d in person.good_deeds if d.deed != deed.strip()]
            changed = len(kept) != len(person.good_deeds)
            person.good_deeds = kept
            if changed:
                person.updated_at = utcnow()
            return changed

    async def edit_good_deed(self, caller_phone: str, name: str, old: str, new: str) -> bool:
        if not new.strip():
            raise ValueError("A good deed can't be empty")
        async with self._lock:
            person = self._people.get((caller_phone, normalize_key(name)))
            deed = next((d for d in person.good_deeds if d.deed == old.strip()), None) if person else None
            if deed is None:
                return False
            deed.deed = new.strip()
            person.updated_at = utcnow()
            return True

    async def rename_person(self, caller_phone: str, old: str, new: str) -> Person | None:
        new_name, old_key, new_key = new.strip(), normalize_key(old), normalize_key(new)
        if not new_key:
            raise ValueError("A name can't be empty")
        async with self._lock:
            person = self._people.get((caller_phone, old_key))
            if person is None:
                return None
            target = self._people.get((caller_phone, new_key)) if new_key != old_key else None
            if new_key == old_key:
                person.name, result = new_name, person
            elif target is None:
                del self._people[(caller_phone, old_key)]
                person.name, person.name_key = new_name, new_key
                self._people[(caller_phone, new_key)] = result = person
            else:
                del self._people[(caller_phone, old_key)]
                have = {w.key for w in target.wishes}
                target.wishes += [w for w in person.wishes if w.key not in have]
                seen = {d.deed for d in target.good_deeds}
                target.good_deeds += [d for d in person.good_deeds if d.deed not in seen]
                target.team = target.team or person.team
                target.created_at = min(target.created_at, person.created_at)
                result = target
            result.updated_at = utcnow()
            if new_key != old_key:
                for store in (self._facts, self._gifts):
                    for key in [k for k in store if k[:2] == (caller_phone, old_key)]:
                        record = store.pop(key)
                        record.name_key = new_key
                        store.setdefault((caller_phone, new_key, key[2]), record)  # keep the target's on a clash
                for key in [k for k in self._demo_batches if k[:2] == (caller_phone, old_key)]:
                    batch = self._demo_batches.pop(key)
                    self._demo_batches.setdefault((caller_phone, new_key, key[2]), batch)
            for call in self._calls.values():
                if call.caller_phone == caller_phone:
                    names, seen_keys = [], set()
                    for n in call.people:
                        n = new_name if normalize_key(n) == old_key else n
                        if normalize_key(n) not in seen_keys:
                            seen_keys.add(normalize_key(n))
                            names.append(n)
                    call.people = names
            return result.model_copy(deep=True)

    async def list_calls(self, limit: int = 100) -> list[CallRecord]:
        async with self._lock:
            calls = sorted(self._calls.values(), key=lambda c: c.started_at, reverse=True)
            return [c.model_copy(deep=True) for c in calls[:limit]]

    async def list_flagged_calls(self, limit: int = 100) -> list[CallRecord]:
        async with self._lock:
            flagged = [c for c in self._calls.values() if c.review_flags]
            flagged.sort(key=lambda c: c.started_at, reverse=True)
            return [c.model_copy(deep=True) for c in flagged[:limit]]
