"""Keeps the texts of an opened or saved part honest. Anybody can write a part file.

Only the checks may say how strong a part is. So a promise in a name, a description or an assumption
is cut out, and so is a sentence that looks like a result of PartWhisper.
"""

from __future__ import annotations

import re

from part_whisper.ai.wording import CHECKED, without_claims
from part_whisper.i18n import is_ours
from part_whisper.recipe.schema import Recipe

LONGEST_SENTENCE = 300
"""As many characters as a recipe allows"""


def honest_recipe(recipe: Recipe) -> Recipe:
    """The same part. What decides about its shape and its checks is not touched."""
    name = _name(recipe.name)
    texts = {
        "name": name,
        "summary": _honest(recipe.summary) or f"{name}.",
        "assumptions": [text for old in recipe.assumptions if (text := _honest(old))],
    }
    same = all(getattr(recipe, field) == value for field, value in texts.items())
    return recipe if same else recipe.model_copy(update=texts)


def _honest(text: str) -> str:
    if _is_our_assumption(text):
        return text
    kept: list[str] = []
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        shorter = sentence if _is_our_assumption(sentence) else without_claims(sentence)
        if shorter and not CHECKED.search(shorter) and not is_ours(shorter, "result"):
            kept.append(shorter)
    return " ".join(kept)[:LONGEST_SENTENCE].rstrip()


def _is_our_assumption(text: str) -> bool:
    """Ours may say "because it carries the load", which would count as a promise otherwise."""
    return is_ours(text, "recipe") and not CHECKED.search(text)


def _name(name: str) -> str:
    """Word by word, because a user may well call a part "Hook to hold a bag"."""
    words = name.split()
    kept = [word for word in words if _harmless(word)]
    if kept != words:
        name = " ".join(kept)
        name = name[:1].upper() + name[1:]
    return "Part" if not re.search(r"\w", name) or CHECKED.search(name) else name


def _harmless(word: str) -> bool:
    sentence = f"{word} for that thing."
    return not CHECKED.search(word) and without_claims(sentence) == sentence
