from __future__ import annotations

from ..config import Settings
from .base import SantaRepository
from .memory import MemoryRepository
from .models import CallRecord, Person, GoodDeed, ReviewFlag, TranscriptLine, Wish


def create_repository(settings: Settings) -> SantaRepository:
    """MongoDB when MONGODB_URI is set, otherwise the in-memory store."""
    # MONGODB BACKEND (RUNBOOK 5.3): this is the single switch between backends.
    # The MongoDB code to finish lives in storage/mongo.py (the TODO(5.3) methods).
    # To plug in a different database, add another branch here that returns an
    # object implementing SantaRepository (storage/base.py).
    if settings.mongodb_uri:
        from .mongo import MongoRepository

        return MongoRepository(settings.mongodb_uri, settings.mongodb_db,
                               enable_memory=settings.enable_memory,
                               memory_embed_model=settings.memory_embed_model)
    return MemoryRepository()


__all__ = [
    "CallRecord",
    "Person",
    "GoodDeed",
    "MemoryRepository",
    "ReviewFlag",
    "SantaRepository",
    "TranscriptLine",
    "Wish",
    "create_repository",
]
