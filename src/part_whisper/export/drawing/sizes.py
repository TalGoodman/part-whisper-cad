"""The sizes that the drawing shows, all measured on the finished solid.

Every slider gets a row in the table of the sheet. Most of them are also drawn in one of the views.
A slider that could not be measured is never shown as if it were.

Owner: geometry.
"""

# OCP comes without type information, so its names can't be checked.
# pyright: reportAttributeAccessIssue=false

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field
from typing import Literal

import cadquery as cq
from OCP.GeomAbs import GeomAbs_SurfaceType

from part_whisper.export.drawing.pdf import plain
from part_whisper.export.files import one_line
from part_whisper.geometry.describe import DIFFERS, read_sizes
from part_whisper.geometry.kernel import _Surface
from part_whisper.geometry.measure import AXES, HoleAt, Meter, NotFound, Reading, Unclear
from part_whisper.geometry.rows import goal_text, measure_wanted, reading_text
from part_whisper.geometry.units import angle_text, count_text, length_text
from part_whisper.recipe.schema import (
    Hole,
    MeasureDiameter,
    MeasureRadius,
    MeasureSize,
    MeasureSpacing,
    MeasureToFace,
    Parameter,
    Slot,
)

NOT_MEASURED = "*"
"""Behind a value that was set but could not be measured"""


@dataclass(slots=True)
class Wish:
    """One size that should be drawn in a view."""

    text: str
    kind: Literal["linear", "circle", "rounding"]
    value: float
    start: cq.Vector
    end: cq.Vector
    at_centre: tuple[bool, bool] = (False, False)
    """Which of its ends are the centre of something round"""
    circles: list[tuple[cq.Vector, cq.Vector]] = field(default_factory=list)
    """Centre and axis of every circle with this diameter"""
    ends: tuple[cq.Vector, cq.Vector] | None = None
    """Both ends of the axis of a round body, which can also be measured from its side"""
    bends: list[_Surface] = field(default_factory=list)
    """The faces of a rounding or a bevel"""
    outer: bool = False
    """An outer size that is no slider"""


@dataclass(slots=True)
class Row:
    """One row of the table of sizes."""

    label: str
    value: str
    wish: Wish | None = None
    slider: str | None = None


@dataclass(slots=True)
class Sizes:
    rows: list[Row]
    wishes: list[Wish]
    """What should be drawn. Two sliders with the same size in the same place share one."""
    short_names: bool = False
    """True when a label has letters that the sheet can't show, and the short name stands there"""
    not_measured: bool = False
    """True when a row shows a value that was only set"""
    not_found: bool = False
    """True when a row says that the part does not have the size"""
    unclear: bool = False
    """True when a row says that a size that was asked for could not be measured"""


def collect(meter: Meter) -> Sizes:
    """All sliders, the other sizes that were asked for, and the outer size."""
    unit = meter.recipe.display_unit
    readings, missing = read_sizes(meter)
    found = Sizes(rows=[], wishes=[])
    for slider in meter.recipe.parameters:
        label, complete = _label(slider.label, slider.id)
        found.short_names |= not complete
        row = Row(label, _set_value(slider, unit), slider=slider.id)
        found.rows.append(row)
        reading = readings.get(slider.id)
        if reading is not None:
            wanted = row.value
            row.value = reading_text(reading, unit)
            if abs(reading.value - slider.value) > DIFFERS and row.value != wanted:
                row.value += f" (set to {wanted})"
            row.wish = _add(found, _wish(meter, slider.measure, reading))
        elif slider.id in missing and not isinstance(missing[slider.id], Unclear):
            row.value = f"Not found (set to {row.value})"
            found.not_found = True
        else:
            row.value += f" {NOT_MEASURED}"
            found.not_measured = True
    shown = [slider.measure for slider in meter.recipe.parameters]
    for wanted in meter.recipe.requirements.dimensions:
        if wanted.measure in shown:
            continue
        shown.append(wanted.measure)
        label, complete = _label(wanted.label, "size that was asked for")
        found.short_names |= not complete
        try:
            reading = measure_wanted(meter, wanted)
        except NotFound as error:  # the table of the app says why
            unclear = isinstance(error, Unclear)
            found.unclear |= unclear
            found.not_found |= not unclear
            value = (
                f"Not {'measured' if unclear else 'found'} (asked for {goal_text(meter, wanted)})"
            )
            found.rows.append(Row(label, value))
            continue
        if any(row.label == label for row in found.rows):
            label += " (on the part)"  # such as a pipe of 25 mm in a clamp of 25.4 mm
        wish = _add(found, _wish(meter, wanted.measure, reading))
        found.rows.append(Row(label, reading_text(reading, unit), wish))
    _add_outer_size(meter, found)
    return found


