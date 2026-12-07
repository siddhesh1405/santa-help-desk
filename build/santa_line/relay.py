"""One ConversationRelay WebSocket session (one phone call).

ConversationRelay does speech-to-text and text-to-speech; we exchange JSON over the
WebSocket: it sends ``setup``, ``prompt``, ``interrupt``, ``dtmf`` and ``error``
messages, and we reply with ``text`` tokens and, to hand the call back to TwiML,
an ``end`` message.

Each LLM turn runs as its own asyncio task so the receive loop keeps reading while
Santa talks. That is what lets an ``interrupt`` (the caller talking over Santa)
cancel the turn in flight.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from collections.abc import Awaitable, Callable, Collection
from typing import Any

from .llm import Brain, History
from .prompts import ERROR_LINE, GOODBYE_FALLBACK, TIME_UP_LINE, TRANSFER_LINE, WELCOME_GREETING
from .prompts import welcome_greeting
from .storage import SantaRepository, TranscriptLine
from .tools import CallContext

log = logging.getLogger(__name__)

SendJson = Callable[[dict[str, Any]], Awaitable[None]]

# Roughly how fast TTS speaks, used to let the goodbye finish before ending the session.
WORDS_PER_SECOND = 2.6
MAX_GOODBYE_WAIT = 25.0

MAX_PROMPT_CHARS = 2000
MAX_TURNS = 60
MAX_CALL_SECONDS = 15 * 60


class SocketClosed(Exception):
    """Raised by the send function once the WebSocket is gone (caller hung up)."""


class SessionRejected(Exception):
    """The setup message doesn't match the call this WebSocket was issued for."""


def speech_seconds(text: str) -> float:
    return min(MAX_GOODBYE_WAIT, 1.0 + len(text.split()) / WORDS_PER_SECOND)


# Placeholder "numbers" Twilio puts in From when caller ID is withheld
# (ANONYMOUS, RESTRICTED, UNKNOWN, BLOCKED spelled on a keypad).
WITHHELD_PLACEHOLDERS = {"266696687", "7378742833", "86282452253", "2562533"}


def caller_key(from_number: str | None, call_sid: str, shared: Collection[str] = ()) -> str:
    """Key people by the calling phone. Withheld or shared numbers get a per-call key."""
    number = (from_number or "").strip()
    if (
        not number
        or number.lower() in {"anonymous", "restricted", "unknown", "private", "blocked"}
        or number.lstrip("+") in WITHHELD_PLACEHOLDERS
        or number in shared
    ):
        return f"anonymous:{call_sid}"
    return number


