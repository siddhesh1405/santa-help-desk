"""HTTP + WebSocket entry points.

  POST /twiml       Twilio voice webhook for the phone number; returns ConversationRelay TwiML.
  POST /call-ended  <Connect action> callback after the AI session ends (hang up or transfer).
  WS   /ws          ConversationRelay WebSocket.
  GET  /health      Liveness check.
  GET  /           Public status page (hotline number + component health).
  GET  /api/...     Read-only view of Santa's list for the elves (needs ADMIN_TOKEN).
"""

from __future__ import annotations

import asyncio
import hmac
import json
import logging
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlencode
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel
from twilio.twiml.voice_response import Connect, VoiceResponse

from .config import Settings, _storage_uri
from dataclasses import replace
from .llm import Brain, OpenAIBrain
from .explorer import install_explorer
from .list_page import install_list
from .prompts import NO_HELPER_LINE, SESSION_ERROR_LINE, WELCOME_GREETING
from .prompts import welcome_greeting
from .relay import RelaySession, SessionRejected, SocketClosed
from .status import PAGE, collect
from .security import (
    call_token,
    call_token_valid,
    public_base,
    public_url,
    signature_valid,
    to_ws,
)
from .storage import SantaRepository, create_repository

log = logging.getLogger("santa_line")

# A spoken fallback voice for the few lines Twilio <Say>s after the AI session ends.
SAY_VOICE = "Polly.Matthew-Neural"

class PhoneLookup(BaseModel):
    phone: str


# How long the per-call WebSocket URL issued in /twiml stays valid.
WS_TOKEN_TTL = 300


