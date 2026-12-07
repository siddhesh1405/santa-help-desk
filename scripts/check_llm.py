"""Live Responses API contract check: streaming, tool calls, tool output replay and speech."""

import asyncio
import json
import os
import sys

from dotenv import load_dotenv
from openai import AsyncOpenAI


async def check(client, model, reasoning=None):
    history = [{"role": "user", "content": "Call workshop_echo with text hello, then acknowledge its result."}]
    tool = {"type": "function", "name": "workshop_echo", "description": "Echo the supplied text.",
            "parameters": {"type": "object", "properties": {"text": {"type": "string"}},
                           "required": ["text"], "additionalProperties": False}}
    options = {"model": model, "stream": True, "store": False, "tools": [tool],
               "instructions": "Follow the user's instruction briefly."}
    if reasoning:
        options["reasoning"] = {"effort": reasoning}
    calls = []
    async with await client.responses.create(
        **options, input=history, tool_choice={"type": "function", "name": "workshop_echo"}
    ) as stream:
        async for event in stream:
            if event.type in {"error", "response.failed", "response.incomplete"}:
                raise RuntimeError("Responses tool stream did not complete")
            if event.type == "response.output_item.done" and event.item.type == "function_call":
                calls.append(event.item)
    if not calls:
        raise RuntimeError("Endpoint did not return a Responses function_call")
    for call in calls:
        if call.name != "workshop_echo" or not isinstance(json.loads(call.arguments).get("text"), str):
            raise RuntimeError("Endpoint returned an invalid tool call")
        history.extend([
            {"type": "function_call", "call_id": call.call_id, "name": call.name, "arguments": call.arguments},
            {"type": "function_call_output", "call_id": call.call_id, "output": call.arguments},
        ])
    spoken = False
    async with await client.responses.create(**options, input=history, tool_choice="none") as stream:
        async for event in stream:
            if event.type in {"error", "response.failed", "response.incomplete"}:
                raise RuntimeError("Responses text stream did not complete")
            if event.type == "response.output_text.delta" and event.delta.strip():
                spoken = True
    if not spoken:
        raise RuntimeError("Endpoint did not stream Responses text deltas")


async def main():
    load_dotenv()
    if not os.environ.get("OPENAI_API_KEY") or not os.environ.get("MODEL"):
        print("Set OPENAI_API_KEY and MODEL; set OPENAI_BASE_URL for a compatible provider.", file=sys.stderr)
        return 1
    try:
        async with AsyncOpenAI(timeout=20, max_retries=0) as client:
            await check(client, os.environ["MODEL"], os.environ.get("REASONING_EFFORT") or None)
    except Exception as exc:
        print(f"Responses compatibility check failed ({type(exc).__name__}). "
              "Check endpoint, key, model, reasoning support, streaming and tools. "
              "A chat-completions-only endpoint cannot run this app.", file=sys.stderr)
        return 1
    print("Responses streaming + function calls + tool output replay passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