def _label(text: str, short: str) -> tuple[str, bool]:
    shown, complete = plain(one_line(text))
    if complete and shown:
        return shown, True
    words = short.replace("_", " ").strip()
    return words[:1].upper() + words[1:], False


def _set_value(slider: Parameter, unit: str) -> str:
    if slider.unit == "mm":
        return length_text(slider.value, unit)
    return angle_text(slider.value) if slider.unit == "deg" else count_text(slider.value)


def number(value: float, unit: str) -> str:
    """A length without its unit, as it stands in a view."""
    return length_text(value, unit).partition(" ")[0]


def _add(found: Sizes, wish: Wish | None) -> Wish | None:
    """Put a size on the list, or return the same one that is already there."""
    if wish is None:
        return None
    ends = {_place(wish.start), _place(wish.end)}
    for other in found.wishes:
        same_line = {_place(other.start), _place(other.end)} == ends
        if other.kind == wish.kind and other.text == wish.text and same_line:
            return other
    found.wishes.append(wish)
    return wish


def _place(point: cq.Vector) -> tuple[float, ...]:
    return tuple(round(value, 3) + 0.0 for value in point.toTuple())


def _wish(meter: Meter, measure: object, reading: Reading) -> Wish | None:
    """How a measured size can be drawn. A count is only a number in the table."""
    text = number(reading.value, meter.recipe.display_unit)
    wish = Wish(text, "linear", reading.value, reading.start, reading.end)
    match measure:
        case MeasureDiameter():
            return _circle(meter, measure, wish)
        case MeasureRadius():
            return _rounding(meter, measure, wish)
        case MeasureSpacing():
            wish.at_centre = (True, True)
        case MeasureToFace():
            wish.at_centre = (True, False)
    return None if reading.kind == "count" or reading.value < 1e-6 else wish


def _circle(meter: Meter, measure: MeasureDiameter, wish: Wish) -> Wish:
    """A diameter. Equal holes are counted together: "2 x Ø4.5"."""
    feature = meter.real(measure.feature)
    middle = (wish.start + wish.end) * 0.5
    wish.kind = "circle"
    holes = meter.holes.get(feature, {})
    kind = meter.recipe.feature(feature).type
    if kind == "hole" or measure.part == "hole":
        for hole in holes.values():
            size = hole.head_diameter or 0 if measure.part == "head" else hole.pieces[0].radius * 2
            if abs(size - wish.value) < 1e-3:
                wish.circles.append((hole.centre, hole.axis))
    else:
        for surface in meter.surfaces:
            names = {name.partition(".")[0] for name in meter.names.get(id(surface), ())}
            if not surface.round or abs(surface.radius * 2 - wish.value) > 1e-3:
                continue
            away = middle - surface.origin
            own = (away - surface.axis * away.dot(surface.axis)).Length < 1e-3
            if feature not in names and not own:
                continue
            ends = [(point - surface.origin).dot(surface.axis) for point in surface.border]
            low, high = (surface.origin + surface.axis * end for end in (min(ends), max(ends)))
            if all((low - centre).cross(axis).Length > 1e-3 for centre, axis in wish.circles):
                wish.circles.append((low, surface.axis))
            if own and surface.outward:
                wish.ends = low, high
    if not wish.circles:
        wish.circles.append((middle, (wish.end - wish.start).normalized()))
    count = len(wish.circles)
    wish.text = f"Ø{wish.text}" if count == 1 else f"{count} x Ø{wish.text}"
    return wish


def _rounding(meter: Meter, measure: MeasureRadius, wish: Wish) -> Wish:
    """A rounded edge ("R3") or a bevel ("1 x 45°")."""
    feature = meter.real(measure.feature)
    wish.kind = "rounding"
    bevel = meter.recipe.feature(feature).type == "chamfer"
    wish.text = f"{wish.text} x 45°" if bevel else f"R{wish.text}"
    for _, surface in meter._pieces(f"{feature}.surface"):
        if bevel or abs(surface.radius - wish.value) < 1e-3:
            wish.bends.append(surface)
    return wish


