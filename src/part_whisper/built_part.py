"""The finished solid as it is handed from the geometry code to the checks.

It lives only inside a worker process, because CadQuery shapes can't be sent between processes.

Owner: main session.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
from numpy.typing import NDArray

from part_whisper.contracts import Problem
from part_whisper.recipe.schema import Recipe


@dataclass(slots=True)
class BuiltPart:
    recipe: Recipe
    recipe_hash: str
    solid: Any
    """Exactly one valid cadquery.Solid"""
    named_faces: dict[str, list[Any]]
    """Recipe face name to the cadquery.Face pieces that are left of it in `solid`"""
    problems: list[Problem] = field(default_factory=list)


@dataclass(slots=True)
class Triangles:
    """A closed triangle mesh of a part."""

    vertices: NDArray[np.float64]
    """n x 3"""
    triangles: NDArray[np.int64]
    """m x 3, counter-clockwise seen from outside"""
    triangle_faces: NDArray[np.int64]
    """m, index into `face_names`"""
    face_names: list[str]
