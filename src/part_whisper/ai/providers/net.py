"""Reads the answer of a server that may be broken or hostile: in pieces, and never without end."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from typing import Any, Literal

import httpx

from part_whisper.ai.providers.base import AiError, Reply

MOST_BYTES = 2_000_000
"""Far more than any answer with a part. A usual one has 5,000."""
TOO_LONG = (
    "The answer of the AI was far too long and was not read. Try again, or use another model."
)
UNREADABLE = "The AI service sent an answer that PartWhisper can't read."
NOT_PACKED = {"Accept-Encoding": "identity"}
"""A small packed answer can hold gigabytes, so none is asked for and none is unpacked."""


@dataclass(frozen=True, slots=True)
class Answer:
    status: int
    body: bytes

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300

    def data(self) -> dict[str, Any] | None:
        """The JSON object in the answer, or None when there is none."""
        try:
            found = json.loads(self.body)
        except (ValueError, RecursionError):
            return None
        return found if isinstance(found, dict) else None


async def fetch(
    client: httpx.AsyncClient,
    method: Literal["GET", "POST"],
    address: str,
    *,
    seconds: float,
    body: dict[str, Any] | None = None,
) -> Answer:
    """One request. Raises httpx.HTTPError, TimeoutError after `seconds` in all, or AiError when
    the answer is too long."""
    async with (
        asyncio.timeout(seconds),
        client.stream(method, address, json=body, headers=NOT_PACKED) as response,
    ):
        if response.headers.get("Content-Encoding", "identity").strip().casefold() != "identity":
            raise AiError(UNREADABLE, Reply(""))
        read = bytearray()
        async for piece in response.aiter_bytes():
            read += piece
            if len(read) > MOST_BYTES:
                raise AiError(TOO_LONG, Reply(""))
        return Answer(response.status_code, bytes(read))


def count(value: Any) -> int:
    """A number of tokens from an answer. 0 when it is no sensible number."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return 0
    return int(value) if 0 <= value <= 100_000_000 else 0
