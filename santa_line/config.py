"""Runtime configuration, read from environment variables (and a local .env file)."""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv
from santa_line_infra.ephemeral import application_uri


def _optional(name: str) -> str | None:
    value = os.environ.get(name, "").strip()
    return value or None


def _flag(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None or not value.strip():
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _storage_uri(*, auto_provision: bool = False) -> str | None:
    return application_uri(auto_provision=auto_provision)


@dataclass(frozen=True)
class Settings:
    openai_api_key: str | None
    model: str
    # e.g. "low" or "minimal": lower reasoning effort means a snappier voice reply.
    reasoning_effort: str | None

    # Resolved automatically at startup; an existing developer URI is optional.
    mongodb_uri: str | None
    # Unset: use the database named in MONGODB_URI, else "santa_line".
    mongodb_db: str | None

    # Twilio: the auth token enables X-Twilio-Signature validation on /twiml and /ws.
    twilio_auth_token: str | None
    # The app refuses to start without TWILIO_AUTH_TOKEN unless this is set (local testing only).
    allow_unsigned_requests: bool
    # Public https base URL (e.g. your ngrok URL). Used to build the wss:// URL and
    # to reconstruct the exact URL Twilio signed when behind a proxy.
    public_base_url: str | None

    # ConversationRelay voice settings
    tts_provider: str
    santa_voice: str | None
    language: str
    transcription_provider: str | None
    speech_model: str | None

    # Caller IDs shared by many people (e.g. the office main line). Callers from these
    # numbers are not recognised across calls, so they can't see each other's lists.
    shared_caller_ids: frozenset[str]

    # Optional phone number (E.164) for a human helper ("elf"); enables live transfer.
    elf_helpline_number: str | None

    # Bearer token for the read-only /api endpoints. Unset disables them.
    admin_token: str | None

    # Store call transcripts. Off by default for coworker privacy.
    store_transcripts: bool

    # Number shown on the status page.
    hotline_number: str = "+35312238851"
    openai_base_url: str | None = None
    enable_memory: bool = False
    workshop_demo: bool = False
    memory_embed_model: str = "voyage-4"
    auto_provision_mongodb: bool = True

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv()
        base_url = _optional("PUBLIC_BASE_URL")
        return cls(
            openai_api_key=_optional("OPENAI_API_KEY"),
            openai_base_url=_optional("OPENAI_BASE_URL"),
            enable_memory=_flag("ENABLE_MEMORY", False),
            workshop_demo=_flag("WORKSHOP_DEMO", False),
            memory_embed_model=_optional("MEMORY_EMBED_MODEL") or "voyage-4",
            model=_optional("MODEL") or "gpt-5-mini",
            reasoning_effort=_optional("REASONING_EFFORT"),
            mongodb_uri=_optional("MONGODB_URI"),
            auto_provision_mongodb=_flag("AUTO_PROVISION_MONGODB", True),
            mongodb_db=_optional("MONGODB_DB"),
            twilio_auth_token=_optional("TWILIO_AUTH_TOKEN"),
            allow_unsigned_requests=_flag("ALLOW_UNSIGNED_REQUESTS", False),
            public_base_url=base_url.rstrip("/") if base_url else None,
            tts_provider=_optional("TTS_PROVIDER") or "ElevenLabs",
            santa_voice=_optional("SANTA_VOICE"),
            language=_optional("LANGUAGE") or "en-US",
            transcription_provider=_optional("TRANSCRIPTION_PROVIDER"),
            speech_model=_optional("SPEECH_MODEL"),
            shared_caller_ids=frozenset(
                n.strip() for n in os.environ.get("SHARED_CALLER_IDS", "").split(",") if n.strip()
            ),
            elf_helpline_number=_optional("ELF_HELPLINE_NUMBER"),
            admin_token=_optional("ADMIN_TOKEN"),
            store_transcripts=_flag("STORE_TRANSCRIPTS", False),
            hotline_number=_optional("HOTLINE_NUMBER") or "+35312238851",
        )
