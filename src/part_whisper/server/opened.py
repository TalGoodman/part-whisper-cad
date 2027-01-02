"""Keeps the texts of an opened or saved part honest. Anybody can write a part file.

Only the checks may say how strong a part is. So a promise in a description or an assumption is cut
out, and so is a sentence that looks like a result of PartWhisper. The name stays: users type it,
and "Strong hook" must not come back as "Hook".
"""

from __future__ import annotations

import re

from part_whisper.ai.wording import CHECKED, without_claims
from part_whisper.i18n import is_ours
from part_whisper.recipe.schema import Recipe

LONGEST_SENTENCE = 300
"""As many characters as a recipe allows"""
NOTHING_LEFT = "A saved part."
"""Not the name, because that could be such a sentence itself"""


def honest_recipe(recipe: Recipe) -> Recipe:
    """The same part. What decides about its shape and its checks is not touched."""
    texts = {
        "summary": _honest(recipe.summary) or NOTHING_LEFT,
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
