from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

from santa_line.llm import OpenAIBrain, asks_question
from santa_line.storage import MemoryRepository
from santa_line.tools import CallContext


def text(*deltas):
    return [SimpleNamespace(type="response.output_text.delta", delta=d) for d in deltas]


def tool(name, args, call_id="call_1"):
    item = SimpleNamespace(type="function_call", name=name, arguments=json.dumps(args), call_id=call_id)
    return [SimpleNamespace(type="response.output_item.done", item=item)]


class FakeStream:
    def __init__(self, events, delay=0.0):
        self.events, self.delay = events, delay
        self.closed = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        self.closed = True

    def __aiter__(self):
        return self._gen()

    async def _gen(self):
        for event in self.events:
            if self.delay:
                await asyncio.sleep(self.delay)
            yield event


class FakeOpenAI:
    """Each responses.create() call returns the next scripted stream."""

    def __init__(self, *rounds, delay=0.0):
        self.rounds = list(rounds)
        self.requests = []
        self.streams = []
        self.delay = delay
        self.responses = SimpleNamespace(create=self._create)

    async def _create(self, **request):
        self.requests.append({**request, "input": list(request["input"])})
        stream = FakeStream(self.rounds.pop(0), self.delay)
        self.streams.append(stream)
        return stream


def brain_for(client, **kwargs):
    return OpenAIBrain(None, "test-model", helper_available=False, client=client, **kwargs)


@pytest.fixture
def ctx():
    return CallContext(call_sid="CA1", caller_phone="+15555550100", repo=MemoryRepository())


async def collect(brain, history, ctx):
    spoken = []

    async def on_token(t):
        spoken.append(t)

    await brain.respond(history, ctx, on_token)
    return "".join(spoken)


def test_asks_question():
    assert asks_question("Anything else?")
    assert asks_question('Shall I add "no 7am standups"?” ')
    assert not asks_question("Merry Christmas!")
    assert not asks_question("")


async def test_tool_round_trip(ctx):
    ctx.people_on_call.append("Priya")
    client = FakeOpenAI(
        text("Let me write that down. ") + tool("add_wishes", {"name": "Priya", "items": ["a quiet week"]}),
        text("It's on the list!"),
    )
    history = [{"role": "user", "content": "I want a quiet week"}]
    spoken = await collect(brain_for(client, reasoning_effort="low"), history, ctx)

    assert spoken == "Let me write that down. It's on the list!"
    assert all(s.closed for s in client.streams)
    assert client.requests[0]["store"] is False
    assert [h.get("type") or h["role"] for h in history] == [
        "user", "assistant", "function_call", "function_call_output", "assistant",
    ]
    assert json.loads(history[3]["output"])["added"] == ["a quiet week"]
    # second request carries the tool output back to the model
    assert client.requests[1]["input"][-1]["type"] == "function_call_output"
    assert client.requests[0]["reasoning"] == {"effort": "low"}
    assert (await ctx.repo.get_person("+15555550100", "priya")).wishes[0].item == "a quiet week"


async def test_end_call_sets_action_without_another_round(ctx):
    client = FakeOpenAI(tool("end_call", {"farewell": "Merry Christmas!"}))
    await collect(brain_for(client), [{"role": "user", "content": "bye"}], ctx)
    assert (ctx.action, ctx.action_text) == ("end", "Merry Christmas!")
    assert len(client.requests) == 1


async def test_end_call_refused_after_a_question(ctx):
    client = FakeOpenAI(text("Anything else before I go?") + tool("end_call", {"farewell": "Bye!"}))
    history = [{"role": "user", "content": "that's my list"}]
    spoken = await collect(brain_for(client), history, ctx)
    assert spoken == "Anything else before I go?"
    assert ctx.action is None
    assert json.loads(history[-1]["output"])["ok"] is False
    assert len(client.requests) == 1  # turn ends on the question


