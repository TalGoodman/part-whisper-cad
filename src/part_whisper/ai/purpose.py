"""Does the finished part do what its name promises? A lid without a top is no lid.

The built part is looked through from above. What is wrong is first repaired by our own code, and
only when that fails, it goes back to the AI.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Literal

from part_whisper.ai.facts import Understanding
from part_whisper.ai.scan import look_along
from part_whisper.ai.tidy import CLOSED, WALL, asks_hole
from part_whisper.ai.wishes import NO_RIM
from part_whisper.contracts import BuildResult
from part_whisper.recipe.schema import Block, Cylinder, Hole, Hollow, Parameter, Recipe

Side = Literal["top", "bottom"]
_NAMES: list[tuple[str, Side]] = [
    (r"\b(?:cap|lid)$", "bottom"),
    (r"\b(?:cup|tray|bowl|dish|bin|pot|container|mug|tub)$", "top"),
]
NEW_WALL = Parameter(
    id="wall",
    label="Wall thickness",
    value=WALL + 0.5,
    unit="mm",
    min=0,
    max=2000,
    source="assumed",
)


@dataclass(frozen=True, slots=True)
class Purpose:
    """What a look through the part must show."""

    opening: Side | None = None
    """Hollow, closed at one end and open at this one"""
    closed: bool = False
    holes_allowed: bool = False
    """The user asked for holes, for example for water"""
    through: bool = False
    """Open from end to end"""

    def problem(self, built: BuildResult) -> str | None:
        """What is wrong with the built part, for the AI."""
        if not (self.closed or self.through):
            return None
        ends = look_along(built, 2)
        if ends is None:
            return None
        if self.through:
            return None if ends.open > 0.1 else "it must be open from the bottom to the top"
        if ends.open > (0.5 if self.holes_allowed else 0.0):
            side = f" and open at the {self.opening}" if self.opening else ""
            return (
                "a hole goes all the way through, so the part closes nothing. It must be closed at "
                f"one end{side}. Give the large hole a depth that is smaller than the height"
            )
        if self.opening and not ends.hollow:
            return (
                f"the part is solid. It must be hollow and open at the {self.opening}. Use a hole "
                "with a depth that is smaller than the height"
            )
        return None


def purpose_of(facts: Understanding, name: str, text: str) -> Purpose:
    holes = asks_hole(text) or bool(facts.screws)
    if facts.shape in CLOSED and NO_RIM.search(text):
        return Purpose(closed=True, holes_allowed=holes)
    if facts.shape in CLOSED:
        side: Side = "top" if CLOSED[facts.shape] == "top" else "bottom"
        return Purpose(side, closed=True, holes_allowed=holes)
    if facts.shape == "adapter":
        return Purpose(through=True)
    if facts.shape == "plug":
        return Purpose(closed=True, holes_allowed=holes)
    if facts.shape in {"round", "block"}:
        for words, opening in _NAMES:
            if re.search(words, name.strip(), re.IGNORECASE):
                return Purpose(opening, closed=True, holes_allowed=holes)
    return Purpose()


def closed_versions(
    recipe: Recipe, purpose: Purpose, width: float
) -> Iterator[tuple[list[Any], list[Parameter]]]:
    """Features and parameters of versions with one closed end, the most careful one first."""
    first = recipe.features[0]
    if not isinstance(first, Block | Cylinder) or getattr(first, "axis", "z") != "z":
        return
    height = first.size[2] if isinstance(first, Block) else first.length
    known = next((p for p in recipe.parameters if re.match(r"(?:wall|top|floor|base)", p.id)), None)
    usable = known is not None and 0.8 <= known.value <= 6
    wall = known.id if known and usable else "wall_thickness"
    parameters = list(recipe.parameters)
    if not usable:
        parameters.append(NEW_WALL.model_copy(update={"id": wall}))
    values = recipe.values()
    side = purpose.opening or "bottom"

    def large(feature: Hole) -> bool:
        diameter = values.get(str(feature.diameter).strip())
        return diameter is None or diameter > 0.4 * width

    # Small holes that nobody asked for go, large ones become blind.
    features: list[Any] = []
    for feature in recipe.features:
        if (
            isinstance(feature, Hole)
            and feature.on.rsplit(".", 1)[-1] in {"top", "bottom"}
            and feature.depth == "through"
            and feature.for_screw is None
        ):
            if large(feature):
                change = {"on": f"{first.id}.{side}", "depth": f"{height} - {wall}"}
                features.append(feature.model_copy(update=change))
            elif purpose.holes_allowed:
                features.append(feature)
            continue
        if isinstance(feature, Hollow) and len(feature.open) > 1:
            feature = feature.model_copy(update={"open": [f"{first.id}.{side}"]})
        features.append(feature)
    if features != recipe.features:
        yield features, parameters
    # Nothing is hollow yet.
    if purpose.opening:
        if isinstance(first, Cylinder):
            inside: Any = Hole(
                id="inside",
                on=f"{first.id}.{side}",
                at=[[0, 0]],
                diameter=f"{first.diameter} - 2 * {wall}",
                depth=f"{height} - {wall}",
            )
        else:
            inside = Hollow(id="inside", wall=wall, open=[f"{first.id}.{side}"])
        if all(f.id != "inside" for f in features):
            rest = [f for f in features if not isinstance(f, Hollow)]
            yield [rest[0], inside, *rest[1:]], parameters
