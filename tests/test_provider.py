import importlib.util
import json
from pathlib import Path

import httpx
from openai import AsyncOpenAI
import pytest

from santa_line.llm import OpenAIBrain
from santa_line.storage import MemoryRepository
from santa_line.tools import CallContext

SPEC = importlib.util.spec_from_file_location("check_llm", Path(__file__).parents[1] / "scripts/check_llm.py")
check_llm = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(check_llm)


def sse(events):
    return httpx.Response(200, headers={"Content-Type": "text/event-stream"},
                          text="".join("data: " + json.dumps(event) + "\n\n" for event in events))


async def test_custom_endpoint_sdk_stream_and_tool_replay():
    requests = []
    def handler(request):
        assert str(request.url) == "https://provider.invalid/v1/responses"
        body = json.loads(request.content)
        requests.append(body)
        assert body["model"] == "provider-model" and body["store"] is False
        assert body["instructions"] and "reasoning" not in body
        if len(requests) == 1:
            return sse([{"type": "response.output_item.done", "output_index": 0, "sequence_number": 1,
                         "item": {"type": "function_call", "id": "fc1", "call_id": "call1", "name": "workshop_echo", "arguments": '{"text":"hello"}', "status": "completed"}}])
        assert body["input"][-1]["type"] == "function_call_output"
        return sse([{"type": "response.output_text.delta", "delta": "Hello!", "item_id": "msg1", "output_index": 0, "content_index": 0, "sequence_number": 1}])
    async with AsyncOpenAI(api_key="test", base_url="https://provider.invalid/v1",
                            http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))) as client:
        await check_llm.check(client, "provider-model")
    assert len(requests) == 2


async def test_chat_only_endpoint_is_actionable():
    async with AsyncOpenAI(api_key="test", base_url="https://provider.invalid/v1", max_retries=0,
                            http_client=httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(404, json={"error": "missing"})))) as client:
        brain = OpenAIBrain(None, "model", helper_available=False, client=client)
        async def token(_):
            pass
        with pytest.raises(RuntimeError, match="Responses API"):
            await brain.respond([], CallContext("CA", "+1555", MemoryRepository()), token)


async def test_brain_passes_base_url_to_real_sdk():
    brain = OpenAIBrain("test", "model", helper_available=False, base_url="https://provider.invalid/v1")
    assert str(brain._client.base_url) == "https://provider.invalid/v1/"
    await brain._client.close()
