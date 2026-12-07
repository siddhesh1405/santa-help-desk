"""Checks for Santa's system prompt (RUNBOOK 4.1) and tool definitions (RUNBOOK 4.2)."""

from __future__ import annotations

import pytest

from santa_line.prompts import system_prompt
from santa_line.tools import tool_definitions

LIST_TOOLS = {"save_person", "add_wishes", "remove_wish", "read_wish_list", "record_good_deed", "flag_for_review"}


def _tools(helper_available=False):
    return {t["name"]: t for t in tool_definitions(helper_available=helper_available)}


def test_all_tools_are_defined():
    assert set(_tools()) == LIST_TOOLS | {"end_call"}
    assert set(_tools(helper_available=True)) == LIST_TOOLS | {"end_call", "transfer_to_helper"}


@pytest.mark.parametrize(
    "tool,required",
    [
        ("add_wishes", {"name", "items"}),
        ("remove_wish", {"name", "item"}),
        ("read_wish_list", {"name"}),
        ("record_good_deed", {"name", "deed"}),
        ("flag_for_review", {"concern"}),
    ],
)
def test_tool_schemas(tool, required):
    definition = _tools()[tool]
    assert definition["type"] == "function"
    assert definition["description"]
    params = definition["parameters"]
    assert params["type"] == "object"
    assert set(params["required"]) == required
    assert required <= set(params["properties"])


def test_add_wishes_takes_a_list_of_strings():
    items = _tools()["add_wishes"]["parameters"]["properties"]["items"]
    assert items["type"] == "array"
    assert items["items"] == {"type": "string"}


def test_prompt_covers_the_tools_and_rules():
    prompt = system_prompt(helper_available=False)
    for tool in LIST_TOOLS | {"end_call"}:
        assert tool in prompt, f"the system prompt should tell Santa when to use {tool}"
    assert "transfer_to_helper" not in prompt
    assert "naughty" in prompt.lower()
    assert "AI" in prompt  # honest answer when sincerely asked


def test_prompt_mentions_transfer_only_with_a_helper():
    assert "transfer_to_helper" in system_prompt(helper_available=True)


def test_prompt_discloses_transcripts_only_when_stored():
    assert "transcript" not in system_prompt(helper_available=False)
    assert "transcript" in system_prompt(helper_available=False, store_transcripts=True)
