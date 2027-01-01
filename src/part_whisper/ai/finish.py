"""Adds to a draft what an AI should not have to write: how each slider is measured, its range, its
step and its group. All of it follows from the features, so small models can't get it wrong."""

from __future__ import annotations

import math
import re
from collections.abc import Iterator
from itertools import combinations
from typing import Any, Literal

from pydantic import BaseModel

from part_whisper.ai.layout import Face, Layout, Vec, lay_out
from part_whisper.recipe.formula import FormulaError, evaluate
from part_whisper.recipe.schema import (
    Block,
    Boss,
    Chamfer,
    CircularPattern,
    Cylinder,
    Extrude,
    Fillet,
    Hole,
    Hollow,
    LinearPattern,
    Measure,
    MeasureCount,
    MeasureDepth,
    MeasureDiameter,
    MeasureDistance,
    MeasureExtent,
    MeasureLeg,
    MeasureRadius,
    MeasureSize,
    MeasureSpacing,
    MeasureToFace,
    Parameter,
    Pocket,
    Profile,
    Recipe,
    Revolve,
    Rib,
    Slot,
)

# Clearance holes from ISO 273: fine, medium, coarse. The same values are in docs/ENGINEERING.md.
CLEARANCE: dict[str, tuple[float, float, float]] = {
    "M2": (2.2, 2.4, 2.6),
    "M2.5": (2.7, 2.9, 3.1),
    "M3": (3.2, 3.4, 3.6),
    "M4": (4.3, 4.5, 4.8),
    "M5": (5.3, 5.5, 5.8),
    "M6": (6.4, 6.6, 7.0),
    "M8": (8.4, 9.0, 10.0),
    "M10": (10.5, 11.0, 12.0),
}
NUDGE = 0.01
CLOSE = 1e-4

_NAME = re.compile(r"[a-z_][a-z0-9_]*")


def expressions(feature: BaseModel) -> Iterator[tuple[str, float | str]]:
    """Every number and formula of a feature with its path, such as ("size.0", "width")."""
    texts = {"id", "type", "kind", "operation", "shape", "axis", "second_axis", "plane", "style"}
    texts |= {"for_screw", "on", "of", "between", "faces", "face", "feature", "open"}

    def visit(path: str, value: Any) -> Iterator[tuple[str, float | str]]:
        if isinstance(value, BaseModel):
            for name in type(value).model_fields:
                if name not in texts:
                    yield from visit(f"{path}.{name}".lstrip("."), getattr(value, name))
        elif isinstance(value, list):
            for index, item in enumerate(value):
                yield from visit(f"{path}.{index}", item)
        elif isinstance(value, int | float | str) and not isinstance(value, bool):
            yield path, value

    yield from visit("", feature)


def names_used(feature: BaseModel) -> set[str]:
    found: set[str] = set()
    for _, expression in expressions(feature):
        if isinstance(expression, str) and expression != "through":
            found.update(_NAME.findall(expression))
    return found - {"min", "max"}


def direct_uses(recipe: Recipe, parameter: str) -> list[tuple[Any, str]]:
    """Places where a parameter stands alone, not inside a longer formula."""
    return [
        (feature, path)
        for feature in recipe.features
        for path, expression in expressions(feature)
        if isinstance(expression, str) and expression.strip() == parameter
    ]


# --------------------------------------------------------------------------- measuring


def find_measure(recipe: Recipe, parameter: Parameter, layout: Layout) -> Measure | None:
    for feature, path in direct_uses(recipe, parameter.id):
        if measure := _by_field(recipe, feature, path, layout):
            return measure
    if parameter.unit != "mm":
        return None
    values = recipe.values()
    values[parameter.id] += NUDGE
    nudged = lay_out(recipe, values)
    return (
        _as_size(parameter.value, layout, nudged)
        or _as_spacing(recipe, parameter.value, layout, nudged)
        or _as_distance(parameter.value, layout, nudged)
        or _as_edge_distance(recipe, parameter.value, layout, nudged)
        or _as_rest(recipe, parameter.value, layout, nudged)
    )


