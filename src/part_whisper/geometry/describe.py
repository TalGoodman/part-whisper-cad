"""Measures a finished part and puts the results together for the app.

Owner: geometry.
"""

from __future__ import annotations

from importlib import import_module

from part_whisper.built_part import BuiltPart
from part_whisper.contracts import (
    BuildResult,
    DimensionLine,
    Measurements,
    Problem,
)
from part_whisper.geometry.areas import SeparatedPart
from part_whisper.geometry.measure import Meter, NotFound, Reading, rounded, vec
from part_whisper.geometry.mesh import surface_mesh
from part_whisper.geometry.rows import make_rows, reading_text
from part_whisper.geometry.units import count_text, length_text

DIFFERS = 0.01
"""A slider and the finished part may differ by this much in mm before the user is told"""


def describe(part: BuiltPart) -> BuildResult:
    """Everything the app shows about a part. All numbers come from the finished solid."""
    if isinstance(part, SeparatedPart) and part.whole is not None:
        part = part.whole
    mesh, watertight = surface_mesh(part)
    meter = Meter(part)
    readings, missing = _read_parameters(meter)
    measurements = _measurements(meter, readings, watertight)
    return BuildResult(
        recipe_hash=part.recipe_hash,
        ok=True,
        problems=[*part.problems, *_problems(part, meter, readings, missing)],
        measurements=measurements,
        mesh=mesh,
        dimensions=_dimension_lines(meter, readings),
        rows=make_rows(meter, readings, measurements),
        weight_g=_weight(part, measurements.volume_mm3),
    )


def _read_parameters(meter: Meter) -> tuple[dict[str, Reading], dict[str, str]]:
    """The measured size behind every slider, and why some are missing."""
    readings, missing = {}, {}
    for parameter in meter.recipe.parameters:
        if parameter.measure is None:
            continue
        try:
            readings[parameter.id] = meter.measure(parameter.measure, parameter.value)
        except NotFound as error:
            missing[parameter.id] = str(error)
    return readings, missing


def _measurements(meter: Meter, readings: dict[str, Reading], watertight: bool) -> Measurements:
    solid = meter.solid
    size = meter.high - meter.low
    return Measurements(
        size=vec(size),
        volume_mm3=rounded(solid.Volume()),
        area_mm2=rounded(solid.Area()),
        center_of_mass=vec(solid.Center()),
        solid_count=len(solid.Solids()),
        valid=solid.isValid(),
        watertight=watertight,
        holes=meter.measured_holes(),
        parameters={name: rounded(reading.value) for name, reading in readings.items()},
    )


def _dimension_lines(meter: Meter, readings: dict[str, Reading]) -> list[DimensionLine]:
    lines = [
        _line(parameter.id, parameter.label, readings[parameter.id])
        for parameter in meter.recipe.parameters
        if parameter.id in readings
    ]
    shown = [parameter.measure for parameter in meter.recipe.parameters]
    for wanted in meter.recipe.requirements.dimensions:
        if wanted.measure not in shown:
            shown.append(wanted.measure)
            try:
                lines.append(_line(None, wanted.label, meter.measure(wanted.measure)))
            except NotFound:
                continue  # the table already says that it is missing
    return lines


def _line(parameter: str | None, label: str, reading: Reading) -> DimensionLine:
    return DimensionLine(
        parameter=parameter,
        label=label,
        kind=reading.kind,
        start=vec(reading.start),
        end=vec(reading.end),
        offset_direction=vec(reading.away),
        measured=rounded(reading.value),
        faces=reading.faces,
    )


def _problems(
    part: BuiltPart, meter: Meter, readings: dict[str, Reading], missing: dict[str, str]
) -> list[Problem]:
    """What does not fit between the recipe and the finished part."""
    unit = part.recipe.display_unit
    told = {problem.parameter for problem in part.problems if problem.parameter}
    gone = {problem.feature for problem in part.problems if problem.feature}
    problems = []
    for feature in part.recipe.features:
        if feature.id in gone or feature.type not in {"hole", "slot", "pocket", "boss"}:
            continue
        name = feature.id.replace("_", " ")
        found, wanted = len(meter.spots(feature.id)), meter.wanted(feature.id)
        if found < wanted:
            count = f"{found} of {wanted}" if found else "none"
            problems.append(
                Problem(
                    level="warning",
                    code="missing_copies",
                    message=f"The finished part has {count} of “{name}”."
                    if found
                    else f"“{name}” is not in the finished part.",
                    feature=feature.id,
                )
            )
        broken = [n + 1 for n, hole in meter.holes.get(feature.id, {}).items() if hole.open_side]
        if broken:
            problems.append(
                Problem(
                    level="warning",
                    code="open_hole",
                    message=f"“{name}” breaks through the side of the part.",
                    feature=feature.id,
                )
            )
    for parameter in part.recipe.parameters:
        if parameter.id in told:
            continue
        if parameter.id in missing:
            text = f"“{parameter.label}” can't be measured. {missing[parameter.id]}"
            problems.append(
                Problem(level="warning", code="not_measured", message=text, parameter=parameter.id)
            )
        elif parameter.id in readings:
            reading = readings[parameter.id]
            if abs(reading.value - parameter.value) <= DIFFERS:
                continue
            wanted_text = (
                count_text(parameter.value)
                if reading.kind == "count"
                else length_text(parameter.value, unit)
            )
            problems.append(
                Problem(
                    level="warning",
                    code="size_differs",
                    message=f"“{parameter.label}” is set to {wanted_text}, but the finished part "
                    f"has {reading_text(reading, unit)}.",
                    parameter=parameter.id,
                )
            )
    return problems


def _weight(part: BuiltPart, volume: float) -> float | None:
    """The weight comes from the material table of the checks, when they are installed."""
    try:
        weight_g = import_module("part_whisper.checks").weight_g
    except (ImportError, AttributeError):
        return None
    return float(weight_g(volume, part.recipe.requirements.material))
