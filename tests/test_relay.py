from __future__ import annotations

import asyncio
import json

import pytest

from conftest import FakeBrain, call_tool, fails, say

from santa_line.prompts import WELCOME_GREETING
from santa_line.relay import RelaySession, caller_key
from santa_line.storage import MemoryRepository

SETUP = {"type": "setup", "callSid": "CA123", "from": "+15555550100", "to": "+15555550000"}


class Harness:
    def __init__(self, brain, **kwargs):
        self.sent: list[dict] = []
        self.repo = MemoryRepository()
        self.session = RelaySession(self._send, self.repo, brain, goodbye_wait=lambda _: 0, **kwargs)

    async def _send(self, payload):
        self.sent.append(payload)

    async def prompt(self, text):
        await self.session.handle({"type": "prompt", "voicePrompt": text, "lang": "en-US", "last": True})

    async def settle(self):
        if self.session._turn:
            await self.session._turn
        if self.session._ending:  # created by the turn, so read it afterwards
            await self.session._ending

    def texts(self):
        return [m for m in self.sent if m["type"] == "text"]


def test_caller_key():
    assert caller_key("+15555550100", "CA1") == "+15555550100"
    assert caller_key("anonymous", "CA1") == "anonymous:CA1"
    assert caller_key(None, "CA1") == "anonymous:CA1"


async def test_streams_tokens_then_finalizes():
    h = Harness(FakeBrain(say("Ho ho ", "ho!")))
    await h.session.handle(SETUP)
    await h.prompt("Hi Santa")
    await h.settle()
    assert h.texts() == [
        {"type": "text", "token": "Ho ho ", "last": False},
        {"type": "text", "token": "ho!", "last": False},
        {"type": "text", "token": "", "last": True},
    ]
    assert h.session.history == [
        {"role": "assistant", "content": WELCOME_GREETING},
        {"role": "user", "content": "Hi Santa"},
        {"role": "assistant", "content": "Ho ho ho!"},
    ]


async def test_ignores_messages_before_setup_and_partial_prompts():
    brain = FakeBrain()
    h = Harness(brain)
    await h.prompt("too early")
    await h.session.handle(SETUP)
    await h.session.handle({"type": "prompt", "voicePrompt": "partial", "last": False})
    assert brain.calls == 0


async def test_interrupt_cancels_turn_and_trims_history():
    h = Harness(FakeBrain(say("Ho ", "ho ", "ho, ", "what ", "a ", "long ", "story", delay=0.05)))
    await h.session.handle(SETUP)
    await h.prompt("Tell me a story")
    await asyncio.sleep(0.12)
    await h.session.handle({"type": "interrupt", "utteranceUntilInterrupt": "Ho ho", "durationUntilInterruptMs": 500})
    assert h.session._turn is None
    assert h.session.history[-1]["role"] == "assistant"
    assert h.session.history[-1]["content"].strip() == "Ho ho"
    assert not any(m.get("last") for m in h.texts())  # cancelled turn never finalized


async def test_new_prompt_supersedes_running_turn():
    h = Harness(FakeBrain(say("a ", "b ", "c ", "d", delay=0.05), say("Sure!")))
    await h.session.handle(SETUP)
    await h.prompt("first")
    await asyncio.sleep(0.07)
    await h.prompt("second")
    await h.settle()
    roles = [(m["role"], m["content"]) for m in h.session.history]
    assert roles[:2] == [("assistant", WELCOME_GREETING), ("user", "first")]
    assert roles[-2:] == [("user", "second"), ("assistant", "Sure!")]


async def test_end_call_speaks_farewell_then_ends():
    h = Harness(FakeBrain(call_tool("end_call", json.dumps({"farewell": "Merry Christmas, Emma!"}))))
    await h.session.handle(SETUP)
    await h.prompt("Bye Santa")
    await h.settle()
    assert h.sent[-2] == {"type": "text", "token": "Merry Christmas, Emma!", "last": True, "interruptible": False}
    end = h.sent[-1]
    assert end["type"] == "end"
    assert json.loads(end["handoffData"]) == {"reason": "goodbye", "callSid": "CA123"}
    # once ending, further speech is ignored
    await h.prompt("wait!")
    assert h.session._turn is None or h.session._turn.done()


