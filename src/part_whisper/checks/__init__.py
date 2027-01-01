"""Strength, printing, weight, and the search for a lighter part.

The heavy libraries are only loaded when a check runs, because the build worker needs `weight_g`
and has to start fast.

Owner: engineering-checks.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from part_whisper.checks.materials import weight_g
from part_whisper.contracts import CheckSettings, ChecksResult, LighterResult
from part_whisper.recipe.schema import Recipe

if TYPE_CHECKING:
    from part_whisper.built_part import BuiltPart

__all__ = ["Progress", "make_lighter", "run_checks", "weight_g"]

Progress = Callable[[float, str], None]
"""Share done from 0 to 1, and a short text for the user"""


def run_checks(part: BuiltPart, settings: CheckSettings, progress: Progress) -> ChecksResult:
    """Check strength and printing together, because they share the print direction."""
    from part_whisper.checks.run import run_checks as run

    return run(part, settings, progress)


def make_lighter(
    recipe: Recipe,
    settings: CheckSettings,
    build: Callable[[Recipe], BuiltPart],
    progress: Progress,
) -> LighterResult:
    """Search for a lighter version that passes the same checks. No AI is involved."""
    from part_whisper.checks.lighter import make_lighter as search

    return search(recipe, settings, build, progress)
