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
    CutOff,
    ProviderName,
    Reply,
    only_json,
    schema_as_text,
)
from part_whisper.ai.providers.net import UNREADABLE, Answer, count, fetch
from part_whisper.ai.providers.ollama import check_model, cloud_model, is_cloud_name
from part_whisper.ai.schemas import strict

OPENAI_HOST = "api.openai.com"
MOST_OUTPUT = 16000
NO_ANSWER = "The AI service can't be reached. Check its address."
TOO_SLOW = "The AI service took too long to answer. Try again later."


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
        self.nearby = is_nearby(self._host)
        self._is_checked = False
        if self.nearby and not key:
            self.price = FREE  # Who wants a key may also send a bill, or pass the request on.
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
            # A proxy in the environment must not see requests to this computer.
            trust_env=not self.nearby,
        )

    async def check_local(self) -> None:
        """A model that an Ollama nearby passes on to its cloud gets no description.

        An Ollama is known by its answer to /api/version. Only the name of the model is sent.
        """
        if not self.nearby or self._is_checked:
            return
        if is_cloud_name(self.model):
            raise cloud_model(self.model)
        root = self._address.removesuffix("/v1")
        try:
            async with self._client(30.0) as client:
                version = await fetch(client, "GET", f"{root}/api/version", seconds=10)
                if version.ok and isinstance((version.data() or {}).get("version"), str):
                    await check_model(client, root, self.model)
        except (httpx.TimeoutException, TimeoutError):
            raise AiError(TOO_SLOW) from None
        except (httpx.HTTPError, httpx.InvalidURL):
            raise AiError(NO_ANSWER) from None
        self._is_checked = True

    async def ask(self, ask: Ask) -> Reply:
        if not self.model:
            raise AiError("Enter the name of the model in the settings.")
        await self.check_local()
        form = {
            "type": "json_schema",
            "json_schema": {"name": ask.name, "strict": True, "schema": strict(ask.schema)},
        }
        response = await self._send(ask, ask.system, form)
        if response.status in {400, 422}:
            # Many services know no schema. Then it goes into the text, and we check the answer.
            response = await self._send(ask, schema_as_text(ask), {"type": "json_object"})
        if response.status in {400, 422}:
            response = await self._send(ask, schema_as_text(ask), None)
        if not response.ok:
            raise self._explained(response.status)
        return _reply(response)

    async def _send(self, ask: Ask, system: str, form: dict[str, Any] | None) -> Answer:
        limit = "max_completion_tokens" if self._host == OPENAI_HOST else "max_tokens"
        body: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                *({"role": turn.role, "content": turn.text} for turn in ask.turns),
            ],
            limit: min(MOST_OUTPUT, ask.most_output or MOST_OUTPUT),
        }
        if form:
            body["response_format"] = form
        try:
            async with self._client(300.0) as client:
                address = f"{self._address}/chat/completions"
                return await fetch(client, "POST", address, seconds=300, body=body)
        except httpx.ConnectTimeout:
            raise AiError(TOO_SLOW) from None
        except (httpx.TimeoutException, TimeoutError):
            raise AiError(TOO_SLOW, Reply("")) from None
        except (httpx.HTTPError, httpx.InvalidURL):
            raise AiError(NO_ANSWER) from None

    async def models(self) -> list[str]:
        try:
            async with self._client(10.0) as client:
                response = await fetch(client, "GET", f"{self._address}/models", seconds=20)
        except (httpx.HTTPError, httpx.InvalidURL, TimeoutError):
            raise AiError(NO_ANSWER) from None
        if not response.ok:
            raise self._explained(response.status)
        found = (response.data() or {}).get("data")
        names = [
            model["id"]
            for model in (found if isinstance(found, list) else [])
            if isinstance(model, dict) and isinstance(model.get("id"), str)
        ]
        return sorted(n for n in names if not (self.nearby and is_cloud_name(n)))[:200]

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


def _reply(response: Answer) -> Reply:
    data = response.data() or {}
    usage = data.get("usage")
    usage = usage if isinstance(usage, dict) else {}
    tokens = count(usage.get("prompt_tokens")), count(usage.get("completion_tokens"))
    choices = data.get("choices")
    choice = choices[0] if isinstance(choices, list) and choices else None
    message = choice.get("message") if isinstance(choice, dict) else None
    if not isinstance(choice, dict) or not isinstance(message, dict):
        raise AiError(UNREADABLE, Reply("", *tokens))
    if message.get("refusal") or choice.get("finish_reason") == "content_filter":
        raise AiError(REFUSED, Reply("", *tokens))
    if choice.get("finish_reason") == "length":
        raise CutOff(CUT_OFF, Reply("", *tokens))
    text = message.get("content")
    if text is not None and not isinstance(text, str):
        raise AiError(UNREADABLE, Reply("", *tokens))
    return Reply(only_json(text or ""), *tokens)