async def test_transfer_hands_off():
    h = Harness(FakeBrain(call_tool("transfer_to_helper", '{"reason": "parent"}')), helper_available=True)
    await h.session.handle(SETUP)
    await h.prompt("Can I talk to a real person")
    await h.settle()
    assert json.loads(h.sent[-1]["handoffData"])["reason"] == "transfer"
    await h.session.close()
    assert (await h.repo.list_flagged_calls()) == []
    assert h.repo._calls["CA123"].outcome == "transfer"


async def test_llm_failure_speaks_apology():
    h = Harness(FakeBrain(fails()))
    await h.session.handle(SETUP)
    await h.prompt("hello")
    await h.settle()
    assert h.sent[-1]["last"] is True
    assert "jingly" in h.sent[-1]["token"]


async def test_tools_write_to_repo_and_close_records_call():
    h = Harness(
        FakeBrain(
            call_tool(
                "save_person",
                json.dumps({"name": "Emma"}),
                then=call_tool("add_wishes", json.dumps({"name": "Emma", "items": ["a sled"]}), then=say("A sled!")),
            )
        ),
        store_transcripts=True,
    )
    await h.session.handle(SETUP)
    await h.prompt("I want a sled")
    await h.settle()
    await h.session.close()
    person = await h.repo.get_person("+15555550100", "Emma")
    assert [w.item for w in person.wishes] == ["a sled"]
    call = h.repo._calls["CA123"]
    assert call.outcome == "caller_hung_up"
    assert call.people == ["Emma"]
    assert [(l.role, l.text) for l in call.transcript] == [
        ("santa", WELCOME_GREETING),
        ("caller", "I want a sled"),
        ("santa", "A sled!"),
    ]


async def test_transcripts_off_by_default():
    h = Harness(FakeBrain(say("Hi!")))
    await h.session.handle(SETUP)
    await h.prompt("hello")
    await h.settle()
    await h.session.close()
    assert h.repo._calls["CA123"].transcript is None


async def test_close_mid_turn_cancels_cleanly():
    h = Harness(FakeBrain(say("a", "b", "c", delay=0.2)))
    await h.session.handle(SETUP)
    await h.prompt("hello")
    await asyncio.sleep(0.01)
    await h.session.close()
    assert h.session._turn is None
    await h.session.close()  # idempotent


def test_shared_caller_ids_are_not_recognised_across_calls():
    assert caller_key("+15555550000", "CA1", {"+15555550000"}) == "anonymous:CA1"


async def test_interrupt_trims_across_tool_rounds():
    h = Harness(FakeBrain())
    await h.session.handle(SETUP)
    h.session._turn_start = 1
    h.session.history[:] = [
        {"role": "user", "content": "I want a pony"},
        {"role": "assistant", "content": "A pony, writing that down."},
        {"type": "function_call", "call_id": "c1", "name": "add_wishes", "arguments": "{}"},
        {"type": "function_call_output", "call_id": "c1", "output": "{}"},
        {"role": "assistant", "content": "Done! Anything else?"},
    ]
    await h.session.handle({"type": "interrupt", "utteranceUntilInterrupt": "A pony,"})
    assert h.session.history == [
        {"role": "user", "content": "I want a pony"},
        {"role": "assistant", "content": "A pony,"},
        {"type": "function_call", "call_id": "c1", "name": "add_wishes", "arguments": "{}"},
        {"type": "function_call_output", "call_id": "c1", "output": "{}"},
    ]


async def test_interrupt_in_second_round_keeps_first():
    h = Harness(FakeBrain())
    await h.session.handle(SETUP)
    h.session._turn_start = 1
    h.session.history[:] = [
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": "Let me check."},
        {"type": "function_call", "call_id": "c1", "name": "save_person", "arguments": "{}"},
        {"type": "function_call_output", "call_id": "c1", "output": "{}"},
        {"role": "assistant", "content": "Welcome back, Emma, you asked for a pony."},
    ]
    await h.session.handle({"type": "interrupt", "utteranceUntilInterrupt": "Let me check. Welcome back, Emma"})
    assert [m.get("content") for m in h.session.history if m.get("role") == "assistant"] == [
        "Let me check.",
        "Welcome back, Emma",
    ]


