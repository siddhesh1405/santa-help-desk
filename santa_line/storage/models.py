"""Data model for Santa's list.

Documents are shaped so they map 1:1 onto MongoDB collections:

- ``people``: one document per (caller_phone, name). Holds the wish list
  and good deeds. Unique index on ``(caller_phone, name_key)``.
- ``calls``: one document per phone call (keyed by Twilio CallSid). Holds call
  metadata, any review flags raised during the call and, only when
  STORE_TRANSCRIPTS is on, the transcript.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

from pydantic import BaseModel, Field


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


_NON_WORD = re.compile(r"[^\w\s]")
_SPACES = re.compile(r"\s+")


def normalize_key(text: str) -> str:
    """Case/punctuation-insensitive key, so "Emma" == "emma." and "Noise-cancelling Headphones!" == "noisecancelling headphones"."""
    return _SPACES.sub(" ", _NON_WORD.sub("", text.lower())).strip()


class Wish(BaseModel):
    item: str
    key: str
    added_at: datetime = Field(default_factory=utcnow)


class GoodDeed(BaseModel):
    deed: str
    added_at: datetime = Field(default_factory=utcnow)


class Person(BaseModel):
    caller_phone: str
    name: str
    name_key: str
    team: str | None = None
    memory_consent: bool = False
    wishes: list[Wish] = Field(default_factory=list)
    good_deeds: list[GoodDeed] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class ReviewFlag(BaseModel):
    concern: str
    added_at: datetime = Field(default_factory=utcnow)


class TranscriptLine(BaseModel):
    role: str
    text: str


class CallRecord(BaseModel):
    call_sid: str
    caller_phone: str
    started_at: datetime = Field(default_factory=utcnow)
    ended_at: datetime | None = None
    outcome: str | None = None
    people: list[str] = Field(default_factory=list)
    review_flags: list[ReviewFlag] = Field(default_factory=list)
    transcript: list[TranscriptLine] | None = None


def match_wish(wishes: list[Wish], item: str) -> Wish | None:
    """Find the wish a caller most likely means: exact key match first, then substring."""
    key = normalize_key(item)
    if not key:
        return None
    for wish in wishes:
        if wish.key == key:
            return wish
    for wish in wishes:
        if key in wish.key or wish.key in key:
            return wish
    return None
