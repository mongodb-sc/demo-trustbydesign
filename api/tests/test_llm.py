import json

import httpx
import pytest
import respx

from app.core.llm import Api, ChatProvider, LLMAuthError, LLMError, make_chat_provider
from app.core.settings import Settings

BASE = "https://llm.example.com/v1"
SCHEMA = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]}


def provider(api: Api = "responses") -> ChatProvider:
    return ChatProvider("sk-test-key-123456", "m1", BASE, api, backoff=0)


def responses_reply(text: str) -> httpx.Response:
    output = [
        {"type": "reasoning", "summary": []},
        {
            "type": "message",
            "role": "assistant",
            "content": [{"type": "output_text", "text": text}],
        },
    ]
    return httpx.Response(200, json={"object": "response", "output": output})


def chat_reply(content: str) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


@respx.mock
async def test_responses_payload_and_parsed_json():
    route = respx.post(f"{BASE}/responses").mock(return_value=responses_reply('{"ok": true}'))
    out = await provider().complete_json([{"role": "user", "content": "hi"}], SCHEMA, "check")
    assert out == {"ok": True}
    req = route.calls[0].request
    body = json.loads(req.content)
    assert req.headers["Authorization"] == "Bearer sk-test-key-123456"
    assert body["model"] == "m1" and body["temperature"] == 0
    assert body["input"] == [{"role": "user", "content": "hi"}]
    assert body["text"]["format"] == {
        "type": "json_schema",
        "name": "check",
        "schema": SCHEMA,
        "strict": True,
    }


@respx.mock
async def test_responses_refusal_raises():
    refusal = {"type": "message", "content": [{"type": "refusal", "refusal": "no"}]}
    respx.post(f"{BASE}/responses").mock(
        return_value=httpx.Response(200, json={"output": [refusal]})
    )
    with pytest.raises(LLMError, match="refused"):
        await provider().complete_json([], SCHEMA)


@respx.mock
async def test_chat_completions_payload_and_parsed_json():
    route = respx.post(f"{BASE}/chat/completions").mock(return_value=chat_reply('{"ok": true}'))
    out = await provider("chat_completions").complete_json([], SCHEMA, "check")
    assert out == {"ok": True}
    body = json.loads(route.calls[0].request.content)
    assert body["response_format"]["json_schema"] == {
        "name": "check",
        "schema": SCHEMA,
        "strict": True,
    }


@respx.mock
async def test_retries_429_then_succeeds():
    route = respx.post(f"{BASE}/responses").mock(
        side_effect=[httpx.Response(429), httpx.Response(503), responses_reply('{"ok": false}')]
    )
    assert await provider().complete_json([], SCHEMA) == {"ok": False}
    assert route.call_count == 3


@respx.mock
async def test_auth_error_not_retried():
    route = respx.post(f"{BASE}/responses").mock(return_value=httpx.Response(401))
    with pytest.raises(LLMAuthError):
        await provider().complete_json([], SCHEMA)
    assert route.call_count == 1


@respx.mock
async def test_invalid_json_content_raises():
    respx.post(f"{BASE}/responses").mock(return_value=responses_reply("not json"))
    with pytest.raises(LLMError):
        await provider().complete_json([], SCHEMA)


def test_make_chat_provider_requires_key_and_defaults_to_gateway():
    assert make_chat_provider(Settings()) is None
    p = make_chat_provider(Settings(llm_api_key="sk-abc"))
    assert p is not None
    assert (p.base_url, p.api) == ("https://ai-gateway.corp.mongodb.com/openai/v1", "responses")
    p = make_chat_provider(
        Settings(
            llm_api_key="sk-abc",
            llm_base_url="http://localhost:11434/v1",
            llm_api="chat_completions",
        )
    )
    assert p is not None and p.path == "/chat/completions"
