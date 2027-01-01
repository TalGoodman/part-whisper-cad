"""Ollama on this computer. Free, and nothing leaves the computer.

Written for the HTTP API of Ollama 0.40: https://docs.ollama.com/api/chat

Ollama can also pass requests on to models in its cloud. Those are never used here. Ollama knows
them by the tag "cloud" or a tag that ends in "-cloud" (internal/modelref in its source), and
reports `remote_model` and `remote_host` for them (https://docs.ollama.com/api/tags). A copy of such
a model can have any name, so the fields are checked too, before a description is sent.
"""

from __future__ import annotations

import json
from typing import Any

import httpx

from part_whisper.ai.prices import FREE, Price
from part_whisper.ai.providers.base import CUT_OFF, AiError, Ask, CutOff, ProviderName, Reply

ADDRESS = "http://127.0.0.1:11434"
DEFAULT_MODEL = "qwen3.5:9b"
CONTEXT_TOKENS = 8192
"""Enough for the longest description. More would push part of the model out of 8 GB of memory."""
MOST_OUTPUT = {"understand": 900, "design": 2000, "edit": 1000}
"""About three times a usual answer"""
NOT_RUNNING = (
    "Ollama does not answer on this computer. Start Ollama, or install it from ollama.com, "
    "and try again."
)


def cloud_model(model: str) -> AiError:
    return AiError(
        f"{model} runs in the cloud of Ollama, not on this computer. It would send your "
        "description away, so PartWhisper does not use it. Choose a local model, such as "
        f"{DEFAULT_MODEL}."
    )


def is_cloud_name(model: str) -> bool:
    """A little stricter than Ollama: "name-cloud" without a tag counts too."""
    last = model.strip().casefold().rsplit("/", 1)[-1].rsplit(":", 1)[-1].strip()
    return last == "cloud" or last.endswith("-cloud")


def is_remote(answer: Any) -> bool:
    return isinstance(answer, dict) and bool(
        answer.get("remote_host") or answer.get("remote_model")
    )


_sorts_keys: set[str] = set()
"""Models whose answers came with the keys in alphabetical order, see `keeps_order`"""


def keeps_order(text: str, schema: dict[str, Any]) -> bool:
    """False when Ollama wrote the keys in another order than the schema.

    It does so for some model families. The type of a feature then comes after its sizes, and the
    model loses its way. These models do much better with plain JSON and the examples.
    """
    try:
        answer = json.loads(text)
    except ValueError:
        return True
    wanted = [key for key in schema.get("properties", {}) if key in answer]
    return not isinstance(answer, dict) or [key for key in answer if key in wanted] == wanted


class Ollama:
    name: ProviderName = "ollama"
    price: Price | None = FREE
    sends_schema_as_text = False

    def __init__(self, model: str = "", transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.model = model or DEFAULT_MODEL
        self._transport = transport
        self._is_local = False

    def _client(self, seconds: float) -> httpx.AsyncClient:
        # trust_env=False: a proxy in the environment must not see requests to this computer.
        return httpx.AsyncClient(
            base_url=ADDRESS,
            timeout=httpx.Timeout(seconds, connect=3.0),
            transport=self._transport,
            trust_env=False,
        )

    async def check_local(self) -> None:
        """Ask Ollama where the model runs. Only the name is sent for this, never a description."""
        if is_cloud_name(self.model):
            raise cloud_model(self.model)
        if self._is_local:
            return
        try:
            async with self._client(30.0) as client:
                response = await client.post("/api/show", json={"model": self.model})
            facts = response.json()
        except (httpx.HTTPError, ValueError):
            raise AiError(NOT_RUNNING) from None
        if response.status_code == 404:
            raise AiError(f"The model {self.model} is not installed. Run: ollama pull {self.model}")
        if response.is_error:
            raise AiError(f"Ollama reported an error (code {response.status_code}).")
        if is_remote(facts):
            raise cloud_model(self.model)
        self._is_local = True

    async def ask(self, ask: Ask) -> Reply:
        await self.check_local()
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": ask.system},
                *({"role": turn.role, "content": turn.text} for turn in ask.turns),
            ],
            "format": "json" if self.model in _sorts_keys else ask.schema,
            "stream": False,
            "think": False,
            "keep_alive": "15m",
            "options": {
                # When corrected, small models repeat their answer word for word at 0.1.
                "temperature": 0.1 if ask.attempt == 0 else 0.7,
                "num_ctx": CONTEXT_TOKENS,
                "num_predict": MOST_OUTPUT[ask.name],
            },
        }
        try:
            async with self._client(300.0) as client:
                response = await client.post("/api/chat", json=body)
        except httpx.TimeoutException:
            raise AiError("The AI on this computer took longer than five minutes.") from None
        except httpx.HTTPError:
            raise AiError(NOT_RUNNING) from None
        if response.status_code == 404:
            raise AiError(f"The model {self.model} is not installed. Run: ollama pull {self.model}")
        if response.is_error:
            raise AiError(
                f"Ollama reported an error (code {response.status_code}). "
                "The model may not fit into the memory of this computer."
            )
        data = response.json()
        if is_remote(data):
            raise cloud_model(self.model)
        if data.get("done_reason") == "length":
            raise CutOff(CUT_OFF)
        text = str(data.get("message", {}).get("content", ""))
        if not keeps_order(text, ask.schema):
            _sorts_keys.add(self.model)
        return Reply(
            text,
            int(data.get("prompt_eval_count") or 0),
            int(data.get("eval_count") or 0),
        )

    async def models(self) -> list[str]:
        """The models on this computer. Models in the cloud are left out."""
        try:
            async with self._client(5.0) as client:
                response = await client.get("/api/tags")
                response.raise_for_status()
                found = response.json()["models"]
                return sorted(
                    str(model["name"])
                    for model in found
                    if not is_remote(model) and not is_cloud_name(str(model["name"]))
                )
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            raise AiError(NOT_RUNNING) from None
