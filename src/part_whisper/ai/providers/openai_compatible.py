"""Any address that speaks the chat format of OpenAI, with the user's own key.

https://developers.openai.com/api/docs/guides/structured-outputs
"""

from __future__ import annotations

import ipaddress
from typing import Any
from urllib.parse import urlsplit

import httpx

from part_whisper.ai.prices import FREE, OPENAI, Price
from part_whisper.ai.providers.base import (
    CUT_OFF,
    REFUSED,
    AiError,
    Ask,
    ProviderName,
    Reply,
    only_json,
    schema_as_text,
)
from part_whisper.ai.schemas import strict

OPENAI_HOST = "api.openai.com"
MOST_OUTPUT = 16000


def checked_address(text: str) -> str:
    """The address without a slash at the end. Raises AiError when it must not be used."""
    text = text.strip().rstrip("/")
    if not text:
        raise AiError("Enter the address of the AI service in the settings.")
    try:
        parts = urlsplit(text)
        host, _ = parts.hostname, parts.port
    except ValueError:
        host, parts = None, urlsplit("")
    if parts.scheme not in {"http", "https"} or not host:
        raise AiError("The address of the AI service must start with https:// or http://.")
    if parts.username or parts.password or parts.query or parts.fragment:
        raise AiError("The address of the AI service must not contain a key or a password.")
    if parts.scheme == "http" and not is_nearby(host):
        raise AiError(
            "The address of the AI service must start with https://, to protect your key."
        )
    return text.removesuffix("/chat/completions")


def is_nearby(host: str) -> bool:
    """This computer or the home network, where http is usual and nobody sends a bill."""
    if host == "localhost" or host.endswith((".localhost", ".local")):
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return address.is_loopback or address.is_private


class OpenAiCompatible:
    name: ProviderName = "openai_compatible"
    sends_schema_as_text = True

    def __init__(
        self,
        base_url: str,
        key: str | None,
        model: str,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._address = checked_address(base_url)
        self._host = urlsplit(self._address).hostname or ""
        self.model = model
        self.price: Price | None = None
        if is_nearby(self._host):
            self.price = FREE
        elif self._host == OPENAI_HOST:
            self.price = OPENAI.get(model)
        self._headers = {"Authorization": f"Bearer {key}"} if key else {}
        self._transport = transport

    def _client(self, seconds: float) -> httpx.AsyncClient:
        # Redirects stay off, so the key can't be sent on to another address.
        return httpx.AsyncClient(
            headers=self._headers,
            timeout=httpx.Timeout(seconds, connect=10.0),
            transport=self._transport,
            follow_redirects=False,
        )

    async def ask(self, ask: Ask) -> Reply:
        if not self.model:
            raise AiError("Enter the name of the model in the settings.")
        form = {
            "type": "json_schema",
            "json_schema": {"name": ask.name, "strict": True, "schema": strict(ask.schema)},
        }
        response = await self._send(ask, ask.system, form)
        if response.status_code in {400, 422}:
            # Many services know no schema. Then it goes into the text, and we check the answer.
            response = await self._send(ask, schema_as_text(ask), {"type": "json_object"})
        if response.status_code in {400, 422}:
            response = await self._send(ask, schema_as_text(ask), None)
        if not response.is_success:
            raise self._explained(response.status_code)
        try:
            data = response.json()
            choice = data["choices"][0]
            message = choice["message"]
            usage = data.get("usage") or {}
            if message.get("refusal") or choice.get("finish_reason") == "content_filter":
                raise AiError(REFUSED)
            if choice.get("finish_reason") == "length":
                raise AiError(CUT_OFF)
            return Reply(
                only_json(str(message.get("content") or "")),
                int(usage.get("prompt_tokens") or 0),
                int(usage.get("completion_tokens") or 0),
            )
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            raise AiError("The AI service sent an answer that PartWhisper can't read.") from None

    async def _send(self, ask: Ask, system: str, form: dict[str, Any] | None) -> httpx.Response:
        limit = "max_completion_tokens" if self._host == OPENAI_HOST else "max_tokens"
        body: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                *({"role": turn.role, "content": turn.text} for turn in ask.turns),
            ],
            limit: MOST_OUTPUT,
        }
        if form:
            body["response_format"] = form
        try:
            async with self._client(300.0) as client:
                return await client.post(f"{self._address}/chat/completions", json=body)
        except httpx.TimeoutException:
            raise AiError("The AI service took too long to answer. Try again later.") from None
        except (httpx.HTTPError, httpx.InvalidURL):
            raise AiError("The AI service can't be reached. Check its address.") from None

    async def models(self) -> list[str]:
        try:
            async with self._client(10.0) as client:
                response = await client.get(f"{self._address}/models")
        except (httpx.HTTPError, httpx.InvalidURL):
            raise AiError("The AI service can't be reached. Check its address.") from None
        if not response.is_success:
            raise self._explained(response.status_code)
        try:
            return sorted(str(model["id"]) for model in response.json()["data"])[:200]
        except (ValueError, KeyError, TypeError):
            return []

    def _explained(self, code: int) -> AiError:
        if code in {401, 403}:
            return AiError("The AI service did not accept the key. Check it in the settings.")
        if code == 402:
            return AiError("Your account at the AI service has no credit left.")
        if code == 404:
            return AiError("The AI service does not know this address or model.")
        if code == 429:
            return AiError("The limit of your account at the AI service is reached. Try later.")
        return AiError(f"The AI service reported an error (code {code}). Try again later.")
