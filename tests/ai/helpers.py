"""A provider that gives prepared answers, and parts to work with."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from part_whisper.ai.prices import FREE, Price
from part_whisper.ai.providers.base import AiError, Ask, ProviderName, Reply
from part_whisper.recipe.schema import Recipe

ROOT = Path(__file__).resolve().parents[2] / "src" / "part_whisper"
DRAFTS = json.loads((ROOT / "ai" / "prompt_examples.json").read_text("utf-8"))


def example(name: str) -> Recipe:
    data = json.loads((ROOT / "examples" / f"{name}.json").read_text("utf-8"))
    return Recipe.model_validate(data["recipe"])


def facts(**changes: Any) -> dict[str, Any]:
    """An answer of the first step."""
    return {
        "wish": "part",
        "shape": "plate",
        "task": "A plate.",
        "sizes": [],
        "load": None,
        "screws": [],
        "max_size": None,
        "material": None,
        "no_supports": False,
        "special_use": None,
        "conflict": None,
        "questions": [],
    } | changes


def plate(**changes: Any) -> dict[str, Any]:
    """An answer of the second step: the cover plate 70 x 45 x 3 with four M3 holes."""
    return json.loads(json.dumps(DRAFTS["plate"]["draft"])) | changes


class Scripted:
    """Gives the prepared answers in order and keeps what was asked."""

    name: ProviderName = "ollama"
    model = "scripted"
    sends_schema_as_text = True

    def __init__(
        self, *answers: dict[str, Any] | str | AiError, price: Price | None = FREE
    ) -> None:
        self.answers = list(answers)
        self.asked: list[Ask] = []
        self.price = price

    async def ask(self, ask: Ask) -> Reply:
        self.asked.append(ask)
        answer = self.answers.pop(0)
        if isinstance(answer, AiError):
            raise answer
        text = answer if isinstance(answer, str) else json.dumps(answer)
        return Reply(text, 1000, 500)

    async def models(self) -> list[str]:
        return [self.model]