def _by_field(recipe: Recipe, feature: Any, path: str, layout: Layout) -> Measure | None:
    first = recipe.features[0]
    own = feature.id
    match feature, path:
        case ((Cylinder(operation="add") | Hole() | Boss()), "diameter"):
            return MeasureDiameter(feature=own)
        case Hole(), "head_diameter":
            return MeasureDiameter(feature=own, part="head")
        case Boss(), "hole_diameter":
            return MeasureDiameter(feature=own, part="hole")
        case (Slot(), "length") | (Pocket(), "size.0"):
            return MeasureExtent(feature=own, direction="length")
        case (Slot(), "width") | (Pocket(), "size.1"):
            return MeasureExtent(feature=own, direction="width")
        case ((Hole() | Slot() | Pocket()), "depth"):
            return MeasureDepth(feature=own)
        case (Fillet(), "radius") | (Chamfer(), "size"):
            return MeasureRadius(feature=own)
        case Profile(), "thickness":
            upper = "floor_front" if feature.shape == "t" else "inner_floor"
            return MeasureDistance(between=[f"{own}.bottom", f"{own}.{upper}"])
        case Rib(), "thickness":
            return MeasureDistance(between=[f"{own}.side_low", f"{own}.side_high"])
        case Rib(), "legs.0":
            return MeasureLeg(feature=own, along="first")
        case Rib(), "legs.1":
            return MeasureLeg(feature=own, along="second")
        case Boss(), "height":
            return MeasureDistance(between=[feature.on, f"{own}.top"])
        case Hollow(), "wall" if isinstance(first, Block | Cylinder):
            for side in ("bottom", "left", "front", "right", "back", "top"):
                if layout.faces.get(f"{own}.inner_{side}"):
                    return MeasureDistance(between=[f"{first.id}.{side}", f"{own}.inner_{side}"])
        case ((LinearPattern() | CircularPattern()), "count"):
            single = len(feature.of) == 1 and getattr(feature, "second_axis", None) is None
            target = recipe.feature(feature.of[0])
            if single and len(getattr(target, "at", [0])) == 1 and isinstance(target, Hole | Boss):
                return MeasureCount(feature=target.id)
    return None


def _follows(before: float, after: float, value: float) -> bool:
    """True when a length equals the value and grows with it."""
    return abs(before - value) < CLOSE and abs(after - before - NUDGE) < CLOSE


def _as_size(value: float, layout: Layout, nudged: Layout) -> Measure | None:
    fits = [
        axis
        for axis, before, after in zip("xyz", layout.size, nudged.size, strict=True)
        if _follows(before, after, value)
    ]
    return MeasureSize(axis=fits[0]) if len(fits) == 1 else None  # type: ignore[arg-type]


def _flat_faces(layout: Layout) -> list[tuple[str, Face]]:
    """Faces of bodies that add material. What a cutting body leaves is not certain here."""
    return [
        (name, face)
        for name, face in layout.faces.items()
        if face is not None
        and (face.body in layout.boxes or ".inner_" in name)
        and (".inner_" in name or not _hidden(face, layout))
    ]


def _hidden(face: Face, layout: Layout) -> bool:
    """True when another body covers the whole face, so that nothing is left of it."""
    low = [face.center[i] - face.sizes[i] / 2 for i in range(3)]
    high = [face.center[i] + face.sizes[i] / 2 for i in range(3)]
    return any(
        all(b[0][i] - CLOSE <= low[i] and high[i] <= b[1][i] + CLOSE for i in range(3))
        for name, boxes in layout.boxes.items()
        if name != face.body
        for b in boxes
    )


def _opposite(a: Face, b: Face) -> bool:
    """True when two parallel faces lie over each other at least in part."""
    return all(
        abs(a.center[i] - b.center[i]) < (a.sizes[i] + b.sizes[i]) / 2 - CLOSE
        for i in range(3)
        if i != a.axis
    )


def _as_distance(value: float, layout: Layout, nudged: Layout) -> Measure | None:
    """Two parallel faces of one body, if possible two that lie over each other."""
    pairs = [
        (one, a, two, b)
        for (one, a), (two, b) in combinations(_flat_faces(layout), 2)
        if a.axis == b.axis
    ]

    def order(pair: tuple[str, Face, str, Face]) -> tuple[bool, bool]:
        return pair[1].body != pair[3].body, not _opposite(pair[1], pair[3])

    for one, a, two, b in sorted(pairs, key=order):
        a2, b2 = nudged.faces.get(one), nudged.faces.get(two)
        if a2 is None or b2 is None:
            continue
        before = abs(a.center[a.axis] - b.center[a.axis])
        if _follows(before, abs(a2.center[a.axis] - b2.center[a.axis]), value):
            return MeasureDistance(between=[one, two])
    return None


