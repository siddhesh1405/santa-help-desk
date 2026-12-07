from __future__ import annotations

import asyncio
import os
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

import pytest
from pymongo.errors import OperationFailure
from dotenv import load_dotenv

import santa_line
from santa_line_infra.ephemeral import resolve_test_uri
from santa_line.storage import MemoryRepository

load_dotenv()  # Includes a custom private credential-file path, without copying its URI.

# PYTHONPATH=build only wins over the finished package for console scripts. `python -m pytest`
# or `python -c` from the project root import ./santa_line first, silently testing the wrong code.
if "build" in os.environ.get("PYTHONPATH", "").split(os.pathsep) and (
    os.sep + "build" + os.sep not in santa_line.__file__
):
    raise RuntimeError(
        f"PYTHONPATH=build is set but the finished app was imported ({santa_line.__file__}). "
        "Use `make test-build` (or `PYTHONPATH=build uv run pytest`), not `python -m pytest`."
    )

def pytest_addoption(parser):
    parser.addoption("--run-atlas", action="store_true", help="Run live Atlas auto-embedding tests (token usage)")


async def cleanup_test_database(repo, db_name):
    """Ephemeral users can drop test collections but may lack dropDatabase permission."""
    if not db_name.startswith(("santa_line_test_", "santa_line_vector_test_")):
        raise ValueError("Cleanup is restricted to generated test database names")
    try:
        await repo._client.drop_database(db_name)
    except OperationFailure as exc:
        if exc.code not in {13, 8000}:
            raise
        for collection in ("people", "calls", "memories", "gifts", "demo_history"):
            await repo._client[db_name].drop_collection(collection)

@pytest.fixture(params=["memory", "mongo"])
async def repo(request):
    """Reuse saved workshop credentials; ordinary unit tests never provision cloud resources."""
    uri = resolve_test_uri() if request.param == "mongo" else None
    if request.param == "mongo" and not uri:
        pytest.skip("MongoDB backend (TODO 5.3) NOT tested: run make provision-cluster first (no URI needed)")
    if request.param == "memory":
        r = MemoryRepository()
        await r.init()
        yield r
        await r.close()
        return

    from santa_line.storage.mongo import MongoRepository

    db_name = f"santa_line_test_{uuid.uuid4().hex[:8]}"
    r = MongoRepository(uri, db_name)
    await r.init()
    try:
        yield r
    finally:
        try:
            await cleanup_test_database(r, db_name)
        finally:
            await r.close()


Step = Callable[[list, Any, Callable[[str], Awaitable[None]]], Awaitable[None]]


class FakeBrain:
    """Scripted stand-in for the LLM: each respond() call runs the next step."""

    def __init__(self, *steps: Step) -> None:
        self.steps = list(steps)
        self.calls = 0

    async def respond(self, history, ctx, on_token) -> None:
        step = self.steps[self.calls] if self.calls < len(self.steps) else say("Ho ho ho!")
        self.calls += 1
        await step(history, ctx, on_token)


def say(*tokens: str, delay: float = 0.0) -> Step:
    async def step(history, ctx, on_token):
        spoken = []
        try:
            for token in tokens:
                if delay:
                    await asyncio.sleep(delay)
                spoken.append(token)
                await on_token(token)
        except asyncio.CancelledError:
            if spoken:
                history.append({"role": "assistant", "content": "".join(spoken)})
            raise
        history.append({"role": "assistant", "content": "".join(tokens)})

    return step


def call_tool(name: str, args: str, then: Step | None = None) -> Step:
    from santa_line.tools import execute_tool

    async def step(history, ctx, on_token):
        history.append({"type": "function_call", "call_id": "c1", "name": name, "arguments": args})
        output = await execute_tool(ctx, name, args)
        history.append({"type": "function_call_output", "call_id": "c1", "output": output})
        if then and not ctx.action:
            await then(history, ctx, on_token)

    return step


def fails() -> Step:
    async def step(history, ctx, on_token):
        raise RuntimeError("boom")

    return step


# Workshop checkpoints: each test is tagged with the RUNBOOK.md section it verifies,
# so `make test-build S=3` (pytest -m section3) checks one section of your build.
# First matching prefix wins.
SECTION_OF = [
    ("test_app.py::test_websocket_rejects_setup_for_another_call", "section3"),
    ("test_prompts.py", "section4"),
    ("test_relay.py::test_end_call", "section4"),
    ("test_relay.py::test_transfer", "section4"),
    ("test_relay.py::test_goodbye", "section4"),
    ("test_relay.py::test_prompt_clears", "section4"),
    ("test_relay.py::test_relay_lines", "section4"),
    ("test_relay.py::test_tools_write", "section4"),
    ("test_app.py::test_websocket_conversation", "section4"),
    ("test_app.py::test_twiml_signature", "section6"),
    ("test_app.py::test_websocket", "section6"),
    ("test_app.py::test_refuses", "section6"),
    ("test_app.py::test_admin", "section6"),
    ("test_list_page.py", "section6"),
    ("test_app.py::test_twiml", "section2"),
    ("test_app.py::test_call_ended", "section2"),
    ("test_app.py::test_health", "section2"),
    ("test_relay.py", "section3"),
    ("test_tools.py", "section4"),
    ("test_llm.py", "section4"),
    ("test_storage.py", "section5"),
    ("test_memory_facts.py", "section5"),
    ("test_explorer.py", "section5"),
    ("test_demo_history.py", "section5"),
    ("test_atlas_memory.py", "section5"),
    ("test_provision.py", "section5"),
    ("test_provider.py", "section4"),
]


# The four "live code" blocks that are commented out in build/ (RUNBOOK section 5.6).
LIVE_OF = [
    ("test_storage.py::test_list_calls", "live1"),
    ("test_storage.py::test_edit_wish", "live2"),
    ("test_storage.py::test_edit_and_remove_good_deed", "live2"),
    ("test_storage.py::test_delete_person", "live3"),
    ("test_storage.py::test_rename_person", "live3"),
    ("test_list_page.py::test_list_returns_person_with_masked_calls", "live4"),
    ("test_list_page.py::test_masking", "live4"),
]


def pytest_collection_modifyitems(items):
    for item in items:
        nodeid = item.nodeid.split("tests/")[-1]
        live_block = False
        for prefix, live in LIVE_OF:
            if nodeid.startswith(prefix):
                item.add_marker(getattr(pytest.mark, live))
                live_block = True
        if live_block:
            continue  # optional 5.6 tests are kept out of the S=5 / S=6 checkpoints
        for prefix, section in SECTION_OF:
            if nodeid.startswith(prefix):
                item.add_marker(getattr(pytest.mark, section))
                break
