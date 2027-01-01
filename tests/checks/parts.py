"""Parts for the tests of the checks, built without any geometry code of PartWhisper."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import cadquery as cq

import part_whisper
from part_whisper.built_part import BuiltPart, Triangles
from part_whisper.checks.solid import read_surface
from part_whisper.contracts import recipe_hash
from part_whisper.recipe.schema import Recipe

REFERENCE = Path(__file__).parents[1] / "reference"
EXAMPLES = Path(part_whisper.__file__).parent / "examples"

Pick = Callable[[Any], bool]
"""Chooses faces of the solid by position"""


def example_recipe(name: str) -> Recipe:
    text = (EXAMPLES / f"{name}.json").read_text(encoding="utf-8")
    return Recipe.model_validate(json.loads(text)["recipe"])


def reference_solid(name: str) -> cq.Solid:
    return cq.importers.importStep(str(REFERENCE / f"{name}.step")).solids().vals()[0]  # type: ignore[return-value]


def plane(axis: str, place: float, sign: int) -> Pick:
    """Flat faces at a place on an axis that look along it (sign 1) or against it (sign -1)."""

    def pick(face: Any) -> bool:
        if face.geomType() != "PLANE":
            return False
        centre, normal = face.Center(), face.normalAt()
        return (
            abs(getattr(centre, axis) - place) < 1e-4
            and abs(getattr(normal, axis) - sign) < 1e-6
        )

    return pick


def built(recipe: Recipe, solid: Any, names: dict[str, Pick]) -> BuiltPart:
    faces = list(solid.Faces())
    named = {name: [face for face in faces if pick(face)] for name, pick in names.items()}
    missing = [name for name, found in named.items() if not found]
    assert not missing, f"faces not found: {missing}"
    return BuiltPart(recipe, recipe_hash(recipe), solid, named)


def triangulate(part: BuiltPart, tolerance: float = 0.1) -> Triangles:
    """Stands in for the geometry code: every face with its name."""
    surface = read_surface(part.solid, tolerance, 0.3)
    names = [""] * len(surface.faces)
    for name, pieces in part.named_faces.items():
        for number, face in enumerate(part.solid.Faces()):
            if any(face.isSame(piece) for piece in pieces):
                names[number] = name
    return Triangles(surface.points, surface.triangles, surface.face, names)


# ------------------------------------------------------------------------------ parts

BRACKET_FACES: dict[str, Pick] = {
    "body.back": plane("y", 25, 1),
    "body.bottom": plane("z", 0, -1),
    "body.left": plane("x", -30, -1),
    "body.right": plane("x", 30, 1),
    "body.top": plane("z", 60, 1),
    "body.front": plane("y", -25, -1),
    "body.inner_floor": plane("z", 5, 1),
    "body.inner_wall": plane("y", 20, -1),
    "rib.side_high": plane("x", -25, 1),
    "rib.slope": lambda face: abs(face.normalAt().y + 0.6585) < 1e-3,
    "screw_holes.wall": lambda face: face.geomType() == "CYLINDER",
}


def bracket(**requirements: Any) -> BuiltPart:
    recipe = change(example_recipe("wall_bracket"), **requirements)
    return built(recipe, reference_solid("wall_bracket"), BRACKET_FACES)


def change(recipe: Recipe, **requirements: Any) -> Recipe:
    """The same recipe with other requirements."""
    data = recipe.model_dump(mode="json")
    load = requirements.pop("load", ...)
    data["requirements"] |= requirements
    if load is None:
        data["requirements"]["load"] = None
    elif load is not ...:
        data["requirements"]["load"] = (data["requirements"]["load"] or {}) | load
    return Recipe.model_validate(data)


def simple_recipe(name: str, size: tuple[float, float, float], **requirements: Any) -> Recipe:
    length, depth, height = size
    return Recipe.model_validate(
        {
            "name": name,
            "summary": "A part for a test.",
            "parameters": [
                {"id": "length", "label": "Length", "value": length, "min": 1, "max": 1000},
                {"id": "depth", "label": "Depth", "value": depth, "min": 1, "max": 1000},
                {"id": "thickness", "label": "Thickness", "value": height, "min": 1, "max": 1000},
            ],
            "features": [
                {"id": "body", "type": "block", "size": ["length", "depth", "thickness"]}
            ],
            "faces": {"fixed": ["body.left"], "load": ["body.right"]},
            "requirements": requirements,
        }
    )


def block_faces(size: tuple[float, float, float]) -> dict[str, Pick]:
    length, depth, height = size
    return {
        "body.left": plane("x", -length / 2, -1),
        "body.right": plane("x", length / 2, 1),
        "body.front": plane("y", -depth / 2, -1),
        "body.back": plane("y", depth / 2, 1),
        "body.bottom": plane("z", 0, -1),
        "body.top": plane("z", height, 1),
    }


def block(size: tuple[float, float, float]) -> cq.Workplane:
    return cq.Workplane("XY").box(*size, centered=(True, True, False))