def _placed(
    recipe: Recipe, layout: Layout, nudged: Layout
) -> Iterator[tuple[Any, list[Vec], list[Vec]]]:
    """Holes, slots, pockets and bosses whose positions have a certain number."""
    for feature in recipe.features:
        spots, moved = layout.positions.get(feature.id), nudged.positions.get(feature.id)
        if not isinstance(feature, Hole | Slot | Pocket | Boss):
            continue
        if not spots or not moved or len(spots) != len(moved):
            continue
        # After a pattern, the numbers are only certain when it repeats a single position.
        if len(feature.at) == 1 or len(spots) == len(feature.at):
            yield feature, spots, moved


def _as_spacing(recipe: Recipe, value: float, layout: Layout, nudged: Layout) -> Measure | None:
    for feature, spots, moved in _placed(recipe, layout, nudged):
        for (i, a), (j, b) in combinations(enumerate(spots), 2):
            if _follows(math.dist(a, b), math.dist(moved[i], moved[j]), value):
                return MeasureSpacing(feature=feature.id, first=i + 1, second=j + 1)
    return None


def find_fit(
    recipe: Recipe, parameter: Parameter, layout: Layout
) -> tuple[Measure, Literal["at_least", "at_most"]] | None:
    """A hole, post or opening that is a little larger or smaller than this size, and follows it."""
    before = recipe.values()
    after = before | {parameter.id: parameter.value + NUDGE}
    for feature in recipe.features:
        if parameter.id not in names_used(feature) or getattr(feature, "operation", "") == "cut":
            continue
        for path, expression in expressions(feature):
            try:
                value, moved = evaluate(expression, before), evaluate(expression, after)
            except FormulaError:
                continue
            gap = value - parameter.value
            if abs(moved - value - NUDGE) > CLOSE or not 0 < abs(gap) <= 3:
                continue
            end = "at_least" if gap > 0 else "at_most"
            opening = isinstance(feature, Hole | Slot | Pocket)
            measure = _by_field(recipe, feature, path, layout)
            if measure and opening == (end == "at_least"):
                return measure, end
    nudged = lay_out(recipe, after)
    for (one, a), (two, b) in combinations(_flat_faces(layout), 2):
        a2, b2 = nudged.faces.get(one), nudged.faces.get(two)
        if a.axis != b.axis or a.body != b.body or a2 is None or b2 is None:
            continue
        gap = abs(a.center[a.axis] - b.center[a.axis]) - parameter.value
        moved = abs(a2.center[a.axis] - b2.center[a.axis]) - parameter.value
        if 0 < gap <= 3 and abs(moved - gap - NUDGE) < CLOSE:
            return MeasureDistance(between=[one, two]), "at_least"
    return None


def _as_edge_distance(
    recipe: Recipe, value: float, layout: Layout, nudged: Layout
) -> Measure | None:
    for feature, spots, moved in _placed(recipe, layout, nudged):
        on = layout.faces.get(feature.on)
        bodies = {on.body, recipe.features[0].id} if on else set()
        for name, face in _flat_faces(layout):
            after = nudged.faces.get(name)
            if on is None or after is None or face.axis == on.axis or face.body not in bodies:
                continue
            for i, spot in enumerate(spots):
                axis = face.axis
                before = abs(spot[axis] - face.center[axis])
                if _follows(before, abs(moved[i][axis] - after.center[axis]), value):
                    return MeasureToFace(feature=feature.id, position=i + 1, face=name)
    return None


def _as_rest(recipe: Recipe, value: float, layout: Layout, nudged: Layout) -> Measure | None:
    """What is left under a blind hole or a pocket, such as the top of a lid."""
    for feature in recipe.features:
        if not isinstance(feature, Hole | Pocket):
            continue
        name = f"{feature.id}.bottom"
        end, after = layout.faces.get(name), nudged.faces.get(name)
        on = layout.faces.get(feature.on)
        if end is None or after is None or on is None:
            continue
        for other, face in _flat_faces(layout):
            moved = nudged.faces.get(other)
            if moved is None or face.axis != end.axis or face.body != on.body:
                continue
            axis = end.axis
            before = abs(face.center[axis] - end.center[axis])
            if _follows(before, abs(moved.center[axis] - after.center[axis]), value):
                return MeasureDistance(between=[name, other])
    return None