async def test_interrupt_does_not_touch_previous_turns():
    h = Harness(FakeBrain(say("Hello there!")))
    await h.session.handle(SETUP)
    await h.prompt("hi")
    await h.settle()
    # an interrupt arriving for a new turn that produced nothing yet
    h.session._turn_start = len(h.session.history)
    await h.session.handle({"type": "interrupt", "utteranceUntilInterrupt": ""})
    assert h.session.history[-1] == {"role": "assistant", "content": "Hello there!"}


async def test_stale_action_from_cancelled_turn_is_cleared():
    h = Harness(FakeBrain(say("Sure!")))
    await h.session.handle(SETUP)
    h.session.ctx.action, h.session.ctx.action_text = "end", "Bye!"  # left by a cancelled turn
    await h.prompt("wait, one more thing")
    await h.settle()
    assert not h.session.ending
    assert h.sent[-1] == {"type": "text", "token": "", "last": True}


async def test_caller_hanging_up_mid_turn_is_quiet():
    from santa_line.relay import SocketClosed

    sent = []

    async def send(payload):
        if payload["type"] == "text" and payload["token"] == "b":
            raise SocketClosed()
        sent.append(payload)

    session = RelaySession(send, MemoryRepository(), FakeBrain(say("a", "b", "c")), goodbye_wait=lambda _: 0)
    await session.handle(SETUP)
    await session.handle({"type": "prompt", "voicePrompt": "hi", "last": True})
    await session._turn  # must not raise
    assert sent == [{"type": "text", "token": "a", "last": False}]
    await session.close()


async def test_goodbye_wait_covers_text_still_queued():
    waits = []
    h = Harness(FakeBrain(lambda history, ctx, on_token: _wonderful_then_end(on_token, ctx)))
    h.session._goodbye_wait = lambda text: waits.append(text) or 0
    await h.session.handle(SETUP)
    await h.prompt("bye")
    await h.settle()
    assert "What a wonderful list!" in waits[0] and "Merry Christmas!" in waits[0]


async def test_long_calls_are_wrapped_up():
    import santa_line.relay as relay_mod

    h = Harness(FakeBrain())
    await h.session.handle(SETUP)
    h.session._turns = relay_mod.MAX_TURNS
    await h.prompt("one more")
    await h.settle()
    assert h.session.outcome == "time_limit"
    assert h.sent[-1]["type"] == "end"


@pytest.mark.parametrize("number", ["+266696687", "7378742833", "+86282452253", "+2562533", "Blocked"])
def test_twilio_withheld_placeholders_get_per_call_keys(number):
    assert caller_key(number, "CA1") == "anonymous:CA1"


async def test_prompt_clears_already_played_text_from_goodbye_wait():
    waits = []
    h = Harness(FakeBrain(call_tool("end_call", json.dumps({"farewell": "Bye!"}))))
    h.session._goodbye_wait = lambda text: waits.append(text) or 0
    await h.session.handle(SETUP)
    await h.session._send_token("Let me check the big book of names, ")  # played, then caller spoke
    await h.prompt("bye")
    await h.settle()
    assert waits == [" Bye!"]


async def test_relay_lines_are_spaced_from_streamed_text():
    h = Harness(FakeBrain(say("It's on the list, Dana!"), ))
    await h.session.handle(SETUP)
    h.session._brain = FakeBrain(
        lambda history, ctx, on_token: _say_then_end(on_token, ctx)
    )
    await h.prompt("bye")
    await h.settle()
    farewell = [m for m in h.sent if m.get("last")][0]
    assert farewell["token"] == " Merry Christmas!"


async def _say_then_end(on_token, ctx):
    await on_token("It's on the list, Dana!")
    ctx.action, ctx.action_text = "end", "Merry Christmas!"


async def _wonderful_then_end(on_token, ctx):
    await on_token("What a wonderful list! ")
    ctx.action, ctx.action_text = "end", "Merry Christmas!"


async def test_streamed_fragments_are_forwarded_verbatim():
    h = Harness(FakeBrain(say("writ", "ing", " it", " down")))
    await h.session.handle(SETUP)
    await h.prompt("hi")
    await h.settle()
    assert "".join(m["token"] for m in h.texts()) == "writing it down"
