"""Builds the solid of a recipe.

Owner: geometry.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from part_whisper.built_part import BuiltPart
from part_whisper.contracts import Problem, recipe_hash
from part_whisper.geometry.calls import calls_for, fill
from part_whisper.geometry.kernel import Part, PartError
from part_whisper.geometry.units import length_text
from part_whisper.recipe.formula import FormulaError, evaluate, names_in
from part_whisper.recipe.schema import Recipe


class BuildError(Exception):
    """A recipe does not give a part. The message is written for the user."""

    def __init__(self, problem: Problem) -> None:
        super().__init__(problem.message)
        self.problem = problem


@dataclass(slots=True)
class TrackedPart(BuiltPart):
    """A finished part together with the record of how it was made.

    The record says where each feature should be. The measuring looks there, in the solid, for what
    is really there.
    """

    plan: Part = field(default_factory=Part)
    separated: tuple[Any, tuple[str, ...], Any] | None = None
    """What `separate_faces` found: for which solid and which names, and the divided part"""


def build_part(recipe: Recipe) -> BuiltPart:
    """Build the one valid, closed solid that a recipe describes. Raises BuildError."""
    try:
        plan, solid = _build(recipe, tidy=True)
    except BuildError as first:
        # Merging faces that lie in one plane can fail in rare cases. The part is then built with
        # the extra lines on it.
        if first.problem.code not in {"invalid", "cad_failed"}:
            raise
        plan, solid = _build(recipe, tidy=False)
    part = TrackedPart(
        recipe=recipe,
        recipe_hash=recipe_hash(recipe),
        solid=solid,
        named_faces={},
        problems=[_problem(recipe, "warning", error) for _, error in plan.notes],
        plan=plan,
    )
    part.named_faces = {name: [surface.face for surface in plan.find(name)] for name in plan.made}
    part.problems += _missing_faces(recipe, part)
    return part


def _build(recipe: Recipe, tidy: bool) -> tuple[Part, Any]:
    values = recipe.values()
    plan = Part(tidy)
    for call in calls_for(recipe):
        try:
            arguments = fill(call.arguments, lambda formula: evaluate(formula, values))
            getattr(plan, call.method)(call.feature, **arguments)
        except FormulaError as error:
            raise BuildError(
                Problem(
                    level="error",
                    code="bad_formula",
                    message=f"A size of “{call.feature.replace('_', ' ')}” can't be calculated. "
                    f"{error}",
                    feature=call.feature,
                )
            ) from error
        except PartError as error:
            raise BuildError(_problem(recipe, "error", error, call.feature)) from error
    try:
        solid = plan.finish()
    except PartError as error:
        raise BuildError(_problem(recipe, "error", error)) from error
    return plan, solid


def _problem(
    recipe: Recipe, level: Literal["warning", "error"], error: PartError, feature: str = ""
) -> Problem:
    unit = recipe.display_unit
    return Problem(
        level=level,
        code=error.code,
        message=error.text.format(*(length_text(value, unit) for value in error.lengths)),
        feature=feature or error.feature or None,
        parameter=_parameter(recipe, feature or error.feature, error.size),
    )


def _parameter(recipe: Recipe, feature_id: str, size: str) -> str | None:
    """The slider behind a size, when there is exactly one."""
    if not feature_id or not size:
        return None
    try:
        value = getattr(recipe.feature(feature_id), size, None)
    except KeyError:
        return None
    if not isinstance(value, str) or value == "through" or "." in value:
        return None
    try:
        names = names_in(value)
    except FormulaError:
        return None
    return names.pop() if len(names) == 1 else None


def _missing_faces(recipe: Recipe, part: BuiltPart) -> list[Problem]:
    """Faces that the checks need, but that are not in the finished part."""
    problems = []
    for role, words, names in (
        ("fixed", "where the part is fixed", recipe.faces.fixed),
        ("load", "where the load acts", recipe.faces.load),
    ):
        for name in names:
            if not part.named_faces.get(name):
                feature, _, face = name.partition(".")
                problems.append(
                    Problem(
                        level="warning",
                        code=f"{role}_face_gone",
                        message=f"The face “{face.replace('_', ' ')}” of "
                        f"“{feature.replace('_', ' ')}” is {words}, but it is not in the "
                        "finished part.",
                        feature=feature,
                    )
                )
    return problems
