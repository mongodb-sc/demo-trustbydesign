"""OpenAI-compatible LLM client (Responses or Chat Completions API) with JSON-schema output."""

from __future__ import annotations

import asyncio
import json
from typing import TYPE_CHECKING, Any, Literal

import httpx

if TYPE_CHECKING:
    from app.core.settings import Settings

RETRY_STATUS = {429, 500, 502, 503, 504}
Api = Literal["responses", "chat_completions"]


class LLMError(Exception):
    pass


class LLMAuthError(LLMError):
    pass


class LLMUnavailableError(LLMError):
    pass


class ChatProvider:
    def __init__(
        self,
        api_key: str,
        model: str,
        base_url: str,
        api: Api = "responses",
        *,
        timeout: float = 45.0,
        retries: int = 2,
        backoff: float = 1.0,
    ):
        self.api_key = api_key
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.api = api
        self.timeout = timeout
        self.retries = retries
        self.backoff = backoff

    @property
    def path(self) -> str:
        return "/responses" if self.api == "responses" else "/chat/completions"

    def payload(
        self, messages: list[dict[str, str]], schema: dict[str, Any], name: str
    ) -> dict[str, Any]:
        if self.api == "responses":
            return {
                "model": self.model,
                "input": messages,
                "temperature": 0,
                "text": {
                    "format": {
                        "type": "json_schema",
                        "name": name,
                        "schema": schema,
                        "strict": True,
                    }
                },
            }
        return {
            "model": self.model,
            "messages": messages,
            "temperature": 0,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": name, "schema": schema, "strict": True},
            },
        }

    def _content(self, data: dict[str, Any]) -> str:
        if self.api == "chat_completions":
            return data["choices"][0]["message"]["content"]
        if isinstance(data.get("output_text"), str):
            return data["output_text"]
        for item in data.get("output") or []:
            for part in item.get("content") or []:
                if part.get("type") == "output_text":
                    return part["text"]
                if part.get("type") == "refusal":
                    raise LLMError(f"LLM refused: {str(part.get('refusal', ''))[:200]}")
        raise KeyError("output_text")

    async def complete_json(
        self, messages: list[dict[str, str]], schema: dict[str, Any], name: str = "response"
    ) -> dict[str, Any]:
        data = await self._post(self.path, self.payload(messages, schema, name))
        try:
            parsed = json.loads(self._content(data))
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise LLMError(f"LLM returned an unexpected response: {type(exc).__name__}") from None
        if not isinstance(parsed, dict):
            raise LLMError("LLM returned JSON that is not an object")
        return parsed

    async def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        headers = {"Authorization": f"Bearer {self.api_key}"}
        last: Exception | None = None
        async with httpx.AsyncClient(base_url=self.base_url, timeout=self.timeout) as client:
            for attempt in range(self.retries + 1):
                if attempt:
                    await asyncio.sleep(self.backoff * 2 ** (attempt - 1))
                try:
                    resp = await client.post(path, json=payload, headers=headers)
                except httpx.TimeoutException:
                    last = LLMUnavailableError("LLM request timed out")
                    continue
                except httpx.TransportError as exc:
                    last = LLMUnavailableError(f"LLM unreachable: {type(exc).__name__}")
                    continue
                if resp.status_code in (401, 403):
                    raise LLMAuthError(f"LLM provider rejected the API key ({resp.status_code})")
                if resp.status_code in RETRY_STATUS:
                    last = LLMUnavailableError(f"LLM provider error {resp.status_code}")
                    continue
                if resp.status_code >= 400:
                    raise LLMError(f"LLM provider error {resp.status_code}: {resp.text[:200]}")
                return resp.json()
        assert last is not None
        raise last


def make_chat_provider(settings: Settings) -> ChatProvider | None:
    if not settings.llm_api_key:
        return None
    return ChatProvider(
        settings.llm_api_key, settings.llm_model, settings.llm_base_url, settings.llm_api
    )