def bend_spots(surface: _Surface, toward: cq.Vector) -> list[tuple[cq.Vector, cq.Vector]]:
    """Places in the middle of a bend that is seen from its end, with the direction outward."""
    shell = surface.adaptor
    us = shell.FirstUParameter(), shell.LastUParameter()
    vs = shell.FirstVParameter(), shell.LastVParameter()
    middle = (us[0] + us[1]) / 2, (vs[0] + vs[1]) / 2
    places = [middle]
    shape = {
        GeomAbs_SurfaceType.GeomAbs_Torus: shell.Torus,
        GeomAbs_SurfaceType.GeomAbs_Cone: shell.Cone,
    }.get(surface.kind)
    if shape is not None:  # around something round: only where its outline is seen
        across = surface.axis.cross(toward)
        if across.Length < 0.999:
            return []
        frame = shape().Position()
        x, y = cq.Vector(frame.XDirection()), cq.Vector(frame.YDirection())
        places = []
        for way in (across, across * -1):
            angle = math.atan2(way.dot(y), way.dot(x))
            angle += math.ceil((us[0] - angle - 1e-6) / math.tau) * math.tau
            if angle <= us[1] + 1e-6:
                places.append((angle, middle[1]))
    elif not surface.flat:
        places += [(us[0] + (us[1] - us[0]) * share, middle[1]) for share in (0.3, 0.7)]
    spots = [surface.at(u, v) for u, v in places]
    return [(point, normal) for point, normal in spots if abs(normal.dot(toward)) < 0.02]


def _add_outer_size(meter: Meter, found: Sizes) -> None:
    """Width, depth and height, when no slider shows them."""
    unit = meter.recipe.display_unit
    shown = [slider.measure for slider in meter.recipe.parameters]
    for name, axis in AXES.items():
        measure = MeasureSize(axis=name)  # pyright: ignore[reportArgumentType]
        reading = meter.measure(measure)
        if measure in shown or any(_spans(wish, reading, axis) for wish in found.wishes):
            continue
        text = f"({number(reading.value, unit)})"
        wish = Wish(text, "linear", reading.value, reading.start, reading.end, outer=True)
        found.wishes.append(wish)


def _spans(wish: Wish, outer: Reading, axis: cq.Vector) -> bool:
    """Does this size already show the whole width of the part?"""
    if abs(wish.value - outer.value) > 1e-3:
        return False
    if wish.kind == "circle":
        return any(abs(way.dot(axis)) < 1e-3 for _, way in wish.circles)
    if wish.kind == "rounding":
        return False
    ends = sorted((wish.start.dot(axis), wish.end.dot(axis)))
    wanted = sorted((outer.start.dot(axis), outer.end.dot(axis)))
    return all(abs(a - b) < 1e-3 for a, b in zip(ends, wanted, strict=True))


def hole_rings(meter: Meter) -> list[list[cq.Vector]]:
    """Places of holes that are repeated around an axis."""
    rings = []
    for feature in meter.recipe.features:
        if feature.type != "circular_pattern":
            continue
        for name in feature.of:
            places = [hole.centre for hole in meter.holes.get(name, {}).values()]
            if len(places) >= 3:
                rings.append(places)
    return rings


# --------------------------------------------------------------------------- screws


def screw_texts(meter: Meter) -> list[str]:
    """Every kind of screw hole: "2 x 4.5 mm, for M4 screws"."""
    unit = meter.recipe.display_unit
    sizes: dict[str, list[str]] = {}  # the screws for every feature
    for wanted in meter.recipe.requirements.screws:
        for name in wanted.holes:
            sizes.setdefault(meter.real(name), [])
            if wanted.size not in sizes[meter.real(name)]:
                sizes[meter.real(name)].append(wanted.size)
    for feature in meter.recipe.features:
        if isinstance(feature, Hole) and feature.for_screw:
            sizes.setdefault(feature.id, [feature.for_screw])
    found: Counter[tuple[str, str]] = Counter()
    for name, screws in sizes.items():
        end = " and ".join(screws)
        for hole in meter.holes.get(name, {}).values():
            found[_hole_text(hole, unit), end] += 1
        if isinstance(meter.recipe.feature(name), Slot):
            for width in meter.slots(name)[0].values():
                found[f"{length_text(width, unit)} wide slot", end] += 1
    return [
        f"{count} x {text}, for {f'{end} screws' if count > 1 else f'an {end} screw'}"
        for (text, end), count in found.items()
    ]


def _hole_text(hole: HoleAt, unit: str) -> str:
    text = length_text(hole.pieces[0].radius * 2, unit)
    if not hole.through:
        text += f", {length_text(hole.depth, unit)} deep"
    if hole.head_diameter:
        head = length_text(hole.head_diameter, unit)
        text += f", with a {'cone' if hole.cone else 'recess'} of {head} for the head"
    return text
