"""The storage contract the voice agent depends on.

Implement this protocol to plug in a different backend. ``MongoRepository`` is
the production implementation; ``MemoryRepository`` is for local runs and tests.
"""

from __future__ import annotations

from typing import Protocol

from .models import CallRecord, Person, TranscriptLine
from .facts import Gift, MemoryFact


class SantaRepository(Protocol):
    async def init(self) -> None:
        """Prepare the backend (connect, create indexes). Called once at startup."""

    async def close(self) -> None: ...

    # People on Santa's list
    async def find_people(self, caller_phone: str) -> list[Person]: ...

    async def get_person(self, caller_phone: str, name: str) -> Person | None: ...

    async def upsert_person(
        self, caller_phone: str, name: str, team: str | None = None
    ) -> Person: ...

    async def add_wishes(
        self, caller_phone: str, name: str, items: list[str]
    ) -> Person:
        """Add wishes, skipping any already on the list. Creates the person if needed."""

    async def remove_wish(
        self, caller_phone: str, name: str, item: str
    ) -> tuple[Person | None, str | None]:
        """Remove the best-matching wish. Returns (person, removed item text or None)."""

    async def add_good_deed(
        self, caller_phone: str, name: str, deed: str
    ) -> Person: ...

    async def list_people(self, limit: int = 100, skip: int = 0) -> list[Person]: ...

    # Optional cross-call memory (tools are gated by ENABLE_MEMORY).
    async def remember_fact(self, caller_phone: str, name: str, text: str, **metadata) -> MemoryFact: ...

    async def recall_facts(
        self, caller_phone: str, name: str, query: str = "", limit: int = 5
    ) -> list[MemoryFact]: ...

    async def forget_fact(self, caller_phone: str, name: str, text: str) -> bool: ...

    async def list_memories(self, caller_phone: str, name: str, limit: int = 200) -> list[MemoryFact]: ...

    async def set_memory_consent(self, caller_phone: str, name: str, allowed: bool) -> None: ...

    async def record_gift(self, caller_phone: str, name: str, item: str, year: int | None,
                          status: str, source: str = "caller_reported", **metadata) -> Gift: ...

    async def gift_history(self, caller_phone: str, name: str, limit: int = 100) -> list[Gift]: ...

    async def get_demo_batch(self, phone: str, name: str, batch_id: str) -> dict | None: ...

    async def save_demo_batch(self, phone: str, name: str, batch: dict) -> None: ...

    async def list_demo_batches(self, phone: str, name: str) -> list[dict]: ...

    async def clear_demo_history(self, phone: str, name: str) -> dict: ...

    # Calls
    async def start_call(self, call_sid: str, caller_phone: str) -> None: ...

    async def add_person_to_call(self, call_sid: str, name: str) -> None: ...

    async def flag_call(self, call_sid: str, concern: str) -> None: ...

    async def end_call(
        self,
        call_sid: str,
        outcome: str,
        transcript: list[TranscriptLine] | None = None,
    ) -> None: ...

    async def list_flagged_calls(self, limit: int = 100) -> list[CallRecord]: ...

    async def list_calls(self, limit: int = 100) -> list[CallRecord]:
        """Most recent calls first (transcripts included only if they were stored)."""

    # Organizer edits (used by the Santa's List page). Exact-text matches, not fuzzy.
    async def delete_person(self, caller_phone: str, name: str) -> bool:
        """Remove the person and everything stored about them (memory facts, gifts, history,
        and their name on call records). Returns False if they weren't on the list."""

    async def edit_wish(self, caller_phone: str, name: str, old: str, new: str) -> Person | None:
        """Replace one wish in place. None if the person or wish is missing;
        ValueError if ``new`` is empty or already on the list."""

    async def remove_good_deed(self, caller_phone: str, name: str, deed: str) -> bool: ...

    async def edit_good_deed(self, caller_phone: str, name: str, old: str, new: str) -> bool: ...

    async def rename_person(self, caller_phone: str, old: str, new: str) -> Person | None:
        """Fix a mis-heard name. If ``new`` already exists for this caller the two are merged
        (wishes and deeds combined without duplicates, memory moved over). None if ``old`` is
        missing; ValueError if ``new`` is empty."""


