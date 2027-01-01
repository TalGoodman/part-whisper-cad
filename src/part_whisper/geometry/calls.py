"""Translates the features of a recipe into calls of the kernel.

The builder turns a call into numbers and runs it. The script export writes the same call as Python
text. Both come from this one translation, so they can't drift apart.

Owner: geometry.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from part_whisper.recipe.schema import (
    ArcTo,
    Block,
    Boss,
    Chamfer,
    CircularPattern,
    Cylinder,
    EdgesAlong,
    EdgesAround,
    EdgesBetween,
    Extrude,
    Fillet,
    Hole,
    Hollow,
    LinearPattern,
    Mirror,
    Outline,
    Pocket,
    Profile,
    Recipe,
    Revolve,
    Rib,
    Slot,
)


@dataclass(frozen=True, slots=True)
class Formula:
    """A number or formula of the recipe that still has to be calculated or written out."""

    expression: float | str


@dataclass(frozen=True, slots=True)
class Call:
    """One method of `kernel.Part` with its arguments."""

    method: str
    feature: str
    arguments: dict[str, Any]
    """Lists, tuples, plain text and `Formula`"""


def _all(values: list[Any]) -> tuple[Formula, ...]:
    return tuple(Formula(value) for value in values)


def _places(places: list[Any]) -> list[tuple[Formula, ...]]:
    return [_all(place) for place in places]


def _depth(depth: float | str) -> Formula | str:
    return "through" if depth == "through" else Formula(depth)


def _maybe(value: float | str | None) -> Formula | None:
    return None if value is None else Formula(value)


def _outline(outline: Outline) -> dict[str, Any]:
    segments: list[tuple[Any, ...]] = [
        ("arc", _all(segment.via), _all(segment.to))
        if isinstance(segment, ArcTo)
        else ("line", _all(segment.to))
        for segment in outline.segments
    ]
    return {"start": _all(outline.start), "segments": segments}


def _edges(choices: list[Any]) -> list[tuple[str, ...]]:
    found: list[tuple[str, ...]] = []
    for choice in choices:
        match choice:
            case EdgesBetween():
                found.append(("between", *choice.faces))
            case EdgesAround():
                found.append(("around", choice.face))
            case EdgesAlong():
                found.append(("along", choice.feature, choice.axis))
    return found


def call_for(feature: Any) -> Call:
    """The kernel call of one feature."""
    f = feature
    arguments: dict[str, Any]
    match f:
        case Block():
            arguments = {"size": _all(f.size), "at": _all(f.at), "operation": f.operation}
        case Cylinder():
            arguments = {"diameter": Formula(f.diameter), "length": Formula(f.length)}
            arguments |= {"axis": f.axis, "at": _all(f.at), "operation": f.operation}
        case Profile():
            arguments = {"shape": f.shape, "width": Formula(f.width), "depth": Formula(f.depth)}
            arguments |= {"height": Formula(f.height), "thickness": Formula(f.thickness)}
            arguments |= {"at": _all(f.at)}
        case Extrude():
            arguments = {"plane": f.plane, **_outline(f.outline), "length": Formula(f.length)}
            arguments |= {"offset": Formula(f.offset), "operation": f.operation}
        case Revolve():
            arguments = {"axis": f.axis, **_outline(f.outline), "angle": Formula(f.angle)}
            arguments |= {"operation": f.operation}
        case Hole():
            arguments = {"on": f.on, "at": _places(f.at), "diameter": Formula(f.diameter)}
            arguments |= {"depth": _depth(f.depth)}
            if f.style != "plain":
                arguments |= {"style": f.style, "head_diameter": _maybe(f.head_diameter)}
                arguments |= {"head_depth": _maybe(f.head_depth)}
            if f.style == "countersunk":
                arguments |= {"head_angle": Formula(f.head_angle)}
        case Slot():
            arguments = {"on": f.on, "at": _places(f.at), "length": Formula(f.length)}
            arguments |= {"width": Formula(f.width), "angle": Formula(f.angle)}
            arguments |= {"depth": _depth(f.depth)}
        case Pocket():
            arguments = {"on": f.on, "at": _places(f.at), "size": _all(f.size)}
            arguments |= {"depth": _depth(f.depth), "corner_radius": Formula(f.corner_radius)}
        case Boss():
            arguments = {"on": f.on, "at": _places(f.at), "diameter": Formula(f.diameter)}
            arguments |= {"height": Formula(f.height), "hole_diameter": _maybe(f.hole_diameter)}
            arguments |= {"hole_depth": _maybe(f.hole_depth)}
        case Rib():
            arguments = {"between": tuple(f.between), "legs": _all(f.legs)}
            arguments |= {"thickness": Formula(f.thickness), "offset": Formula(f.offset)}
        case Fillet():
            arguments = {"edges": _edges(f.edges), "radius": Formula(f.radius)}
        case Chamfer():
            arguments = {"edges": _edges(f.edges), "size": Formula(f.size)}
        case Hollow():
            arguments = {"wall": Formula(f.wall), "open": list(f.open)}
        case LinearPattern():
            arguments = {"of": list(f.of), "axis": f.axis, "count": Formula(f.count)}
            arguments |= {"spacing": Formula(f.spacing)}
            if f.second_axis is not None:
                arguments |= {"second_axis": f.second_axis}
                arguments |= {"second_count": Formula(f.second_count)}
                arguments |= {"second_spacing": Formula(f.second_spacing)}
        case CircularPattern():
            arguments = {"of": list(f.of), "axis": f.axis, "center": _all(f.center)}
            arguments |= {"count": Formula(f.count), "angle": Formula(f.angle)}
        case Mirror():
            arguments = {"of": list(f.of), "plane": f.plane, "offset": Formula(f.offset)}
        case _:
            raise TypeError(f"unknown feature {type(f).__name__}")
    return Call(f.type, f.id, arguments)


def calls_for(recipe: Recipe) -> list[Call]:
    return [call_for(feature) for feature in recipe.features]


def fill(value: Any, calculate: Callable[[float | str], Any]) -> Any:
    """The arguments with every formula replaced by the result of `calculate`."""
    if isinstance(value, Formula):
        return calculate(value.expression)
    if isinstance(value, tuple):
        return tuple(fill(item, calculate) for item in value)
    if isinstance(value, list):
        return [fill(item, calculate) for item in value]
    if isinstance(value, dict):
        return {key: fill(item, calculate) for key, item in value.items()}
    return value