async def test_cancel_mid_stream_keeps_partial_text(ctx):
    client = FakeOpenAI(text("Ho ", "ho ", "ho ", "and ", "so ", "on"), delay=0.05)
    history = [{"role": "user", "content": "hi"}]
    task = asyncio.create_task(collect(brain_for(client), history, ctx))
    await asyncio.sleep(0.12)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert history[-1]["role"] == "assistant"
    assert history[-1]["content"].startswith("Ho ")


async def test_cancel_during_tool_still_records_output(ctx):
    started = asyncio.Event()

    class SlowRepo(MemoryRepository):
        async def get_person(self, caller_phone, name):
            started.set()
            await asyncio.sleep(0.1)
            return None

    ctx.repo = SlowRepo()
    client = FakeOpenAI(tool("save_person", {"name": "Priya"}), text("unused"))
    history = [{"role": "user", "content": "hi"}]
    task = asyncio.create_task(collect(brain_for(client), history, ctx))
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    # every function_call has its output, so the next request will be valid
    assert history[-2]["type"] == "function_call"
    assert history[-1]["type"] == "function_call_output"
    assert json.loads(history[-1]["output"])["saved"] is True
    assert client.streams[0].closed


async def test_stream_failure_raises(ctx):
    client = FakeOpenAI([SimpleNamespace(type="response.failed", response=None)])
    with pytest.raises(RuntimeError):
        await collect(brain_for(client), [{"role": "user", "content": "hi"}], ctx)


async def test_transfer_refused_after_a_question(ctx):
    ctx.helper_available = True
    client = FakeOpenAI(text("Shall I fetch an elf?") + tool("transfer_to_helper", {"reason": "x"}))
    brain = OpenAIBrain(None, "m", helper_available=True, client=client)
    await collect(brain, [{"role": "user", "content": "I have a question"}], ctx)
    assert ctx.action is None


async def test_rounds_are_spoken_with_a_space_between(ctx):
    ctx.people_on_call.append("Priya")
    client = FakeOpenAI(
        text("Writing it down.") + tool("add_wishes", {"name": "Priya", "items": ["cocoa"]}),
        text("Done!"),
    )
    spoken = await collect(brain_for(client), [{"role": "user", "content": "cocoa please"}], ctx)
    assert spoken == "Writing it down. Done!"


async def test_silent_turn_raises(ctx):
    client = FakeOpenAI([SimpleNamespace(type="response.incomplete", response=SimpleNamespace(incomplete_details=SimpleNamespace(reason="content_filter")))])
    with pytest.raises(RuntimeError):
        await collect(brain_for(client), [{"role": "user", "content": "hi"}], ctx)


async def test_cancel_during_end_call_tells_model_it_did_not_end(ctx):
    gate = asyncio.Event()

    import santa_line.llm as llm_mod

    real = llm_mod.execute_tool

    async def slow_execute(ctx_, name, args):
        out = await real(ctx_, name, args)
        gate.set()
        await asyncio.sleep(0.1)
        return out

    llm_mod.execute_tool = slow_execute
    try:
        client = FakeOpenAI(tool("end_call", {"farewell": "Bye"}))
        history = [{"role": "user", "content": "bye"}]
        task = asyncio.create_task(collect(brain_for(client), history, ctx))
        await gate.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    finally:
        llm_mod.execute_tool = real
    assert json.loads(history[-1]["output"])["ok"] is False


async def test_question_round_with_failed_tool_gets_a_recovery_round(ctx):
    client = FakeOpenAI(
        text("An espresso machine, splendid. Anything else?")
        + tool("add_wishes", {"name": "Dana", "items": ["an espresso machine"]}, call_id="c1")
        + tool("save_person", {"name": "Dana"}, call_id="c2"),
        tool("add_wishes", {"name": "Dana", "items": ["an espresso machine"]}, call_id="c3"),
        text("All set!"),
    )
    await collect(brain_for(client), [{"role": "user", "content": "I'm Dana, I want an espresso machine"}], ctx)
    assert len(client.requests) == 3
    assert [w.item for w in (await ctx.repo.get_person(ctx.caller_phone, "Dana")).wishes] == ["an espresso machine"]
