"""The sentences that the checks show to the user.

People without engineering knowledge rely on them. They must not promise anything: a part is never
called safe, certified or guaranteed, and what was not checked is always listed.

Owner: engineering-checks.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterator, Sequence
from typing import Any, Literal

from part_whisper.checks.materials import MATERIALS, MaterialData
from part_whisper.contracts import Verdict
from part_whisper.recipe.formula import evaluate
from part_whisper.recipe.schema import LoadRequirement, Material, Parameter, Recipe, SpecialUse

HEADLINES: dict[Verdict, str] = {
    "looks_ok": "Looks OK",
    "borderline": "Borderline",
    "likely_too_weak": "Likely too weak",
    "could_not_check": "Could not check",
    "not_rated": "Not rated",
}

_USES: dict[SpecialUse, str] = {
    "holds_people": "parts that hold people",
    "vehicle": "parts for vehicles",
    "climbing": "climbing equipment",
    "pressure": "parts under pressure",
    "lifting": "lifting equipment",
    "medical": "parts for medical use",
}


def special_use_notice(use: SpecialUse) -> str:
    return (
        f"PartWhisper does not rate {_USES[use]}, because people can get hurt when such a part "
        "breaks. You can still use the model, but its strength was not checked at all. Ask a "
        "qualified engineer before anyone relies on it."
    )


def times(factor: float) -> str:
    """A safety factor with one decimal, rounded down, so that 2.97 never reads as 3.0."""
    return f"{math.floor(factor * 10 + 1e-6) / 10:.1f}"


def not_checked(
    material: Material, buckling_checked: bool = False, loose: bool = False
) -> list[str]:
    """Everything that the strength check leaves out. Always shown.

    `loose` is for a part that only stands on its underside and is not fixed to anything.
    """
    data = MATERIALS[material]
    items = [
        "Wall screws, anchors and the wall itself. The calculation holds the whole marked face, "
        "but screws hold it only at a few points.",
        "Impact, for example when something falls on the part or pulls at it suddenly.",
        "Repeated loads. A part can break after many loads that it holds once.",
    ]
    if data.printed:
        items += [
            f"Heat. {data.label} gets soft from about {data.softens_at:.0f} °C.",
            "Print quality. The strength values are for a solid print (100% infill) with layers "
            "that stick together well.",
            "Slow bending of plastic under a constant load. It goes on for weeks and months.",
        ]
    else:
        items += [
            "Heat.",
            "The quality of the material and of the work on it, such as welding.",
        ]
    if not buckling_checked:
        items.append(
            "Thin walls that suddenly give way to the side when they are pressed together "
            "(buckling)."
        )
    if loose:
        items.append(
            "Tipping over or sliding away. The calculation holds the underside in place, but the "
            "part only stands there."
        )
    return [*items, "The weight of the part itself."]


HELD_WITH_HOLES = (
    "The whole held face counts as fixed here. Loose screws or a wall that gives way are not "
    "covered, and then the real reserve can be much smaller."
)


CREEP_PLA = (
    "PLA slowly gives way under a constant load. This part can bend more and more over weeks and "
    "months, also at room temperature, and may break later. This was not calculated. For a load "
    "that stays on, PETG or ABS in a thicker shape, or metal, is the better choice."
)


def load_text(load: LoadRequirement) -> str:
    """The load that is calculated with, in the same words as the interface uses.

    Never the words of the user: `said` can name another number than the one that was checked.
    """
    if load.mass_kg is not None:
        return f"Holds {_amount(load.mass_kg)} kg"
    return f"Holds {_amount(load.force_n or 0)} newtons"


def shared_load_text(load: LoadRequirement, shares: Sequence[float]) -> str:
    """`shares` is the share of the load that each place carries, largest first."""
    size, unit = (load.force_n, "newtons") if load.mass_kg is None else (load.mass_kg, "kg")
    most = f"{_short((size or 0) * shares[0])} {unit}"
    text = f"The load is shared by {len(shares)} places."
    if shares[-1] > 0.95 * shares[0]:
        return f"{text} Each one carries {most}."
    return f"{text} They carry different amounts, and the largest is {most}."


def _short(value: float) -> str:
    """Three digits, such as 48.9 or 0.123. Larger numbers keep all of their whole digits."""
    return f"{value:.0f}" if value >= 100 else f"{value:.3g}"


def _amount(value: float) -> str:
    """Two decimals at most, but a very small load never reads as 0."""
    return f"{value:.2g}" if value < 0.01 else f"{round(value, 2):.10g}"


def falls_over_text(
    recipe: Recipe,
    *,
    height: float,
    width: float,
    area: float,
    brim: float,
    tall: bool,
    leans: bool,
    brim_is_enough: bool,
) -> str:
    """Why the part could fall over while it is printed, and what helps.

    `width` and `area` belong to the foot, and `brim` is the width of a useful brim.
    """
    foot = f"{length_text(width, recipe)} wide ({_short(area)} mm²)"
    if tall:
        text = (
            f"Printed this way, the part is {length_text(height, recipe)} high, but the area it "
            f"stands on is only {foot}. If the nozzle bumps against its top, the part can come "
            "loose and fall over."
        )
        if leans:
            text += " It also leans out over this area, so its own weight pulls it down."
    else:
        text = (
            f"The part leans out over the area it stands on, which is {foot}. Its own weight pulls "
            "it down, and only the grip on the print bed holds it."
        )
    text += (
        f" Use a brim of about {length_text(brim, recipe)}. That is a thin, wide edge that the "
        "slicer (the program that prepares the print) adds around the foot. You cut it off later."
    )
    if not brim_is_enough:
        text += " For this shape a brim may not be enough, so let supports hold it higher up too."
    return text


def firmer_text(label: str, factors: tuple[float, float] | None) -> str:
    """Another print direction that helps. `factors` are the safety factors there and here."""
    text = f"Or print it {label}. It stands firmly there and needs no supports."
    if factors is None:
        return text
    there, here = map(times, factors)
    return (
        f"{text} Its strength still looks OK there, with {there} instead of {here} times what it "
        "needs."
    )


def length_text(value: float, recipe: Recipe) -> str:
    """A length in the unit that the user works in, for example "4.5 mm" or "0.18 in"."""
    unit, digits = recipe.display_unit, 2
    if unit == "in":
        value, digits = value / 25.4, 3
    if 0 < value < 10**-digits:
        return f"under {10**-digits:g} {unit}"
    text = f"{value:.{digits if value < 10 else 1}f}".rstrip("0").rstrip(".")
    return f"{text} {unit}"


# ------------------------------------------------------------------------------- places

_BODY_FACES = {
    "left": "the left side",
    "right": "the right side",
    "front": "the front",
    "back": "the back",
    "bottom": "the underside",
    "top": "the top",
    "inner_floor": "the floor",
    "inner_wall": "the wall",
    "inner_left": "the left wall",
    "inner_right": "the right wall",
    "floor_front": "the floor",
    "floor_back": "the floor",
    "wall_front": "the wall",
    "wall_back": "the wall",
    "top_left": "the top of the left wall",
    "top_right": "the top of the right wall",
    "inner_bottom": "the floor inside",
    "inner_top": "the ceiling inside",
    "inner_front": "the front wall",
    "inner_back": "the back wall",
}
_FEATURES = {
    "hole": "a hole",
    "slot": "a slot",
    "pocket": "a recess",
    "boss": "a raised pillar",
    "rib": "the rib",
    "fillet": "a rounded edge",
    "chamfer": "a slanted edge",
}


def face_words(recipe: Recipe, name: str) -> str | None:
    """Plain words for a face name such as "rib.slope", or None when there are none."""
    feature_id, _, face = name.partition(".")
    try:
        kind = recipe.feature(feature_id).type
    except KeyError:
        return None
    if kind == "hole" and recipe.feature(feature_id).for_screw:
        return "a screw hole"
    return _FEATURES.get(kind) or _BODY_FACES.get(face)


def place_words(share: Sequence[float]) -> str:
    """Where a point lies in the part. `share` runs from 0 to 1 along X, Y and Z."""
    names = (("on the left", "on the right"), ("at the front", "at the back"))
    words = []
    for value, (low, high) in zip(
        share, (*names, ("near the bottom", "near the top")), strict=True
    ):
        if value < 0.3:
            words.append(low)
        elif value > 0.7:
            words.append(high)
    return ", ".join(words) if words else "in the middle of the part"


def weak_sentence(recipe: Recipe, near: Sequence[str], share: Sequence[float]) -> str:
    """One sentence on where the weakest spot is."""
    words = []
    for name in near:
        text = face_words(recipe, name)
        if text and text not in words:
            words.append(text)
    where = place_words(share)
    if len(words) >= 2:
        return f"The weakest spot is where {words[0]} meets {words[1]}, {where}."
    if words:
        return f"The weakest spot is at {words[0]}, {where}."
    return f"The weakest spot is {where}."


def buckling_sentence(share: Sequence[float]) -> str:
    return (
        f"The weakest spot is a thin wall {place_words(share)}. It gives way to the side (it "
        "buckles) before the material breaks."
    )


# ---------------------------------------------------------------------------- sliders

_NAME = re.compile(r"(?<![a-z0-9_])[a-z_][a-z0-9_]*")
_THICK = re.compile(r"thick|wall|rib|web", re.IGNORECASE)


def names_in(value: Any) -> set[str]:
    """Parameter names in a formula, or in any list of formulas."""
    if isinstance(value, str):
        return set(_NAME.findall(value)) - {"min", "max", "through"}
    if isinstance(value, list):
        return set().union(*(names_in(item) for item in value)) if value else set()
    return set()


def sizes_of(feature: Any) -> Iterator[tuple[str, Any]]:
    for name in ("thickness", "wall", "legs", "size", "diameter", "length", "width", "height"):
        if hasattr(feature, name):
            yield name, getattr(feature, name)
    outline = getattr(feature, "outline", None)
    if outline is not None:
        points = [outline.start]
        for segment in outline.segments:
            points += [segment.to, *([segment.via] if segment.kind == "arc" else [])]
        yield "outline", points


def thickness_parameters(recipe: Recipe, features: Sequence[str] | None = None) -> list[Parameter]:
    """Sliders that set how thick the material is, in the order of the recipe.

    A slider counts when a feature uses it as its thickness or its wall, or when the outline or the
    size of a body uses it and its name or label says "thickness", "wall" or "rib".
    """
    found: set[str] = set()
    for feature in recipe.features:
        if features is not None and feature.id not in features:
            continue
        if feature.type in ("hole", "slot", "pocket"):
            continue
        for field, value in sizes_of(feature):
            names = names_in(value)
            if field in ("thickness", "wall"):
                found |= names
            else:
                found |= {
                    name
                    for name in names
                    if _THICK.search(name) or _THICK.search(recipe.parameter(name).label)
                }
    return [p for p in recipe.parameters if p.id in found and p.unit == "mm"]


def useful_radius(wall_mm: float) -> float:
    """The fillet radius in mm that is worth it: one and a half times as large as the wall is thick.

    docs/ENGINEERING.md has the measurements behind this.
    """
    return max(math.ceil(2 * 1.5 * wall_mm - 1e-6) / 2, 0.5)


def fillet_text(wall_mm: float, recipe: Recipe) -> str:
    return f"a fillet of about {length_text(useful_radius(wall_mm), recipe)} radius"


def suggestion(
    recipe: Recipe,
    near: Sequence[str],
    kind: Literal["inner_corner", "held_edge", "buckling"] | None,
    material: MaterialData,
    passed: bool,
    wall_mm: float,
) -> str:
    """One sentence on what would help at the weakest spot. `wall_mm` is how thick it is there."""
    features = []
    for name in near:
        feature = recipe.feature(name.partition(".")[0])
        # A hole has no thickness of its own, so look at the body it is in.
        features += [feature.id, str(getattr(feature, "on", "")).partition(".")[0]]
    sliders = thickness_parameters(recipe, features or None)
    start = "To make it even stronger, " if passed else "What would help: "
    steps = []
    if sliders:
        steps.append(f"raise “{sliders[0].label}”")
    elif kind != "held_edge":
        steps.append("make the part thicker there")
    radius = useful_radius(wall_mm)
    small = [
        feature
        for feature in (recipe.feature(name) for name in features if name)
        if feature.type == "fillet" and evaluate(feature.radius, recipe.values()) < wall_mm
    ]
    if kind == "inner_corner":
        steps.append(
            f"round the sharp inner corner there with {fillet_text(wall_mm, recipe)} if there is "
            "room for it, because a much smaller one does not help"
        )
    elif small and kind != "buckling":
        steps.append(
            f"make the rounded edge there larger, with a radius of about "
            f"{length_text(radius, recipe)}"
        )
    elif kind == "held_edge":
        steps.append("make the part thicker toward the face where it is held")
    elif kind == "buckling":
        steps.append("give the free edge of this wall a rib")
    elif not passed:
        steps.append("use a stronger material" if material.printed else "shorten the lever arm")
    return start + ", or ".join(steps) + "."
