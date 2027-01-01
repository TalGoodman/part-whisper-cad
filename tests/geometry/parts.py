"""Small recipes for the tests."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import cadquery as cq

import part_whisper
from part_whisper.contracts import BuildResult, Measurements, RequirementRow
from part_whisper.geometry import build_part, describe
from part_whisper.geometry.build import TrackedPart
from part_whisper.recipe.schema import Recipe

EXAMPLES = Path(part_whisper.__file__).parent / "examples"
EXAMPLE_NAMES = sorted(path.stem for path in EXAMPLES.glob("*.json"))


def example(name: str, **values: float) -> Recipe:
    data = json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))["recipe"]
    for parameter in data["parameters"]:
        parameter["value"] = values.get(parameter["id"], parameter["value"])
    return Recipe.model_validate(data)


def slider(name: str, value: float, measure: dict[str, Any] | None = None, **more: Any) -> Any:
    limits = {"min": -2000, "max": 2000} if more.get("unit") != "count" else {"min": 1, "max": 500}
    return {"id": name, "label": name, "value": value, "measure": measure, **limits, **more}


def recipe(
    *features: dict[str, Any], sliders: list[Any] | None = None, **more: Any
) -> dict[str, Any]:
    return {
        "name": "Test part",
        "summary": "A part for a test.",
        "parameters": sliders or [slider("unused", 1)],
        "features": copy.deepcopy(list(features)),
        **more,
    }


def built(*features: dict[str, Any], sliders: list[Any] | None = None, **more: Any) -> TrackedPart:
    part = build_part(Recipe.model_validate(recipe(*features, sliders=sliders, **more)))
    assert isinstance(part, TrackedPart)
    assert isinstance(part.solid, cq.Solid)
    assert part.solid.isValid()
    assert part.solid.Volume() > 0
    return part


def face(part: TrackedPart, name: str) -> cq.Face:
    """The only piece of a named face."""
    pieces = part.named_faces[name]
    assert len(pieces) == 1, f"{name}: {len(pieces)} pieces"
    return pieces[0]


def looks_to(part: TrackedPart, name: str) -> tuple[float, float, float]:
    x, y, z = (round(value, 3) + 0.0 for value in face(part, name).normalAt().toTuple())
    return x, y, z


def measured(part: TrackedPart) -> tuple[BuildResult, Measurements]:
    result = describe(part)
    assert result.measurements is not None
    return result, result.measurements


def rows(result: BuildResult) -> dict[str, RequirementRow]:
    found = {row.id: row for row in result.rows}
    assert len(found) == len(result.rows), "row ids must be unique"
    return found


def codes(part: TrackedPart | BuildResult) -> set[str]:
    return {problem.code for problem in part.problems}


BLOCK = {"id": "body", "type": "block", "size": [40, 30, 20]}
"""From -20 to 20 in X, from -15 to 15 in Y, from 0 to 20 in Z. 24000 mm³."""
