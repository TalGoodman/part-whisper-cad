"""Ollama on this computer. Free, and nothing leaves the computer.

Written for the HTTP API of Ollama 0.40: https://docs.ollama.com/api/chat
"""

from __future__ import annotations

import httpx

from part_whisper.ai.prices import FREE, Price
from part_whisper.ai.providers.base import CUT_OFF, AiError, Ask, ProviderName, Reply

ADDRESS = "http://127.0.0.1:11434"
DEFAULT_MODEL = "qwen3.5:9b"
CONTEXT_TOKENS = 8192
"""Enough for the longest description. More would push part of the model out of 8 GB of memory."""
MOST_OUTPUT = {"understand": 1200, "design": 3000, "edit": 2000}
NOT_RUNNING = (
    "Ollama does not answer on this computer. Start Ollama, or install it from ollama.com, "
    "and try again."
)


class Ollama:
    name: ProviderName = "ollama"
    price: Price | None = FREE
    sends_schema_as_text = False

    def __init__(self, model: str = "", transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.model = model or DEFAULT_MODEL
        self._transport = transport

    def _client(self, seconds: float) -> httpx.AsyncClient:
        # trust_env=False: a proxy in the environment must not see requests to this computer.
        return httpx.AsyncClient(
            base_url=ADDRESS,
            timeout=httpx.Timeout(seconds, connect=3.0),
            transport=self._transport,
            trust_env=False,
        )

    async def ask(self, ask: Ask) -> Reply:
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": ask.system},
                *({"role": turn.role, "content": turn.text} for turn in ask.turns),
            ],
            "format": ask.schema,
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
        if data.get("done_reason") == "length":
            raise AiError(CUT_OFF)
        return Reply(
            str(data.get("message", {}).get("content", "")),
            int(data.get("prompt_eval_count") or 0),
            int(data.get("eval_count") or 0),
        )

    async def models(self) -> list[str]:
        try:
            async with self._client(5.0) as client:
                response = await client.get("/api/tags")
                response.raise_for_status()
                return sorted(str(model["name"]) for model in response.json()["models"])
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            raise AiError(NOT_RUNNING) from None
