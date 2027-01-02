"""What every AI provider offers to the rest of the AI code."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from part_whisper.ai.prices import Price

ProviderName = Literal["ollama", "anthropic", "openai_compatible", "recorded"]


class AiError(Exception):
    """The provider can't answer. The message is written for the user and never holds a key.

    `used` is set when the provider has worked on the request, so that it costs money in spite of
    the error. Its numbers are 0 when the provider did not tell them. `requests` counts requests
    that were sent again after no answer came.
    """

    def __init__(self, message: str, used: Reply | None = None, requests: int = 1) -> None:
        super().__init__(message)
        self.used = used
        self.requests = requests


class CutOff(AiError):
    """An answer that ran into its limit."""


@dataclass(frozen=True, slots=True)
class Turn:
    role: Literal["user", "assistant"]
    text: str


@dataclass(frozen=True, slots=True)
class Ask:
    """One request: instructions, the conversation, and the schema of the answer."""

    name: Literal["understand", "design", "edit"]
    system: str
    turns: list[Turn]
    schema: dict[str, Any] = field(repr=False)
    attempt: int = 0
    """0 for the first request, then counted up with each correction"""
    most_output: int | None = None
    """Most tokens that the answer may have, so that it can't cost more than the user allowed"""


@dataclass(frozen=True, slots=True)
class Reply:
    text: str
    input_tokens: int = 0
    output_tokens: int = 0


class Provider(Protocol):
    name: ProviderName
    model: str
    price: Price | None
    """None when the price is not known"""
    sends_schema_as_text: bool
    """True when the schema counts as input tokens"""

    async def ask(self, ask: Ask) -> Reply: ...

    async def models(self) -> list[str]:
        """Models the user can choose from. Raises AiError when the provider can't be reached."""
        ...


CUT_OFF = "The answer of the AI was cut off, because it became too long. Try a shorter description."
REFUSED = "The AI declined to answer this request. Try to describe the part in other words."


def schema_as_text(ask: Ask) -> str:
    """For providers that don't accept the schema as structured output."""
    schema = json.dumps(ask.schema, separators=(",", ":"))
    return (
        f"{ask.system}\n\nAnswer with one JSON object and nothing else. Its JSON schema:\n{schema}"
    )


def only_json(text: str) -> str:
    """Cut away words or a code fence around a JSON object."""
    start, end = text.find("{"), text.rfind("}")
    return text[start : end + 1] if 0 <= start < end else text
