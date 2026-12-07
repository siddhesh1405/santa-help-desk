"""Small, caller-scoped facts and the bounded local keyword fallback (pre-built)."""

from datetime import datetime
from typing import Literal
from hashlib import sha256

from pydantic import BaseModel, Field

from .models import normalize_key, utcnow

MAX_FACT_LEN = 300
MAX_RECALL = 10
FALLBACK_WINDOW = 100


class MemoryFact(BaseModel):
    caller_phone: str
    name_key: str
    fact_key: str
    text: str
    subject: str = "general"
    period: Literal["current", "past"] = "current"
    year: int | None = Field(default=None, ge=1900, le=2200)
    source: Literal["caller_reported", "workshop_fiction"] = "caller_reported"
    batch_id: str | None = None
    source_message_ids: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)
    score: float | None = None


class Gift(BaseModel):
    caller_phone: str
    name_key: str
    gift_key: str
    item: str = Field(min_length=1, max_length=120)
    year: int | None = Field(default=None, ge=1900, le=2200)
    status: Literal["wished_for", "ordered", "received"]
    source: Literal["caller_reported", "workshop_fiction"] = "caller_reported"
    batch_id: str | None = None
    source_message_ids: list[str] = Field(default_factory=list)
    updated_at: datetime = Field(default_factory=utcnow)


def make_fact(phone: str, name: str, text: str, **metadata) -> MemoryFact:
    text = fact_text(text)
    subject = normalize_key(str(metadata.pop("subject", "general")))[:60] or "general"
    # A changed statement becomes a new dated record, rather than erasing history.
    key = sha256(f"{subject}|{normalize_key(text)}|{metadata.get('year')}|{metadata.get('period', 'current')}".encode()).hexdigest()
    if metadata.get("batch_id"):
        key = sha256(f"demo|{metadata['batch_id']}|{key}".encode()).hexdigest()
    return MemoryFact(caller_phone=phone, name_key=normalize_key(name),
                      fact_key=key, text=text, subject=subject, **metadata)


def make_gift(phone: str, name: str, item: str, year: int | None, status: str, source: str, **metadata) -> Gift:
    item = item.strip()
    if not normalize_key(item):
        raise ValueError("gift must contain text")
    key = sha256(f"{normalize_key(item)}|{year}".encode()).hexdigest()
    if metadata.get("batch_id"):
        key = sha256(f"demo|{metadata['batch_id']}|{key}".encode()).hexdigest()
    return Gift(caller_phone=phone, name_key=normalize_key(name), gift_key=key,
                item=item, year=year, status=status, source=source, **metadata)


def fact_text(text: str) -> str:
    text = text.strip()
    if not normalize_key(text) or len(text) > MAX_FACT_LEN:
        raise ValueError(f"fact must contain text and be at most {MAX_FACT_LEN} characters")
    return text


def recall_limit(limit: int) -> int:
    return max(1, min(limit, MAX_RECALL))


def keyword_facts(facts: list[MemoryFact], query: str, limit: int) -> list[MemoryFact]:
    """Rank token overlap in the caller's latest 100 facts; no semantic guarantees."""
    words = set(normalize_key(query).split())
    ordered = sorted(facts, key=lambda f: f.updated_at, reverse=True)[:FALLBACK_WINDOW]
    if words:
        scored = [(len(words & set(normalize_key(f.text).split())), f) for f in ordered]
        ordered = [f for score, f in sorted(scored, key=lambda pair: pair[0], reverse=True) if score]
    return ordered[:recall_limit(limit)]
