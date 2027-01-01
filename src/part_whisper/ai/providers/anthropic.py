"""The Claude API with the user's own key, through the official package.

https://platform.claude.com/docs/en/build-with-claude/structured-outputs
"""

from __future__ import annotations

import asyncio
from typing import Any, cast

import anthropic
from anthropic.types import MessageParam

from part_whisper.ai.prices import ANTHROPIC, Price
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
from part_whisper.ai.schemas import strict

ADDRESS = "https://api.anthropic.com"
"""Given on purpose: the package would otherwise follow ANTHROPIC_BASE_URL with the user's key."""
DEFAULT_MODEL = "claude-sonnet-5-6"
"""In the trial of 2027-01-01 it made as many right parts as Opus, for half the price"""
SUGGESTED = ["claude-sonnet-5-6", "claude-opus-5-6", "claude-haiku-5-5"]
WITHOUT_EFFORT = {"claude-haiku-4-5"}
MOST_OUTPUT = 16000
RETRIES = 2
"""Only when Anthropic turned the request away at once (code 429 or 529): that costs nothing. After
a timeout, a lost connection or another error of the service, the answer may already be paid for.
Then the request is never sent again, and its highest cost counts."""
TURNED_AWAY = {429, 529}


PAUSE = 1.0
"""Seconds before the second try. The third waits twice as long."""


class Anthropic:
    name: ProviderName = "anthropic"
    sends_schema_as_text = True

    def __init__(self, key: str, model: str = "", http_client: Any = None) -> None:
        self.model = model or DEFAULT_MODEL
        self.price: Price | None = ANTHROPIC.get(self.model)
        self._client = anthropic.AsyncAnthropic(
            api_key=key,
            base_url=ADDRESS,
            timeout=180.0,
            max_retries=0,
            http_client=http_client,
        )

    async def ask(self, ask: Ask) -> Reply:
        config: dict[str, Any] = {}
        if self.model in ANTHROPIC and self.model not in WITHOUT_EFFORT:
            config["effort"] = "low" if ask.name == "understand" else "medium"
        form = {"type": "json_schema", "schema": strict(ask.schema)}
        try:
            message = await self._send(ask, ask.system, config | {"format": form})
        except anthropic.BadRequestError:
            # The API limits how complex a schema may be, without publishing the exact limit. Our
            # own models check the answer in any case, so the schema can also go into the text.
            try:
                message = await self._send(ask, schema_as_text(ask), config)
            except anthropic.APIError as error:
                raise _explained(error, self.model) from None
        except anthropic.APIError as error:
            raise _explained(error, self.model) from None
        tokens = message.usage.input_tokens, message.usage.output_tokens
        if message.stop_reason == "refusal":
            raise AiError(REFUSED, Reply("", *tokens))
        if message.stop_reason == "max_tokens":
            raise CutOff(CUT_OFF, Reply("", *tokens))
        texts = [block.text for block in message.content if block.type == "text"]
        # After "schema_enforcement_failed" the text is useless. An empty answer is asked again.
        usable = bool(texts) and message.stop_reason == "end_turn"
        return Reply(only_json(texts[-1]) if usable else "", *tokens)

    async def _send(self, ask: Ask, system: str, config: dict[str, Any]) -> anthropic.types.Message:
        for attempt in range(RETRIES):
            try:
                return await self._send_once(ask, system, config)
            except anthropic.APIStatusError as error:
                if error.status_code not in TURNED_AWAY:
                    raise
                await asyncio.sleep(PAUSE * 2**attempt)
        return await self._send_once(ask, system, config)

    async def _send_once(
        self, ask: Ask, system: str, config: dict[str, Any]
    ) -> anthropic.types.Message:
        turns = [{"role": turn.role, "content": turn.text} for turn in ask.turns]
        return await self._client.messages.create(
            model=self.model,
            max_tokens=min(MOST_OUTPUT, ask.most_output or MOST_OUTPUT),
            system=system,
            messages=cast(list[MessageParam], turns),
            output_config=config if config else anthropic.omit,  # type: ignore[arg-type]
        )

    async def models(self) -> list[str]:
        """A free request that also shows whether the key works."""
        try:
            await self._client.with_options(timeout=10.0, max_retries=0).models.list(limit=1)
        except anthropic.APIError as error:
            raise _explained(error, self.model) from None
        return SUGGESTED


def _explained(error: anthropic.APIError, model: str) -> AiError:
    """Our own words only. The text of the provider is never shown."""
    if isinstance(error, anthropic.APITimeoutError):
        text = "Anthropic took too long to answer. Try again later."
        return AiError(text, Reply(""))
    if isinstance(error, anthropic.APIConnectionError):
        text = "Anthropic can't be reached. Check the internet connection."
        # Without a connection nothing was sent. A connection that broke later may cost money.
        never_sent = type(error.__cause__).__name__ == "ConnectError"
        return AiError(text, None if never_sent else Reply(""))
    if isinstance(error, anthropic.AuthenticationError | anthropic.PermissionDeniedError):
        return AiError("Anthropic did not accept the key. Check it in the settings.")
    if isinstance(error, anthropic.NotFoundError):
        return AiError(f"Anthropic does not offer the model {model}.")
    if isinstance(error, anthropic.RateLimitError):
        return AiError("The limit of your Anthropic account is reached. Try again later.")
    code = getattr(error, "status_code", None)
    if code == 402:
        return AiError("Your Anthropic account has no credit left.")
    paid = code is None or (code >= 500 and code not in TURNED_AWAY)
    text = f"Anthropic reported an error (code {code or 'unknown'}). Try again later."
    return AiError(text, Reply("") if paid else None)
