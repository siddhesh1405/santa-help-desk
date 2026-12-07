"""Tools the LLM can call, and the code that runs them against the repository."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any

from .storage import Person, SantaRepository
from .storage.models import normalize_key
from . import memory_tools
from .memory_service import memory_service

log = logging.getLogger(__name__)

MAX_NAME_LEN = 60
MAX_TEAM_LEN = 60
MAX_ITEM_LEN = 120
MAX_ITEMS_PER_CALL = 10
MAX_WISHES_PER_PERSON = 30
MAX_FAREWELL_LEN = 200

_NAME = {
    "type": "string",
    "description": "The caller's name exactly as they gave it.",
}


def tool_definitions(*, helper_available: bool, enable_memory: bool = False) -> list[dict[str, Any]]:
    tools: list[dict[str, Any]] = [
        {
            "type": "function",
            "name": "save_person",
            "description": "Put the caller on Santa's list, or update their team. Use as soon as the person speaking gives their name. Tells you if they have called before, and what is already on their list.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": _NAME,
                    "team": {
                        "type": "string",
                        "description": "Their team or department, only if they said it.",
                    },
                },
                "required": ["name"],
            },
        },
        {
            "type": "function",
            "name": "add_wishes",
            "description": "Write the Christmas wishes the caller just asked for on their list.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": _NAME,
                    "items": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Each wish the caller actually asked for, as a short phrase in their words. Never invent or carry over wishes.",
                    },
                },
                "required": ["name", "items"],
            },
        },
        {
            "type": "function",
            "name": "remove_wish",
            "description": "Remove a wish from a caller's list when they change their mind.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": _NAME,
                    "item": {"type": "string", "description": "The wish to remove."},
                },
                "required": ["name", "item"],
            },
        },
        {
            "type": "function",
            "name": "read_wish_list",
            "description": "Get everything currently on a caller's wish list.",
            "parameters": {
                "type": "object",
                "properties": {"name": _NAME},
                "required": ["name"],
            },
        },
        {
            "type": "function",
            "name": "record_good_deed",
            "description": "Note a specific kind or helpful thing the caller says they did this year, for the nice list. Only when they describe one themselves.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": _NAME,
                    "deed": {"type": "string", "description": "The good deed as the caller described it."},
                },
                "required": ["name", "deed"],
            },
        },
        {
            "type": "function",
            "name": "flag_for_review",
            "description": "Privately flag this call for the organizers, e.g. for harassment, threats, discriminatory remarks, or a caller who sounds in genuine distress.",
            "parameters": {
                "type": "object",
                "properties": {
                    "concern": {"type": "string", "description": "A brief, factual note of the concern."}
                },
                "required": ["concern"],
            },
        },
        {
            "type": "function",
            "name": "end_call",
            "description": "Say goodbye and hang up. Use when the caller is finished.",
            "parameters": {
                "type": "object",
                "properties": {
                    "farewell": {
                        "type": "string",
                        "description": "A short, jolly goodbye from Santa that will be spoken before hanging up.",
                    }
                },
                "required": ["farewell"],
            },
        },
    ]
    if helper_available:
        tools.append(
            {
                "type": "function",
                "name": "transfer_to_helper",
                "description": "Connect the caller to a real person (one of Santa's human elves).",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "reason": {"type": "string", "description": "Brief reason for the transfer."}
                    },
                    "required": ["reason"],
                },
            }
        )
    if enable_memory:
        tools.extend(memory_tools.definitions())
    return tools


@dataclass
class CallContext:
    """Per-call state the tools need. ``action`` is set when a tool ends the AI session."""

    call_sid: str
    caller_phone: str
    repo: SantaRepository
    helper_available: bool = False
    action: str | None = None  # "end" | "transfer"
    action_text: str | None = None
    people_on_call: list[str] = field(default_factory=list)
    # Whether each name (normalized) was already on the list when first saved this call.
    returning: dict[str, bool] = field(default_factory=dict)
    enable_memory: bool = False
    workshop_demo: bool = False


class ToolError(ValueError):
    pass


def _name(args: dict[str, Any]) -> str:
    name = str(args.get("name") or "").strip()
    if not name:
        raise ToolError("name is required")
    if len(name) > MAX_NAME_LEN:
        raise ToolError("name is too long")
    return name


def _speaker(ctx: CallContext, args: dict[str, Any]) -> str:
    """A name introduced on this call. Several coworkers can share one caller ID, so
    lists are only read or changed for someone who has given their name on this call."""
    name = _name(args)
    if normalize_key(name) not in {normalize_key(n) for n in ctx.people_on_call}:
        raise ToolError(
            f"{name} hasn't introduced themselves on this call. Ask the speaker for their name "
            "and use save_person first. Only read or change a list for the person it belongs to."
        )
    return name


def _text(args: dict[str, Any], key: str, max_len: int = MAX_ITEM_LEN) -> str:
    value = str(args.get(key) or "").strip()
    if not value:
        raise ToolError(f"{key} is required")
    return value[:max_len]


def _team(args: dict[str, Any]) -> str | None:
    team = str(args.get("team") or "").strip()
    return team[:MAX_TEAM_LEN] or None


def _summary(person: Person) -> dict[str, Any]:
    return {
        "name": person.name,
        "team": person.team,
        "wishes": [w.item for w in person.wishes],
        "good_deeds": len(person.good_deeds),
    }


async def _note_person(ctx: CallContext, person: Person) -> None:
    if person.name not in ctx.people_on_call:
        ctx.people_on_call.append(person.name)
        await ctx.repo.add_person_to_call(ctx.call_sid, person.name)


async def execute_tool(ctx: CallContext, name: str, raw_args: str) -> str:
    """Run one tool call and return the JSON string handed back to the LLM."""
    try:
        args = json.loads(raw_args) if raw_args else {}
        if not isinstance(args, dict):
            raise ToolError("arguments must be a JSON object")
        result = await _dispatch(ctx, name, args)
    except json.JSONDecodeError:
        result = {"error": "arguments were not valid JSON"}
    except ToolError as exc:
        result = {"error": str(exc)}
    except Exception as exc:
        # Type only: driver errors (e.g. duplicate-key) can embed phone numbers and names.
        log.error("tool %s failed: %s", name, type(exc).__name__)
        result = {"error": "Santa's list is not available right now. Carry on the conversation without it."}
    return json.dumps(result, default=str)


async def _dispatch(ctx: CallContext, tool: str, args: dict[str, Any]) -> dict[str, Any]:
    repo, phone = ctx.repo, ctx.caller_phone

    if tool == "save_person":
        name = _name(args)
        key = normalize_key(name)
        if key not in ctx.returning:  # a later save this call (e.g. adding their team) isn't a return
            ctx.returning[key] = await repo.get_person(phone, name) is not None
        returning = ctx.returning[key]
        person = await repo.upsert_person(phone, name, _team(args))
        await _note_person(ctx, person)
        result = {"saved": True, "returning_caller": returning, "person": _summary(person)}
        if ctx.enable_memory:
            result["memory_consent"] = person.memory_consent
        if ctx.enable_memory and returning and person.memory_consent:
            try:
                result["recent_facts"] = (await memory_service(repo).search(phone, name, "", origin="phone"))["facts"]
                result["gift_history"] = [g.model_dump(mode="json") for g in await repo.gift_history(phone, name, 10)]
            except Exception as exc:
                log.warning("Recent facts unavailable: %s", type(exc).__name__)
                result["memory_unavailable"] = True
        return result

    if tool in memory_tools.MEMORY_TOOLS:
        try:
            return await memory_tools.dispatch(ctx, tool, args)
        except ValueError:
            # Validation errors may include input; only display an actionable generic message.
            raise ToolError("Check the memory arguments, speaker introduction and permission. Ask permission and use set_memory_consent before saving or recalling.") from None

    if tool == "add_wishes":
        who = _speaker(ctx, args)
        items = args.get("items")
        if isinstance(items, str):
            items = [items]
        if not isinstance(items, list):
            raise ToolError("items must be a list of wishes")
        items = [str(i).strip()[:MAX_ITEM_LEN] for i in items if str(i).strip()]
        if not items:
            raise ToolError("no wishes given")
        items = items[:MAX_ITEMS_PER_CALL]
        current = await repo.get_person(phone, who)
        room = MAX_WISHES_PER_PERSON - (len(current.wishes) if current else 0)
        if room <= 0:
            return {"error": "This list is full. Ask which wish to swap out first."}
        person = await repo.add_wishes(phone, who, items[:room])
        await _note_person(ctx, person)
        return {"added": items[:room], "person": _summary(person)}

    if tool == "remove_wish":
        person, removed = await repo.remove_wish(phone, _speaker(ctx, args), _text(args, "item"))
        if person is None:
            return {"error": "That person is not on Santa's list yet."}
        if removed is None:
            return {"removed": None, "note": "No matching wish found.", "person": _summary(person)}
        return {"removed": removed, "person": _summary(person)}

    if tool == "read_wish_list":
        person = await repo.get_person(phone, _speaker(ctx, args))
        if person is None:
            return {"error": "That person is not on Santa's list yet."}
        return {"person": _summary(person)}

    if tool == "record_good_deed":
        person = await repo.add_good_deed(phone, _speaker(ctx, args), _text(args, "deed", 300))
        await _note_person(ctx, person)
        return {"recorded": True, "good_deeds": len(person.good_deeds)}

    if tool == "flag_for_review":
        concern = _text(args, "concern", 500)
        log.warning("call %s flagged for review", ctx.call_sid)
        await repo.flag_call(ctx.call_sid, concern)
        return {"flagged": True}

    if tool == "end_call":
        ctx.action = "end"
        ctx.action_text = str(args.get("farewell") or "").strip()[:MAX_FAREWELL_LEN] or None
        return {"ok": True}

    if tool == "transfer_to_helper" and ctx.helper_available:
        ctx.action = "transfer"
        ctx.action_text = None
        return {"ok": True, "reason": str(args.get("reason") or "")[:200]}

    raise ToolError(f"unknown tool: {tool}")