def create_app(
    settings: Settings | None = None,
    *,
    repo: SantaRepository | None = None,
    brain: Brain | None = None,
) -> FastAPI:
    settings = settings or Settings.from_env()
    if not settings.twilio_auth_token and not settings.allow_unsigned_requests:
        raise RuntimeError(
            "TWILIO_AUTH_TOKEN is required so only Twilio can reach the voice endpoints. "
            "For local testing without it, set ALLOW_UNSIGNED_REQUESTS=true."
        )
    if brain is None and not settings.openai_api_key:
        raise RuntimeError("OPENAI_API_KEY is required")
    if repo is None:
        if not settings.mongodb_uri:
            log.info("Preparing MongoDB storage; saved cluster credentials are reused automatically")
            settings = replace(settings, mongodb_uri=_storage_uri(auto_provision=settings.auto_provision_mongodb))
        repo = create_repository(settings)
    if brain is None:
        if not settings.openai_api_key:
            raise RuntimeError("OPENAI_API_KEY is required")
        brain = OpenAIBrain(
            settings.openai_api_key,
            settings.model,
            helper_available=bool(settings.elf_helpline_number),
            store_transcripts=settings.store_transcripts,
            reasoning_effort=settings.reasoning_effort,
            base_url=settings.openai_base_url,
            enable_memory=settings.enable_memory,
            workshop_demo=settings.workshop_demo,
        )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await repo.init()
        log.info("storage: %s", type(repo).__name__)
        if not settings.twilio_auth_token:
            log.warning(
                "ALLOW_UNSIGNED_REQUESTS is on: anyone who can reach this server can open a call session"
            )
        yield
        await repo.close()

    app = FastAPI(title="Santa Line", lifespan=lifespan)
    app.state.settings = settings
    app.state.repo = repo
    # CallSid -> token expiry, so each per-call WebSocket URL can only be used once.
    used_call_sids: dict[str, int] = {}

    # Twilio webhooks -------------------------------------------------------

    async def verify_twilio(request: Request) -> dict[str, str]:
        form = {k: str(v) for k, v in (await request.form()).items()}
        if settings.twilio_auth_token:
            url = public_url(request.url, request.headers, settings.public_base_url)
            params = form if request.method == "POST" else {}
            if not signature_valid(
                settings.twilio_auth_token, url, params, request.headers.get("x-twilio-signature")
            ):
                log.warning("rejected request to %s: bad Twilio signature", request.url.path)
                raise HTTPException(status_code=403, detail="invalid signature")
        return form

    def twiml(response: VoiceResponse) -> Response:
        return Response(content=str(response), media_type="text/xml")

    @app.api_route("/twiml", methods=["GET", "POST"])
    async def incoming_call(request: Request, form: dict[str, str] = Depends(verify_twilio)):
        ws_url = to_ws(public_base(request.url, request.headers, settings.public_base_url)) + "/ws"
        call_sid = form.get("CallSid") or request.query_params.get("CallSid", "")
        if settings.twilio_auth_token and call_sid:
            expires = int(time.time()) + WS_TOKEN_TTL
            token = call_token(settings.twilio_auth_token, call_sid, expires)
            ws_url += "?" + urlencode({"cs": call_sid, "exp": expires, "t": token})
        relay_attrs: dict[str, Any] = {
            "url": ws_url,
            "welcome_greeting": welcome_greeting(settings.enable_memory),
            "tts_provider": settings.tts_provider,
            "language": settings.language,
            "interruptible": "any",
            "hints": "Santa,Rudolph,reindeer,elves,North Pole,Christmas,Mrs. Claus,naughty list,nice list",
        }
        if settings.santa_voice:
            relay_attrs["voice"] = settings.santa_voice
        if settings.transcription_provider:
            relay_attrs["transcription_provider"] = settings.transcription_provider
        if settings.speech_model:
            relay_attrs["speech_model"] = settings.speech_model

        response = VoiceResponse()
        connect = Connect(action="/call-ended", method="POST")
        connect.conversation_relay(**relay_attrs)
        response.append(connect)
        return twiml(response)

    @app.post("/call-ended")
    async def call_ended(form: dict[str, str] = Depends(verify_twilio)):
        response = VoiceResponse()
        try:
            handoff = json.loads(form.get("HandoffData") or "{}")
        except json.JSONDecodeError:
            handoff = {}
        reason = handoff.get("reason") if isinstance(handoff, dict) else None

        if reason == "transfer":
            if settings.elf_helpline_number:
                response.dial(settings.elf_helpline_number)
            else:
                response.say(NO_HELPER_LINE, voice=SAY_VOICE)
        elif reason != "goodbye" and form.get("ErrorCode"):
            log.error(
                "ConversationRelay session ended with error %s: %s",
                form.get("ErrorCode"),
                form.get("ErrorMessage"),
            )
            response.say(SESSION_ERROR_LINE, voice=SAY_VOICE)
        response.hangup()
        return twiml(response)

    # ConversationRelay WebSocket -------------------------------------------

    @app.websocket("/ws")
    async def relay_socket(websocket: WebSocket):
        expected_call_sid = None
        if settings.twilio_auth_token:
            url = public_url(
                websocket.url, websocket.headers, settings.public_base_url, websocket=True
            )
            params = websocket.query_params
            now = time.time()
            for sid in [s for s, exp in used_call_sids.items() if exp < now]:
                del used_call_sids[sid]
            expected_call_sid = params.get("cs", "")
            if not (
                signature_valid(
                    settings.twilio_auth_token, url, {}, websocket.headers.get("x-twilio-signature")
                )
                and call_token_valid(
                    settings.twilio_auth_token,
                    expected_call_sid,
                    params.get("exp", ""),
                    params.get("t", ""),
                    now,
                )
                and expected_call_sid not in used_call_sids
            ):
                log.warning("rejected WebSocket: bad signature, token or replay")
                await websocket.close(code=1008)
                return
            used_call_sids[expected_call_sid] = int(params["exp"])
        await websocket.accept()

        send_lock = asyncio.Lock()

        async def send_json(payload: dict[str, Any]) -> None:
            async with send_lock:
                try:
                    await websocket.send_text(json.dumps(payload))
                except Exception as exc:  # disconnects surface as several exception types
                    raise SocketClosed() from exc

        session = RelaySession(
            send_json,
            repo,
            brain,
            helper_available=bool(settings.elf_helpline_number),
            store_transcripts=settings.store_transcripts,
            shared_caller_ids=settings.shared_caller_ids,
            enable_memory=settings.enable_memory,
            workshop_demo=settings.workshop_demo,
            expected_call_sid=expected_call_sid,
        )
        try:
            while True:
                raw = await websocket.receive_text()
                try:
                    message = json.loads(raw)
                except json.JSONDecodeError:
                    log.warning("dropping non-JSON WebSocket message")
                    continue
                if isinstance(message, dict):
                    await session.handle(message)
        except SessionRejected:
            log.warning("rejected WebSocket: setup callSid does not match its URL")
            await websocket.close(code=1008)
        except (WebSocketDisconnect, RuntimeError, KeyError):
            pass  # caller hung up (RuntimeError/KeyError: socket already closed / non-text frame)
        finally:
            await session.close()

    # Health + elves' read-only API ------------------------------------------

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    started_at = time.time()

    @app.get("/", response_class=HTMLResponse)
    async def status_page():
        return PAGE

    @app.get("/api/status")
    async def status():
        return await collect(settings, repo, started_at)

    def require_admin(request: Request) -> None:
        if not settings.admin_token:
            raise HTTPException(status_code=404)
        supplied = request.headers.get("authorization", "")
        expected = f"Bearer {settings.admin_token}"
        if not hmac.compare_digest(supplied.encode(), expected.encode()):
            raise HTTPException(status_code=401, detail="unauthorized")

    @app.get("/api/people", dependencies=[Depends(require_admin)])
    async def list_people(limit: int = 100, skip: int = 0):
        limit = max(1, min(limit, 500))
        people = await repo.list_people(limit=limit, skip=max(0, skip))
        return [c.model_dump(mode="json") for c in people]

    # POST with a JSON body, so phone numbers stay out of URLs and access logs.
    @app.post("/api/people/lookup", dependencies=[Depends(require_admin)])
    async def people_for_phone(lookup: PhoneLookup):
        phone = lookup.phone
        return [c.model_dump(mode="json") for c in await repo.find_people(phone)]

    @app.get("/api/calls/flagged", dependencies=[Depends(require_admin)])
    async def flagged_calls(limit: int = 100):
        calls = await repo.list_flagged_calls(limit=max(1, min(limit, 500)))
        return [c.model_dump(mode="json") for c in calls]

    install_explorer(app, settings, repo, require_admin)
    install_list(app, repo, require_admin)
    return app


