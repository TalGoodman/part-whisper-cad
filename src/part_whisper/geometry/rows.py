"""The rows of "What you asked for / what you got" that need no strength or print check.

Every row compares a wish with the finished solid. A row is never "met" because the recipe says so.

Owner: geometry.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Literal

import cadquery as cq

from part_whisper.contracts import Measurements, RequirementRow
from part_whisper.geometry import screws
from part_whisper.geometry.measure import HoleAt, Meter, NotFound, Reading, Unclear
from part_whisper.geometry.units import angle_text, count_text, length_text, size_text
from part_whisper.recipe.formula import FormulaError, names_in
from part_whisper.recipe.schema import (
    DimensionRequirement,
    Hole,
    MeasureCount,
    Parameter,
    Recipe,
    ScrewRequirement,
    Slot,
)

Status = Literal["met", "warning", "not_met"]
LOCKED_TOLERANCE = 0.05
"""Largest difference between a size that the user gave and the measured size, in mm"""
_ORDER: tuple[Status, ...] = ("met", "warning", "not_met")


@dataclass(slots=True)
class ScrewPlace:
    """One place in the finished part where a screw goes."""

    centre: cq.Vector
    axis: cq.Vector
    diameter: float
    depth: float
    through: bool
    long: bool = False
    """True for a slot"""
    boss: bool = False
    hole: HoleAt | None = None


@dataclass(slots=True)
class Finding:
    """The worst thing found so far, with the sentence that explains it."""

    status: Status = "met"
    reasons: list[str] = field(default_factory=list)

    def add(self, status: Status, reason: str) -> None:
        if _ORDER.index(status) > _ORDER.index(self.status):
            self.status, self.reasons = status, []
        if status == self.status and reason not in self.reasons:
            self.reasons.append(reason)

    @property
    def detail(self) -> str | None:
        return " ".join(self.reasons) or None


def make_rows(
    meter: Meter, readings: dict[str, Reading], now: Measurements
) -> list[RequirementRow]:
    """All rows in the order of the table."""
    dimension_rows = [
        _dimension_row(meter, number, wanted)
        for number, wanted in enumerate(meter.recipe.requirements.dimensions, 1)
    ]
    rows = [*_locked_rows(meter, readings, dimension_rows), *dimension_rows]
    space = screws.Space(meter.solid)
    for number, wanted in enumerate(meter.recipe.requirements.screws, 1):
        rows += _screw_rows(meter, space, number, wanted)
    limit = meter.recipe.requirements.max_size
    if limit is not None:
        rows.append(_max_size_row(meter, limit, now))
    rows.append(_one_solid_row(now))
    return rows


# --------------------------------------------------------------------------- sizes


def _locked_rows(
    meter: Meter, readings: dict[str, Reading], dimension_rows: list[RequirementRow]
) -> Iterator[RequirementRow]:
    """Sizes that the user gave and that the AI may not change."""
    dimensions = meter.recipe.requirements.dimensions
    covered = [(wanted.measure, wanted.target) for wanted in dimensions]
    for parameter in meter.recipe.parameters:
        if not parameter.locked or (parameter.measure, parameter.value) in covered:
            continue
        if any(
            _stands_for(wanted, row, parameter, meter.recipe)
            for wanted, row in zip(dimensions, dimension_rows, strict=True)
        ):
            continue
        unit = meter.recipe.display_unit
        words = {"mm": length_text(parameter.value, unit), "deg": angle_text(parameter.value)}.get(
            parameter.unit, count_text(parameter.value)
        )
        row = RequirementRow(
            id=f"parameter_{parameter.id}",
            asked=f"{parameter.label}: {words}",
            got="",
            status="could_not_check",
            target=parameter.value,
        )
        if parameter.measure is None:
            row.got = "Not measured"
            row.detail = "PartWhisper can't measure this size on the finished part."
            yield row
            continue
        reading = readings.get(parameter.id)
        if reading is None:
            _explain(row, _why_not(meter, parameter.measure))
            yield row
            continue
        row.got = reading_text(reading, unit)
        row.measured = round(reading.value, 4)
        met = abs(reading.value - parameter.value) <= LOCKED_TOLERANCE
        row.status = "met" if met else "not_met"
        if not met:
            row.detail = f"The finished part differs by {_gap(reading, parameter.value, unit)}."
        yield row


def _stands_for(
    wanted: DimensionRequirement, row: RequirementRow, parameter: Parameter, recipe: Recipe
) -> bool:
    """The size of a thing that the part must fit, such as a stick of 22 mm in a hole of 22.4 mm.

    It can't be measured on the part. Its row is left out only when another row has it as its goal,
    measures a feature that is made from it, and finds almost this size.
    """
    if (
        parameter.measure is not None
        or parameter.id not in wanted.goals()
        or row.measured is None
        or abs(row.measured - parameter.value) > max(1, 0.05 * parameter.value)
    ):
        return False
    measure = wanted.measure
    features = {face.split(".")[0] for face in getattr(measure, "between", [])}
    features.add(getattr(measure, "feature", ""))
    return any(
        parameter.id in _names(feature.model_dump(exclude={"id", "type", "on"}))
        for feature in recipe.features
        if feature.id in features
    )


def _names(value: object) -> set[str]:
    """Names of parameters in all formulas of a feature."""
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, list | tuple):
        return set().union(*map(_names, value))
    try:
        return names_in(value) if isinstance(value, str) else set()
    except FormulaError:
        return set()


def _dimension_row(meter: Meter, number: int, wanted: DimensionRequirement) -> RequirementRow:
    unit = meter.recipe.display_unit
    target, at_least, at_most = _goals(meter, wanted)
    row = RequirementRow(
        id=f"dimension_{number}",
        asked=f"{wanted.label}: {goal_text(meter, wanted)}",
        got="Not found",
        status="not_met",
        target=next(value for value in (target, at_least, at_most) if value is not None),
    )
    said = f"You said “{wanted.said}”." if wanted.said else None
    try:
        reading = measure_wanted(meter, wanted)
    except NotFound as error:
        _explain(row, error)
        row.detail = _sentences(said, row.detail)
        return row
    value = reading.value
    row.got, row.measured = reading_text(reading, unit), round(value, 4)
    gap = None
    if target is not None and abs(value - target) > wanted.tolerance:
        gap = f"The finished part differs by {_gap(reading, target, unit)}."
    elif at_least is not None and value < at_least - 1e-3:
        gap = f"That is {_gap(reading, at_least, unit)} too little."
    elif at_most is not None and value > at_most + 1e-3:
        gap = f"That is {_gap(reading, at_most, unit)} too much."
    row.status = "not_met" if gap else "met"
    row.detail = _sentences(said, gap)
    return row


def _goals(
    meter: Meter, wanted: DimensionRequirement
) -> tuple[float | None, float | None, float | None]:
    """Target, smallest and largest value. A goal can follow a slider."""
    target, at_least, at_most = (
        meter.recipe.parameter(goal).value if isinstance(goal, str) else goal
        for goal in wanted.goals()
    )
    return target, at_least, at_most


def goal_text(meter: Meter, wanted: DimensionRequirement) -> str:
    """What was asked for: "8 mm" or "at least 8 mm, at most 10 mm"."""
    words = [
        f"{before}{count_text(goal)}"
        if isinstance(wanted.measure, MeasureCount)
        else f"{before}{length_text(goal, meter.recipe.display_unit)}"
        for before, goal in zip(("", "at least ", "at most "), _goals(meter, wanted), strict=True)
        if goal is not None
    ]
    return ", ".join(words)


def measure_wanted(meter: Meter, wanted: DimensionRequirement) -> Reading:
    """The size on the finished part. When copies differ, the worst one counts."""
    target, at_least, at_most = _goals(meter, wanted)
    return meter.measure(
        wanted.measure, target if target is not None else _nearest_goal(at_least, at_most)
    )


def _nearest_goal(at_least: float | None, at_most: float | None) -> float:
    """When copies differ, the one farthest from this value is the worst one."""
    if at_least is not None and at_most is not None:
        return (at_least + at_most) / 2
    # The smallest copy matters for "at least", the largest one for "at most".
    return 1e6 if at_least is not None else -1e6


def reading_text(reading: Reading, unit: str) -> str:
    if reading.kind == "count":
        return count_text(reading.value)
    return length_text(reading.value, unit)


def _gap(reading: Reading, goal: float, unit: str) -> str:
    gap = abs(reading.value - goal)
    return count_text(gap) if reading.kind == "count" else length_text(gap, unit)


def _why_not(meter: Meter, measure: object) -> NotFound:
    try:
        meter.measure(measure)
    except NotFound as error:
        return error
    return NotFound("This size could not be measured.")


def _explain(row: RequirementRow, error: NotFound) -> None:
    """Fill a row for a size without a number."""
    row.got, row.status = "Not found", "not_met"
    if isinstance(error, Unclear):
        row.got, row.status = "Not measured", "could_not_check"
    row.detail = str(error)


def _sentences(*parts: str | None) -> str | None:
    return " ".join(part for part in parts if part) or None


def _max_size_row(meter: Meter, limit: list[float], now: Measurements) -> RequirementRow:
    unit = meter.recipe.display_unit
    fits = all(size <= most + 1e-3 for size, most in zip(now.size, limit, strict=True))
    turned = all(
        size <= most + 1e-3 for size, most in zip(sorted(now.size), sorted(limit), strict=True)
    )
    too_large = [
        f"{length_text(size - most, unit)} too {word}"
        for size, most, word in zip(now.size, limit, ("wide", "deep", "high"), strict=True)
        if size > most + 1e-3
    ]
    detail = None
    if not fits:
        detail = f"It is {' and '.join(too_large)}."
        if turned:
            detail += " It only fits when you turn it."
    return RequirementRow(
        id="max_size",
        asked=f"Not larger than {size_text(limit, unit)}",
        got=size_text(now.size, unit),
        status="met" if fits else "warning" if turned else "not_met",
        detail=detail,
    )


def _one_solid_row(now: Measurements) -> RequirementRow:
    good = now.solid_count == 1 and now.valid and now.watertight
    pieces = "1 piece" if now.solid_count == 1 else f"{now.solid_count} pieces"
    return RequirementRow(
        id="one_solid",
        asked="One solid part without gaps",
        got=f"{pieces}, closed" if now.valid and now.watertight else f"{pieces}, not closed",
        status="met" if good else "not_met",
        detail=None if good else "The part can't be made like this. Change a size and try again.",
        target=1,
        measured=now.solid_count,
    )


# --------------------------------------------------------------------------- screws


def _places(meter: Meter, features: list[str]) -> list[ScrewPlace]:
    """Where the screws go, found in the finished part."""
    places = []
    for name in dict.fromkeys(meter.real(feature) for feature in features):
        feature = meter.recipe.feature(name)
        for hole in meter.holes.get(name, {}).values():
            places.append(
                ScrewPlace(
                    centre=hole.centre,
                    axis=hole.axis,
                    diameter=hole.pieces[0].radius * 2,
                    depth=hole.depth,
                    through=hole.through,
                    boss=not isinstance(feature, Hole),
                    hole=hole,
                )
            )
        if isinstance(feature, Slot):
            widths, depths = meter.slots(name)
            for number, spot in meter.spots(name).items():
                if number in widths:
                    depth = depths.get(number, 0.0)
                    places.append(
                        ScrewPlace(
                            centre=spot.centre,
                            axis=spot.axis,
                            diameter=widths[number],
                            depth=depth,
                            through=meter.is_through(spot.centre, spot.axis, depth),
                            long=True,
                        )
                    )
    return places


def _screw_rows(
    meter: Meter, space: screws.Space, number: int, wanted: ScrewRequirement
) -> list[RequirementRow]:
    places = _places(meter, wanted.holes)
    unit = meter.recipe.display_unit
    size = wanted.size
    fits = Finding()
    good = 0
    for place in places:
        status, reason = _fit(place, size, unit)
        good += status != "not_met"
        if reason:
            fits.add(status, reason)
    if len(places) < wanted.count:
        missing = wanted.count - len(places)
        fits.add(
            "not_met",
            f"{missing} {'hole is' if missing == 1 else 'holes are'} missing in the finished part.",
        )
    elif len(places) > wanted.count:
        fits.add("warning", f"There are more holes than the {wanted.count} you asked for.")
    for place in places:
        if place.hole is not None and place.hole.open_side:
            fits.add("warning", "A hole breaks through the side of the part.")
    plural = "screw" if wanted.count == 1 else "screws"
    asked = f"Holes for {wanted.count} {size} {plural}"
    if wanted.count == 1:
        asked = f"A hole for 1 {size} screw"
    rows = [
        RequirementRow(
            id=f"screws_{number}",
            asked=asked,
            got=_found_holes(places, unit),
            status=fits.status,
            detail=fits.detail or f"{size} screws fit.",
            target=wanted.count,
            measured=good,
        )
    ]
    if places:
        rows.append(_room_row(meter, space, number, size, places))
    return rows


def _found_holes(places: list[ScrewPlace], unit: str) -> str:
    """ "2 holes of 4.5 mm" """
    if not places:
        return "No hole found"
    sizes: dict[str, int] = {}
    for place in places:
        text = length_text(place.diameter, unit)
        sizes[text] = sizes.get(text, 0) + 1
    return ", ".join(
        f"{count} {'hole' if count == 1 else 'holes'} of {text}" for text, count in sizes.items()
    )


def _fit(place: ScrewPlace, size: str, unit: str) -> tuple[Status, str | None]:
    """Does the screw fit into this hole?"""
    thread = screws.THREAD[size]
    fine, medium, coarse = screws.CLEARANCE[size]
    diameter = place.diameter
    text = length_text(diameter, unit)
    if not place.through and diameter < thread:
        # The screw does not go through. It has to hold in this hole.
        low, high = (share * thread for share in screws.PILOT)
        if diameter < low - 1e-3:
            return "warning", (
                f"{text} is narrow for the thread of an {size} screw. The part can crack. "
                f"{length_text(low, unit)} to {length_text(high, unit)} is better."
            )
        if diameter > high + 1e-3:
            return "warning", f"{text} is wide for an {size} screw that has to hold in the part."
        return "met", f"An {size} screw cuts its thread into the hole."
    if diameter < thread - 1e-3:
        return "not_met", (
            f"An {size} screw does not go through {text}. It needs {length_text(medium, unit)}."
        )
    if not place.through and not place.long:
        return "warning", (
            f"The hole ends inside the part and is too wide for the thread of an {size} screw. "
            "It only holds with an insert or a nut."
        )
    if diameter < fine - 1e-3:
        return "warning", f"{text} is tight for an {size} screw. {length_text(medium, unit)} fits."
    if diameter >= screws.PAN_HEAD[size].holds_over - 0.5:
        return "not_met", f"The head of an {size} screw falls through {text}."
    if diameter > coarse + 1e-3:
        return "warning", f"{text} is wide for an {size} screw. {length_text(medium, unit)} fits."
    return "met", None


def _room_row(
    meter: Meter, space: screws.Space, number: int, size: str, places: list[ScrewPlace]
) -> RequirementRow:
    """Can the screws be put in and turned?"""
    found = Finding()
    good = 0
    for place in places:
        checks = [_room(space, place, size, side) for side in _sides(meter, place)]
        best = min(checks, key=lambda item: _ORDER.index(item[0]))
        good += best[0] == "met"
        status, reason = best
        if reason:
            found.add(status, reason)
    got = {
        "met": "Enough room",
        "warning": "Tight",
        "not_met": "Not enough room",
    }[found.status]
    if 0 < good < len(places):
        got = f"Enough room at {good} of {len(places)} holes"
    return RequirementRow(
        id=f"screw_room_{number}",
        asked=f"Room for the heads of the {size} screws and a screwdriver",
        got=got,
        status=found.status,
        detail=found.detail,
        target=len(places),
        measured=good,
    )


@dataclass(slots=True)
class Side:
    """One end of a hole, seen from outside."""

    point: cq.Vector
    outward: cq.Vector
    entry: bool
    against: bool
    """True when this end lies on the face where the part is fixed"""


def _sides(meter: Meter, place: ScrewPlace) -> list[Side]:
    """The ends from which a screw can come."""
    fixed = [
        surface
        for name in meter.recipe.faces.fixed
        for surface in meter.plan.find(name)
        if surface.flat
    ]

    def side(point: cq.Vector, outward: cq.Vector, entry: bool) -> Side:
        against = any(
            surface.normal.dot(outward) > 0.99
            and abs(surface.normal.dot(point) - surface.data[3]) < 0.01
            for surface in fixed
        )
        return Side(point, outward, entry, against)

    entry = side(place.centre, place.axis * -1, True)
    if not place.through or (place.hole is not None and place.hole.head_diameter):
        return [entry]
    both = [entry, side(place.centre + place.axis * place.depth, place.axis, False)]
    return [one for one in both if not one.against] or both


def _room(
    space: screws.Space, place: ScrewPlace, size: str, side: Side
) -> tuple[Status, str | None]:
    width, length = screws.driver_for(size)
    if side.against and not place.through:
        return "met", "The screw comes through the object that the part is fixed to."
    if side.against and place.hole is not None and place.hole.head_diameter:
        return "not_met", "The recess for the screw head lies against the wall."
    point, height, head_status = side.point, 0.0, None
    middle = place.diameter / 2

    def ring(head: float) -> float:
        """The head has to lie on material up to here. A narrow border may hang over."""
        return middle + 0.6 * (head / 2 - middle)

    hole = place.hole
    if hole is not None and hole.head_diameter and hole.cone:
        needed = screws.COUNTERSUNK_HEAD[size]
        if hole.head_diameter < needed - 0.05:
            head_status = f"The recess is too small, so the head of an {size} screw sticks out."
    elif hole is not None and hole.head_diameter:
        head = screws.CAP_HEAD[size]
        if hole.head_diameter < head.diameter:
            return "not_met", f"The head of an {size} screw does not fit into its recess."
        point, height = point + place.axis * hole.recess, head.height
        if space.support(point, side.outward, ring(head.diameter)) < 1:
            head_status = "A screw head hangs over an edge."
    else:
        head = screws.PAN_HEAD[size]
        height = head.height
        if not space.is_free(point, side.outward, head.diameter / 2, 0.02, height):
            return "not_met", "There is no room for a screw head."
        # Something else can lie between the part and the head of a screw that ends inside it.
        needed = 0.0 if not place.through or place.boss else 0.5 if place.long else 1.0
        if space.support(point, side.outward, ring(head.diameter)) < needed:
            head_status = "A screw head hangs over an edge."
    if not space.is_free(point, side.outward, width / 2, height + 0.02, height + length):
        return "warning", (
            "The part is in the way of a straight screwdriver. Use a short or an angled one."
        )
    return ("warning", head_status) if head_status else ("met", None)