# --------------------------------------------------------------------------- sliders

GROUPS: list[tuple[type[BaseModel], str]] = [
    (Hole, "Holes"),
    (Slot, "Openings"),
    (Pocket, "Openings"),
    (Boss, "Posts"),
    (Rib, "Rib"),
    (Fillet, "Edges"),
    (Chamfer, "Edges"),
]


def group_of(recipe: Recipe, parameter: str) -> str:
    for feature in recipe.features:
        if parameter not in names_used(feature):
            continue
        if isinstance(feature, Hole) and feature.for_screw:
            return "Screws"
        if isinstance(feature, LinearPattern | CircularPattern):
            target = recipe.feature(feature.of[0])
            return next((name for kind, name in GROUPS if isinstance(target, kind)), "Size")
        return next((name for kind, name in GROUPS if isinstance(feature, kind)), "Size")
    return "Size"


def step_for(value: float, unit: str) -> float:
    """The largest handy step that the value is a multiple of."""
    if unit == "count":
        return 1.0
    size = abs(value)
    usual = 1.0 if size >= 20 or unit == "deg" else 0.5 if size >= 3 else 0.1
    for step in (1.0, 0.5, 0.1, 0.05, 0.01):
        if step <= usual and abs(value / step - round(value / step)) < 1e-6:
            return step
    return 0.01


def screw_of(recipe: Recipe, parameter: str) -> str | None:
    for feature, path in direct_uses(recipe, parameter):
        if isinstance(feature, Hole) and path == "diameter" and feature.for_screw:
            return feature.for_screw
    return None


def range_for(recipe: Recipe, parameter: Parameter, problems: int) -> tuple[float, float, float]:
    """Minimum, maximum and step. Ends where the layout gets a new problem are moved closer."""
    value, unit = parameter.value, parameter.unit
    step = step_for(value, unit)
    screw = screw_of(recipe, parameter.id)
    if screw:
        low, high = CLEARANCE[screw][0], CLEARANCE[screw][2]
        step = min(step, 0.1)
    elif unit == "count":
        low, high = max(1.0, math.ceil(value / 2)), max(value * 2, 3.0)
    elif unit == "deg":
        low, high = value - max(abs(value) / 2, 15), value + max(abs(value) / 2, 15)
        if value > 0:
            low, high = max(low, 0.0), min(high, 360.0)
    elif value > 0:
        low, high = value / 2, value * 2
    else:
        low, high = value - max(abs(value), 10), value + max(abs(value), 10)
    if unit == "mm":
        low, high = max(low, -2000.0), min(high, 2000.0)
    low, high = min(low, value), max(high, value)

    def works(candidate: float) -> bool:
        values = recipe.values()
        values[parameter.id] = candidate
        return len(lay_out(recipe, values).problems) <= problems

    def reach(end: float) -> float:
        for share in (1.0, 0.75, 0.5, 0.3, 0.15, 0.05):
            steps = math.floor(abs(end - value) * share / step + 1e-6)
            candidate = round(value + math.copysign(steps * step, end - value), 4)
            if works(candidate):
                return candidate
        return value

    return reach(low), reach(high), step


def finish(recipe: Recipe, keep: frozenset[str] = frozenset()) -> Recipe:
    """Fill in measure, group, range and step of every parameter except those in `keep`."""
    layout = lay_out(recipe)
    if not layout.boxes:
        return recipe
    parameters: list[Parameter] = []
    for parameter in recipe.parameters:
        if parameter.id in keep:
            parameters.append(parameter)
            continue
        low, high, step = range_for(recipe, parameter, len(layout.problems))
        parameters.append(
            parameter.model_copy(
                update={
                    "min": low,
                    "max": high,
                    "step": step,
                    "group": group_of(recipe, parameter.id),
                    "measure": find_measure(recipe, parameter, layout),
                }
            )
        )
    data = recipe.model_dump() | {"parameters": [p.model_dump() for p in parameters]}
    return Recipe.model_validate(data)


def is_planar_use(feature: Any) -> bool:
    """True when later features can sit on a face of this feature or round its edges."""
    return isinstance(feature, Block | Cylinder | Profile | Extrude | Revolve | Boss | Hollow)
