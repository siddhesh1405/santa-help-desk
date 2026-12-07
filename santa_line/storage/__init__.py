from __future__ import annotations

from ..config import Settings
from .base import SantaRepository
from .memory import MemoryRepository
from .models import CallRecord, Person, GoodDeed, ReviewFlag, TranscriptLine, Wish


def create_repository(settings: Settings) -> SantaRepository:
    """MongoDB when MONGODB_URI is set, otherwise the in-memory store."""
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