def free_port(port: int) -> list[int]:
    """Kill any other process listening on ``port`` and return the PIDs stopped.

    Uses ``lsof`` (macOS/Linux). Sends SIGTERM, then SIGKILL for anything still
    holding the port after about 3 seconds. Does nothing if lsof is unavailable.
    """
    import signal
    import subprocess

    def listeners() -> list[int]:
        try:
            out = subprocess.run(
                ["lsof", "-t", f"-iTCP:{port}", "-sTCP:LISTEN"],
                capture_output=True, text=True, timeout=5,
            ).stdout
        except (OSError, subprocess.SubprocessError):
            return []
        return [int(p) for p in out.split() if p.isdigit() and int(p) != os.getpid()]

    pids = listeners()
    for pid in pids:
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    for _ in range(30):
        if not listeners():
            break
        time.sleep(0.1)
    else:
        for pid in listeners():
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        time.sleep(0.3)
    return pids


def run() -> None:
    import sys

    import uvicorn
    from dotenv import load_dotenv

    load_dotenv()  # before logging, so LOG_LEVEL in .env applies
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    # "build" when running the workshop scaffold (PYTHONPATH=build), else "final".
    log.info("running: %s", Path(__file__).resolve().parents[1].name == "build" and "build" or "final")
    try:
        app = create_app()
    except RuntimeError as exc:  # e.g. missing TWILIO_AUTH_TOKEN / OPENAI_API_KEY
        sys.exit(f"santa-line: {exc}")
    port = int(os.environ.get("PORT", "8000"))
    if stopped := free_port(port):
        log.warning("port %s was in use; stopped PID(s) %s", port, stopped)
    uvicorn.run(
        app,
        host=os.environ.get("HOST", "0.0.0.0"),
        port=port,
        proxy_headers=True,
        forwarded_allow_ips="*",
    )


if __name__ == "__main__":
    run()
