from __future__ import annotations

import json

import pytest

from santa_line.storage import MemoryRepository
from santa_line.tools import MAX_WISHES_PER_PERSON, CallContext, execute_tool, tool_definitions

PHONE = "+15555550100"


@pytest.fixture
def ctx():
    return CallContext(call_sid="CA1", caller_phone=PHONE, repo=MemoryRepository())


async def run(ctx, tool, **args):
    return json.loads(await execute_tool(ctx, tool, json.dumps(args)))


def test_transfer_tool_only_offered_with_helper():
    names = lambda tools: {t["name"] for t in tools}  # noqa: E731
    assert "transfer_to_helper" not in names(tool_definitions(helper_available=False))
    assert "transfer_to_helper" in names(tool_definitions(helper_available=True))


async def test_wish_flow(ctx):
    saved = await run(ctx, "save_person", name="Emma", team="Platform")
    assert saved["returning_caller"] is False
    assert saved["person"]["team"] == "Platform"
    added = await run(ctx, "add_wishes", name="Emma", items=["a red bike", "a puppy"])
    assert added["person"]["wishes"] == ["a red bike", "a puppy"]
    removed = await run(ctx, "remove_wish", name="Emma", item="puppy")
    assert removed["removed"] == "a puppy"
    listed = await run(ctx, "read_wish_list", name="emma")
    assert listed["person"]["wishes"] == ["a red bike"]
    assert ctx.people_on_call == ["Emma"]


async def test_returning_caller_is_recognised(ctx):
    await ctx.repo.add_wishes(PHONE, "Emma", ["a sled"])
    saved = await run(ctx, "save_person", name="emma")
    assert saved["returning_caller"] is True
    assert saved["person"]["wishes"] == ["a sled"]


@pytest.mark.parametrize(
    "tool,args",
    [
        ("read_wish_list", {"name": "Priya"}),
        ("remove_wish", {"name": "Priya", "item": "headphones"}),
        ("add_wishes", {"name": "Priya", "items": ["coal"]}),
        ("record_good_deed", {"name": "Priya", "deed": "x"}),
    ],
)
async def test_list_tools_refuse_people_not_introduced_on_this_call(ctx, tool, args):
    # Priya called earlier from the same (shared) number; Bob is on the phone now.
    await ctx.repo.add_wishes(PHONE, "Priya", ["headphones"])
    await run(ctx, "save_person", name="Bob")
    result = await run(ctx, tool, **args)
    assert "hasn't introduced themselves" in result["error"]
    assert [w.item for w in (await ctx.repo.get_person(PHONE, "Priya")).wishes] == ["headphones"]


async def test_add_wishes_accepts_single_string(ctx):
    await run(ctx, "save_person", name="Jack")
    added = await run(ctx, "add_wishes", name="Jack", items="a dinosaur")
    assert added["added"] == ["a dinosaur"]


async def test_wish_list_is_capped(ctx):
    await run(ctx, "save_person", name="Max")
    for start in range(0, MAX_WISHES_PER_PERSON, 10):
        await run(ctx, "add_wishes", name="Max", items=[f"toy {i}" for i in range(start, start + 10)])
    full = await run(ctx, "add_wishes", name="Max", items=["one more"])
    assert "error" in full


@pytest.mark.parametrize(
    "tool,args",
    [
        ("save_person", {}),
        ("save_person", {"name": "x" * 100}),
        ("add_wishes", {"name": "Emma", "items": []}),
        ("read_wish_list", {"name": "Ghost"}),
        ("no_such_tool", {}),
        ("transfer_to_helper", {"reason": "x"}),  # helper not available in this ctx
    ],
)
async def test_bad_calls_return_errors(ctx, tool, args):
    assert "error" in await run(ctx, tool, **args)


async def test_invalid_json_arguments(ctx):
    assert "error" in json.loads(await execute_tool(ctx, "save_person", "{not json"))


async def test_repository_failure_is_soft(ctx):
    class Broken(MemoryRepository):
        async def get_person(self, caller_phone, name):
            raise ConnectionError("mongo down")

    ctx.repo = Broken()
    ctx.people_on_call.append("Emma")
    result = await run(ctx, "read_wish_list", name="Emma")
    assert "not available" in result["error"]


async def test_end_and_transfer_set_action(ctx):
    await run(ctx, "end_call", farewell="Merry Christmas!")
    assert (ctx.action, ctx.action_text) == ("end", "Merry Christmas!")
    ctx.action = None
    ctx.helper_available = True
    await run(ctx, "transfer_to_helper", reason="needs a human")
    assert ctx.action == "transfer"


async def test_flag_for_review(ctx):
    await run(ctx, "flag_for_review", concern="caller made a threatening remark")
    flagged = await ctx.repo.list_flagged_calls()
    assert flagged[0].review_flags[0].concern == "caller made a threatening remark"


async def test_saving_again_in_the_same_call_is_not_a_return(ctx):
    first = await run(ctx, "save_person", name="Dana")
    again = await run(ctx, "save_person", name="dana", team="Finance")
    assert first["returning_caller"] is False
    assert again["returning_caller"] is False
    assert again["person"]["team"] == "Finance"