class RelaySession:
    def __init__(
        self,
        send_json: SendJson,
        repo: SantaRepository,
        brain: Brain,
        *,
        helper_available: bool = False,
        store_transcripts: bool = False,
        enable_memory: bool = False,
        workshop_demo: bool = False,
        shared_caller_ids: Collection[str] = (),
        expected_call_sid: str | None = None,
        goodbye_wait: Callable[[str], float] = speech_seconds,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._send = send_json
        self._repo = repo
        self._brain = brain
        self._helper_available = helper_available
        self._store_transcripts = store_transcripts
        self._enable_memory = enable_memory
        self._workshop_demo = workshop_demo
        self._shared_caller_ids = shared_caller_ids
        self._expected_call_sid = expected_call_sid
        self._goodbye_wait = goodbye_wait
        self._clock = clock

        self.ctx: CallContext | None = None
        # ConversationRelay speaks the greeting itself; seed it so the model knows it asked for a name.
        self.history: History = [{"role": "assistant", "content": welcome_greeting(enable_memory)}]
        self.outcome = "caller_hung_up"
        self._turn: asyncio.Task[None] | None = None
        self._turn_start = 0  # history index of the current turn's first reply item
        self._turns = 0
        self._started_at = clock()
        self._cycle_text = ""  # tokens sent since the last last:true (still queued for TTS)
        self._ending: asyncio.Task[None] | None = None
        self._closed = False

    @property
    def ending(self) -> bool:
        return self._ending is not None

    # Inbound messages -------------------------------------------------------

    async def handle(self, message: dict[str, Any]) -> None:
        kind = message.get("type")
        if kind == "setup":
            await self._on_setup(message)
        elif self.ctx is None:
            log.warning("ignoring %s before setup", kind)
        elif kind == "prompt":
            await self._on_prompt(message)
        elif kind == "interrupt":
            await self._on_interrupt(message)
        elif kind == "dtmf":
            log.info("call %s dtmf %s", self.ctx.call_sid, message.get("digit"))
        elif kind == "error":
            log.error("ConversationRelay error on %s: %s", self.ctx.call_sid, message.get("description"))
        else:
            log.warning("unknown ConversationRelay message type %r", kind)

    async def _on_setup(self, message: dict[str, Any]) -> None:
        if self.ctx is not None:
            log.warning("ignoring repeated setup on %s", self.ctx.call_sid)
            return
        # TODO(3.1): Create the per-call context. See RUNBOOK.md section 3.1.
        #   1. Read call_sid from message["callSid"] (fall back to "sessionId", then "unknown").
        #   2. If self._expected_call_sid is set and differs from call_sid, raise SessionRejected(call_sid).
        #   3. phone = caller_key(message.get("from"), call_sid, self._shared_caller_ids)
        #   4. self.ctx = CallContext(call_sid=..., caller_phone=phone, repo=self._repo,
        #                             helper_available=self._helper_available,
        #                             enable_memory=self._enable_memory,
        #                             workshop_demo=self._workshop_demo)
        #   5. self._started_at = self._clock(); log.info("call %s connected", call_sid)
        #   6. await self._repo.start_call(call_sid, phone) — catch and log.exception() any error,
        #      a storage hiccup must not kill the call.
        log.info("TODO 3.1: setup received for %s", message.get("callSid"))

    async def _on_prompt(self, message: dict[str, Any]) -> None:
        # TODO(3.2): Start Santa's reply WITHOUT blocking the receive loop. See RUNBOOK.md 3.2.
        #   1. Return early for partial transcripts (message.get("last") is False).
        #   2. text = voicePrompt, stripped and cut to MAX_PROMPT_CHARS. Return if empty or self.ending.
        #   3. await self._cancel_turn(); then self._cycle_text = "" (that text has been played).
        #   4. Append {"role": "user", "content": text} to self.history; self._turns += 1.
        #   5. If self._turns > MAX_TURNS or the call is older than MAX_CALL_SECONDS:
        #      self._begin_ending(TIME_UP_LINE, "time_limit") and return.
        #   6. self._turn_start = len(self.history)
        #   7. self._turn = asyncio.create_task(self._run_turn())
        log.info("TODO 3.2: caller said something")

    async def _on_interrupt(self, message: dict[str, Any]) -> None:
        # TODO(3.3): The caller talked over Santa. See RUNBOOK.md 3.3.
        #   1. Return if self.ending (the goodbye can't be interrupted).
        #   2. await self._cancel_turn(); self._cycle_text = ""
        #   3. If message has "utteranceUntilInterrupt", call self._trim_to_heard(str(heard)).
        log.info("TODO 3.3: caller interrupted")

    def _trim_to_heard(self, heard: str) -> None:
        """Keep history honest: the caller only heard Santa up to the interruption.

        One talk cycle can span several assistant text items (text, tool call, more
        text). Keep the items fully heard, cut the one the caller interrupted, and
        drop the rest. Tool call items stay so every function_call keeps its output.
        """
        # TODO(3.3): Walk self.history[self._turn_start:]. Compare whitespace-normalized
        # text (" ".join(s.split())). Keep non-assistant items as they are; keep assistant
        # items the caller heard in full; truncate the one they were cut off in (drop it if
        # nothing of it was heard); drop later assistant items. Assign with self.history[:] = ...
        return

    # Turns -----------------------------------------------------------------

    async def _cancel_turn(self) -> None:
        turn, self._turn = self._turn, None
        if turn is None:
            return
        if not turn.done():
            turn.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await turn
        elif not turn.cancelled() and turn.exception():
            log.debug("previous turn ended with %r", turn.exception())

    async def _run_turn(self) -> None:
        # TODO(3.2): One turn of Santa talking. See RUNBOOK.md 3.2.
        #   1. ctx = self.ctx; reset ctx.action = ctx.action_text = None
        #   2. await self._brain.respond(self.history, ctx, self._send_token)
        #      - let asyncio.CancelledError and SocketClosed propagate
        #      - any other Exception: log.exception(...), speak ERROR_LINE with last=True, return
        #   3. Then: ctx.action == "end"      -> self._begin_ending(ctx.action_text or GOODBYE_FALLBACK, "goodbye")
        #            ctx.action == "transfer" -> self._begin_ending(TRANSFER_LINE, "transfer")
        #            otherwise                -> await self._send_text("", last=True)
        #   4. Wrap it all so a SocketClosed (caller hung up) is logged at info, not raised.
        raise NotImplementedError("TODO 3.2: _run_turn")

    def _begin_ending(self, line: str, reason: str) -> None:
        self.outcome = reason
        self.history.append({"role": "assistant", "content": line})
        queued = f"{self._cycle_text} {line}"
        # Its own task, so neither interruptions nor this turn finishing can cancel it.
        self._ending = asyncio.create_task(self._end_session(line, queued, reason))

    async def _end_session(self, line: str, queued: str, reason: str) -> None:
        assert self.ctx is not None
        # TODO(4.5): This naive version sends `end` straight after the goodbye, and
        # ConversationRelay doesn't wait for speech to finish, so Santa gets cut off
        # mid-sentence. See RUNBOOK.md 4.5:
        #   - send the line with interruptible=False
        #   - await asyncio.sleep(self._goodbye_wait(queued)) before sending `end`
        #   - catch SocketClosed (the caller may hang up first) and log it at info
        # Done when: `make test-build S=4` passes, and a test call hears the whole goodbye.
        await self._send_text(line, last=True)
        handoff = {"reason": reason, "callSid": self.ctx.call_sid}
        await self._send({"type": "end", "handoffData": json.dumps(handoff)})

    async def _send_token(self, token: str) -> None:
        # LLM deltas are word fragments: forward them exactly as streamed.
        await self._send_text(token, last=False, own_line=False)

    async def _send_text(
        self,
        token: str,
        *,
        last: bool,
        interruptible: bool | None = None,
        own_line: bool = True,
    ) -> None:
        if (
            own_line
            and token
            and self._cycle_text
            and not self._cycle_text[-1].isspace()
            and not token[0].isspace()
        ):
            token = " " + token  # a fixed line after streamed text: "Dana! Ho ho ho", not "Dana!Ho"
        payload: dict[str, Any] = {"type": "text", "token": token, "last": last}
        if interruptible is not None:
            payload["interruptible"] = interruptible
        self._cycle_text = "" if last else self._cycle_text + token
        await self._send(payload)

    # Teardown --------------------------------------------------------------

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        await self._cancel_turn()
        if self._ending and not self._ending.done():
            self._ending.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._ending
        if self.ctx is None:
            return
        transcript = self.transcript() if self._store_transcripts else None
        try:
            await self._repo.end_call(self.ctx.call_sid, self.outcome, transcript)
        except Exception:
            log.exception("could not record call end for %s", self.ctx.call_sid)
        log.info("call %s closed (%s)", self.ctx.call_sid, self.outcome)

    def transcript(self) -> list[TranscriptLine]:
        lines = []
        for item in self.history:
            role = item.get("role")
            if role in ("user", "assistant") and item.get("content"):
                lines.append(TranscriptLine(role="caller" if role == "user" else "santa", text=item["content"]))
        return lines
