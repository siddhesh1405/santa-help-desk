"""LLM turn handling: stream Santa's reply token-by-token and run tool calls in between."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from typing import Any, Protocol

import httpx
from openai import AsyncOpenAI, APIStatusError

from .prompts import system_prompt
from .tools import CallContext, execute_tool, tool_definitions

log = logging.getLogger(__name__)

OnToken = Callable[[str], Awaitable[None]]
History = list[dict[str, Any]]

MAX_TOOL_ROUNDS = 6
# A caller is waiting in silence: fail fast so Santa can apologise instead.
REQUEST_TIMEOUT = httpx.Timeout(20.0, connect=5.0)
MAX_RETRIES = 1

# Tools that hand the call away; refused when the same reply just asked a question.
SESSION_ENDING_TOOLS = ("end_call", "transfer_to_helper")
WAIT_FOR_ANSWER = json.dumps(
    {"ok": False, "note": "Not done: you just asked the caller a question. Wait for their answer."}
)
INTERRUPTED = json.dumps(
    {"ok": False, "note": "Not done: the caller interrupted. Carry on the conversation."}
)


class SilentTurn(RuntimeError):
    """The model finished a turn without saying anything or ending the call."""


def _is_error(output: str) -> bool:
    try:
        result = json.loads(output)
    except json.JSONDecodeError:
        return False
    return isinstance(result, dict) and "error" in result


def asks_question(text: str) -> bool:
    return text.rstrip(" \t\n\"'”’)").endswith("?")


class Brain(Protocol):
    async def respond(self, history: History, ctx: CallContext, on_token: OnToken) -> None:
        """Append the assistant's turn (text and tool calls) to ``history``.

        Streams spoken text through ``on_token``. A tool may set ``ctx.action`` to
        end the AI session. If cancelled mid-stream, the text produced so far is
        still appended so the history reflects what the caller heard.
        """


class OpenAIBrain:
    def __init__(
        self,
        api_key: str | None,
        model: str,
        *,
        helper_available: bool,
        store_transcripts: bool = False,
        reasoning_effort: str | None = None,
        base_url: str | None = None,
        enable_memory: bool = False,
        workshop_demo: bool = False,
        client: AsyncOpenAI | None = None,
    ) -> None:
        self._client = client or AsyncOpenAI(
            api_key=api_key, base_url=base_url, timeout=REQUEST_TIMEOUT, max_retries=MAX_RETRIES
        )
        self._model = model
        self._instructions = system_prompt(
            helper_available=helper_available, store_transcripts=store_transcripts,
            enable_memory=enable_memory,
            workshop_demo=workshop_demo,
        )
        self._tools = tool_definitions(helper_available=helper_available, enable_memory=enable_memory)
        self._reasoning = {"effort": reasoning_effort} if reasoning_effort else None

    async def respond(self, history: History, ctx: CallContext, on_token: OnToken) -> None:
        spoken_tail = ""  # last character spoken so far this turn
        for _ in range(MAX_TOOL_ROUNDS):
            text_parts: list[str] = []
            tool_calls: list[Any] = []
            request: dict[str, Any] = {
                "model": self._model,
                "instructions": self._instructions,
                "input": history,
                "tools": self._tools,
                "stream": True,
                # Conversations stay in this process; don't keep them in OpenAI's response store.
                "store": False,
            }
            if self._reasoning:
                request["reasoning"] = self._reasoning
            try:
                async with await self._client.responses.create(**request) as stream:
                    async for event in stream:
                        if event.type == "response.output_text.delta":
                            delta = event.delta
                            if (
                                spoken_tail and not spoken_tail.isspace()
                                and not text_parts and delta and not delta[0].isspace()
                            ):
                                delta = " " + delta  # keep sentences from separate rounds apart
                            text_parts.append(delta)
                            await on_token(delta)
                        elif event.type == "response.output_item.done" and event.item.type == "function_call":
                            tool_calls.append(event.item)
                        elif event.type == "response.incomplete":
                            details = getattr(event.response, "incomplete_details", None)
                            log.warning("response incomplete: %s", getattr(details, "reason", None))
                        elif event.type == "response.failed":
                            error = getattr(event.response, "error", None)
                            raise RuntimeError(f"LLM response failed: {getattr(error, 'code', None)}")
                        elif event.type == "error":
                            raise RuntimeError(f"LLM stream error: {getattr(event, 'code', None)}")
            except APIStatusError as exc:
                if exc.status_code in {404, 405, 501}:
                    raise RuntimeError(
                        "Endpoint/model must support streaming Responses API and function tools. "
                        "Check OPENAI_BASE_URL and MODEL with make check-llm; chat completions alone is insufficient."
                    ) from None
                raise
            except asyncio.CancelledError:
                if text_parts:
                    history.append({"role": "assistant", "content": "".join(text_parts)})
                raise

            if text_parts:
                text = "".join(text_parts)
                spoken_tail = text[-1:] or spoken_tail
                log.debug("santa said: %s", text)
                history.append({"role": "assistant", "content": text})
            if not tool_calls:
                break

            # Models sometimes ask "anything else?" and hang up in the same breath.
            awaiting_answer = asks_question("".join(text_parts))
            had_error = False
            for call in tool_calls:
                log.info("tool call %s", call.name)
                log.debug("tool args %s %s", call.name, call.arguments)
                history.append(
                    {
                        "type": "function_call",
                        "call_id": call.call_id,
                        "name": call.name,
                        "arguments": call.arguments,
                    }
                )
                if call.name in SESSION_ENDING_TOOLS and awaiting_answer:
                    history.append(
                        {"type": "function_call_output", "call_id": call.call_id, "output": WAIT_FOR_ANSWER}
                    )
                    continue
                # Shielded so an interruption can't strand a function_call without its
                # output (the next request would be rejected) or abandon a half-done write.
                pending = asyncio.ensure_future(execute_tool(ctx, call.name, call.arguments))
                try:
                    output = await asyncio.shield(pending)
                except asyncio.CancelledError:
                    output = await pending
                    if call.name in SESSION_ENDING_TOOLS:
                        output = INTERRUPTED
                    history.append(
                        {"type": "function_call_output", "call_id": call.call_id, "output": output}
                    )
                    raise
                had_error = had_error or _is_error(output)
                log.debug("tool result %s %s", call.name, output)
                history.append(
                    {"type": "function_call_output", "call_id": call.call_id, "output": output}
                )
            if ctx.action or (awaiting_answer and not had_error):
                return  # a question was just asked: let the caller answer before going again
            # (after a failed tool, go another round so the model can recover, e.g. save_person first)
        else:
            log.warning("call %s hit the tool-round limit", ctx.call_sid)

        if not spoken_tail and not ctx.action:
            raise SilentTurn("model produced no speech")
