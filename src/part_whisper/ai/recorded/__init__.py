"""Recorded chats, for users without an AI. They are written by hand and always marked as recorded.

A file holds the steps of one example part. A step has the message, other wordings that also count,
the reply, and what happens: a whole recipe, an action, or operations on the current recipe.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from importlib import resources
from typing import Annotated, Any

from pydantic import Field

from part_whisper.ai.draft import DraftProblem
from part_whisper.ai.edits import Edit, apply, changed_parameters
from part_whisper.ai.facts import Answer
from part_whisper.contracts import ChatRequest, ChatResult, Usage
from part_whisper.recipe.schema import Recipe
from part_whisper.server.models import RecordedStep

MARK = "recorded"


class Step(Answer):
    message: str
    also: list[str] = Field(default_factory=list)
    reply: str
    recipe: Recipe | None = None
    edit: Edit | None = None
    action: Annotated[str, Field(pattern="^(none|make_lighter)$")] = "none"

    def matches(self, text: str) -> bool:
        return _plain(text) in {_plain(wording) for wording in (self.message, *self.also)}


@lru_cache(maxsize=1)
def _chats() -> dict[str, list[Step]]:
    chats: dict[str, list[Step]] = {}
    for file in resources.files(__package__).iterdir():
        if file.name.endswith(".json"):
            steps = json.loads(file.read_text(encoding="utf-8"))["steps"]
            chats[file.name.removesuffix(".json")] = [Step.model_validate(step) for step in steps]
    return chats


def _plain(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", text.casefold()).split())


def _play(step: Step, recipe: Recipe | None) -> ChatResult | None:
    usage = Usage(provider="recorded", model=MARK)
    shared: dict[str, Any] = {"kind": "recipe", "message": step.reply, "usage": usage}
    if step.recipe is not None:
        names = [parameter.id for parameter in step.recipe.parameters]
        return ChatResult(recipe=step.recipe, changed_parameters=names, **shared)
    if recipe is None:
        return None
    if step.edit is None:
        return ChatResult(recipe=recipe, action="make_lighter", **shared)
    try:
        new, _ = apply(recipe, step.edit, step.message)
    except DraftProblem:
        return None
    return ChatResult(recipe=new, changed_parameters=changed_parameters(recipe, new), **shared)


def answer(request: ChatRequest) -> ChatResult | None:
    """The recorded answer to this message, or None when there is none for it."""
    for steps in _chats().values():
        for step in steps:
            if step.matches(request.message):
                return _play(step, request.recipe)
    return None


def recorded_steps(example_id: str) -> list[RecordedStep]:
    """All steps of the recorded chat of an example part, in order. Empty when there is none.

    Each step has the message, the reply, the recipe after it, the changed parameters and the
    action. With "make_lighter" the recipe is unchanged, and the browser starts the search.
    """
    result: list[RecordedStep] = []
    recipe: Recipe | None = None
    for step in _chats().get(example_id, []):
        played = _play(step, recipe)
        if played is None or played.recipe is None:
            break
        recipe = played.recipe
        result.append(
            RecordedStep(
                message=step.message,
                reply=step.reply,
                recipe=recipe,
                changed_parameters=played.changed_parameters,
                action=played.action,
            )
        )
    return result
