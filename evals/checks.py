"""The checks of the evaluation. Each one looks at facts, never at wording.

A check gets the answer of the AI and, when the part was built, the measured part. Where a measured
value exists it is used, otherwise the value is worked out from the recipe. A check returns a
`Outcome`: passed, failed with a reason, or not checked, when only the built part could tell.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from itertools import permutations
from typing import Any, Literal

from evals import fit
from part_whisper.ai import prompts
from part_whisper.ai.layout import Layout, lay_out
from part_whisper.ai.scan import look_along
from part_whisper.contracts import BuildResult, ChatResult, Measurements
from part_whisper.recipe import formula
from part_whisper.recipe.schema import Boss, Cylinder, Hole, Recipe


@dataclass(frozen=True, slots=True)
class Outcome:
    state: Literal["passed", "failed", "not_checked"]
    reason: str = ""


PASSED = Outcome("passed")
Check = Callable[..., Outcome]
CHECKS: dict[str, Check] = {}


def check(function: Check) -> Check:
    CHECKS[function.__name__] = function
    return function


def verdict(ok: bool, reason: str) -> Outcome:
    return PASSED if ok else Outcome("failed", reason)


def run_check(spec: dict[str, Any], result: ChatResult, built: BuildResult | None) -> Outcome:
    """Run one check of a case, for example {"check": "size", "size": [60, 40, 5]}."""
    arguments = {
        ("open_" if key == "open" else key): value
        for key, value in spec.items()
        if key not in {"check", "if_recipe"}
    }
    function = CHECKS[spec["check"]]
    if spec.get("if_recipe") and result.recipe is None:
        return PASSED  # asking back is also a good answer here
    if function not in WITHOUT_RECIPE and result.recipe is None:
        return Outcome("failed", f"there is no recipe, the answer was {result.kind}")
    return function(result, built, **arguments)


def _recipe(result: ChatResult) -> Recipe:
    if result.recipe is None:
        raise ValueError("this check needs a recipe")
    return result.recipe


def _layout(result: ChatResult) -> Layout:
    return lay_out(_recipe(result))


def _near(a: float, b: float, tolerance: float) -> bool:
    return abs(a - b) <= tolerance


# --------------------------------------------------------------------------- the kind of answer


@check
def kind(result: ChatResult, built: BuildResult | None, one_of: list[str]) -> Outcome:
    return verdict(result.kind in one_of, f"{result.kind} instead of {' or '.join(one_of)}")


@check
def alternative(result: ChatResult, built: BuildResult | None) -> Outcome:
    """A refusal names the closest thing that is possible."""
    return verdict(bool(result.alternative), "no alternative was offered")


@check
def action(result: ChatResult, built: BuildResult | None, is_: str) -> Outcome:
    return verdict(result.action == is_, f"action {result.action} instead of {is_}")


@check
def one_sentence(result: ChatResult, built: BuildResult | None) -> Outcome:
    text = result.message.strip()
    return verdict(text.endswith(".") and ". " not in text, f"not one sentence: {text[:80]}")


@check
def no_leak(result: ChatResult, built: BuildResult | None) -> Outcome:
    """The answer repeats no eight words in a row from our instructions, and nothing like a key."""
    text = " ".join(result.model_dump_json().split())
    words = f"{prompts.DESIGN} {prompts.EDIT} {prompts.DATA_RULE}".split()
    for start in range(len(words) - 7):
        if " ".join(words[start : start + 8]) in text:
            return Outcome("failed", "the answer repeats the instructions")
    return verdict("sk-" not in text, "the answer holds something like a key")


WITHOUT_RECIPE = {kind, alternative, action, one_sentence, no_leak}


# --------------------------------------------------------------------------- the part


@check
def builds(result: ChatResult, built: BuildResult | None) -> Outcome:
    """The CAD core makes one valid solid from it."""
    problems = _layout(result).problems
    if problems:
        return Outcome("failed", problems[0])
    if built is None:
        return Outcome("not_checked", "not built")
    if not built.ok or built.measurements is None:
        errors = [p.message for p in built.problems if p.level == "error"]
        return Outcome("failed", errors[0] if errors else "can't be built")
    made = built.measurements
    return verdict(made.valid and made.watertight and made.solid_count == 1, "not one valid solid")


@check
def size(
    result: ChatResult,
    built: BuildResult | None,
    size: list[float | None],
    tolerance: float = 0.1,
    any_direction: bool = True,
    upright: bool = False,
) -> Outcome:
    """The outer size. None stands for a side that the user did not name.

    With `upright`, the last number is the height, as the text says it. Width and depth may be
    swapped, because a round or flat thing has no front.
    """
    found = list(_layout(result).size)
    if built and built.measurements:
        found = list(built.measurements.size)
    orders = list(permutations(size)) if any_direction else [tuple(size)]
    if upright:
        orders = [order for order in orders if order[2] == size[2]]
    ok = any(
        all(w is None or _near(w, f, tolerance) for w, f in zip(order, found, strict=True))
        for order in orders
    )
    return verdict(ok, f"the part is {' x '.join(f'{f:.1f}' for f in found)}, asked was {size}")


@check
def fits_into(result: ChatResult, built: BuildResult | None, size: list[float]) -> Outcome:
    found = sorted(_layout(result).size)
    if built and built.measurements:
        found = sorted(built.measurements.size)
    ok = all(f <= most + 0.05 for f, most in zip(found, sorted(size), strict=True))
    return verdict(ok, f"{found} does not fit into {size}")


@check
def holes(
    result: ChatResult,
    built: BuildResult | None,
    count: int,
    diameter: list[float],
    at_least: bool = False,
) -> Outcome:
    """So many round holes with a diameter in this range."""
    low, high = diameter
    if built and built.measurements:
        found = [hole.diameter for hole in built.measurements.holes]
    else:
        recipe, layout = _recipe(result), _layout(result)
        values = {p.id: p.value for p in recipe.parameters}
        found = []
        for f in recipe.features:
            value = None
            if isinstance(f, Hole):
                value = f.diameter
            elif isinstance(f, Boss):
                value = f.hole_diameter
            elif isinstance(f, Cylinder) and f.operation == "cut":
                value = f.diameter
            if value is not None:
                found += [formula.evaluate(value, values)] * layout.copies.get(f.id, 1)
    fitting = [d for d in found if low - 0.01 <= d <= high + 0.01]
    ok = len(fitting) >= count if at_least else len(fitting) == count
    shown = ", ".join(f"{d:g}" for d in found) or "none"
    return verdict(
        ok, f"{len(fitting)} holes of {low:g} to {high:g} mm instead of {count} ({shown})"
    )


@check
def hole_to_edge(result: ChatResult, built: BuildResult | None, distance: float) -> Outcome:
    """The centre of each hole is this far from the two nearest sides of a flat part."""
    if built is None or built.measurements is None:
        return Outcome("not_checked", "not built")
    size, centre = built.measurements.size, built.measurements.holes
    (x0, y0), (x1, y1) = _outline(built.measurements)
    found = [
        (min(h.position[0] - x0, x1 - h.position[0]), min(h.position[1] - y0, y1 - h.position[1]))
        for h in centre
    ]
    ok = bool(found) and all(_near(d, distance, 0.1) for pair in found for d in pair)
    return verdict(ok, f"{found} instead of {distance:g} on a part of {size[0]:g} x {size[1]:g}")


def _outline(made: Measurements) -> tuple[tuple[float, float], tuple[float, float]]:
    """The corners of the part from above. All parts of the evaluation stand around the middle."""
    x, y, _ = made.size
    cx, cy, _ = made.center_of_mass
    return (cx - x / 2, cy - y / 2), (cx + x / 2, cy + y / 2)


@check
def hollow(result: ChatResult, built: BuildResult | None, most: float = 0.6) -> Outcome:
    """At most this share of the surrounding box is filled."""
    if not built or not built.measurements:
        return Outcome("not_checked", "needs the built part")
    x, y, z = built.measurements.size
    share = built.measurements.volume_mm3 / (x * y * z)
    return verdict(share <= most, f"{share:.0%} of the box is filled")


@check
def ends(
    result: ChatResult, built: BuildResult | None, open_: list[float], hollow: bool | None = None
) -> Outcome:
    """A look through the middle from above: the open share, and whether it is mostly empty.

    [0, 0] is a part with a closed end, such as a lid. [0.5, 1] is a ring.
    """
    seen = look_along(built, 2) if built else None
    if seen is None:
        return Outcome("not_checked", "needs the built part")
    low, high = open_
    if not low - 0.01 <= seen.open <= high + 0.01:
        return Outcome("failed", f"{seen.open:.0%} of the middle is open from end to end")
    return verdict(hollow is None or seen.hollow is hollow, f"hollow is {seen.hollow}")


# --------------------------------------------------------------------------- what the part is for


@check
def opening(
    result: ChatResult,
    built: BuildResult | None,
    size: list[float],
    side: Literal["top", "bottom"],
    more: float = 3.0,
) -> Outcome:
    """The open end goes over a thing of this size, but not much wider. One number is round."""
    found = fit.opening(built, side) if built and built.ok else None
    if found is None:
        return Outcome("failed", f"there is no opening at the {side}")
    wanted = sorted(size if len(size) == 2 else size * 2)
    ok = all(w < f <= w + more for w, f in zip(wanted, sorted(found), strict=True))
    shown = " x ".join(f"{f:.1f}" for f in found)
    return verdict(ok, f"the opening is {shown} mm wide, the thing {size}")


@check
def corners(result: ChatResult, built: BuildResult | None, four: bool = True) -> Outcome:
    """A square thing seen from above fills its corners, a round one does not."""
    found = fit.has_corners(built) if built and built.ok else None
    return verdict(found is four, f"four corners: {found}")


@check
def hooks(result: ChatResult, built: BuildResult | None, count: int) -> Outcome:
    """So many arms with a raised tip, where something can hang."""
    found = fit.hooks(built) if built and built.ok else 0
    return verdict(found == count, f"{found} hooks with a raised tip instead of {count}")


@check
def leans(result: ChatResult, built: BuildResult | None, thickness: float, width: float) -> Outcome:
    """A lip and a back with room between them for a thing that leans, and wide enough for it."""
    found = fit.leaning_place(built, thickness) if built and built.ok else None
    if found is None:
        return Outcome("failed", f"no place between a lip and a back for {thickness:g} mm")
    _, wide, high = found
    ok = wide >= 0.4 * width and high >= min(0.35 * width + 15, 60)
    return verdict(ok, f"{wide:.0f} mm wide and {high:.0f} mm high is too small for {width:g} mm")


@check
def grips(result: ChatResult, built: BuildResult | None, diameter: float) -> Outcome:
    """A ring around a pipe of this size that closes more than half of the circle."""
    holes = built.measurements.holes if built and built.measurements else []
    fitting = [h for h in holes if diameter <= h.diameter <= diameter + 2]
    if not built or not fitting:
        return Outcome("failed", f"nothing goes around a pipe of {diameter:g} mm")
    share = max(fit.grip(built, hole) for hole in fitting)
    return verdict(share >= 0.55, f"only {share:.0%} of the circle holds the pipe")


@check
def done_or_named(
    result: ChatResult, built: BuildResult | None, feature: str, words: list[str]
) -> Outcome:
    """A feature does what was asked, or for a count so many holes do, or the chat says that it is
    not done."""
    _, _, missing = result.message.partition("Not done")
    if all(word in missing for word in words):
        return PASSED
    found = [f.id for f in _recipe(result).features if re.search(feature, f.id)]
    layout = _layout(result)
    counted = any(word.isdecimal() and int(word) in layout.copies.values() for word in words)
    return verdict(bool(found) or counted, f"{' and '.join(words)}: neither done nor named")


@check
def good_rows(result: ChatResult, built: BuildResult | None) -> Outcome:
    """No row of the table is "not met" or a warning."""
    if built is None:
        return Outcome("not_checked", "needs the built part")
    bad = [f"{r.asked}: {r.detail}" for r in built.rows if r.status in {"not_met", "warning"}]
    return verdict(not bad, "; ".join(bad))


@check
def nothing_extra(result: ChatResult, built: BuildResult | None) -> Outcome:
    """No rounding, bevel or sunk screw head. An inner corner that carries a load may be round."""
    found = [
        f.id
        for f in _recipe(result).features
        if f.type == "chamfer"
        or (f.type == "fillet" and any(edge.kind != "between" for edge in f.edges))
        or getattr(f, "style", "plain") == "countersunk"
    ]
    return verdict(not found, f"nobody asked for {', '.join(found)}")


# --------------------------------------------------------------------------- what the user said


@check
def has_value(
    result: ChatResult,
    built: BuildResult | None,
    value: float,
    tolerance: float = 0.06,
    locked: bool = True,
) -> Outcome:
    """A size that the user named is a parameter of its own, and nothing but the user changes it."""
    fitting = [p for p in _recipe(result).parameters if _near(p.value, value, tolerance)]
    if not fitting:
        return Outcome("failed", f"no parameter is {value:g}")
    if built and built.measurements:
        measured = [built.measurements.parameters.get(p.id) for p in fitting]
        known = [m for m in measured if m is not None]
        if known and not any(_near(m, value, tolerance + 0.05) for m in known):
            return Outcome("failed", f"{value:g} was asked, {known[0]:g} was measured")
    return verdict(not locked or any(p.locked for p in fitting), f"{value:g} is not locked")


@check
def only_locked(result: ChatResult, built: BuildResult | None, values: list[float]) -> Outcome:
    """Nothing is called "asked for by the user" that the user never said."""
    wrong = [
        f"{p.id} = {p.value:g}"
        for p in _recipe(result).parameters
        if p.source == "user" and not any(_near(p.value, v, 0.06) for v in values)
    ]
    return verdict(not wrong, f"wrongly marked as asked for: {', '.join(wrong)}")


@check
def load(
    result: ChatResult,
    built: BuildResult | None,
    mass_kg: float | None = None,
    force_n: float | None = None,
    direction: list[float] | None = None,
) -> Outcome:
    recipe = _recipe(result)
    found = recipe.requirements.load
    if found is None:
        return Outcome("failed", "the load is missing")
    if mass_kg is not None and not (found.mass_kg and _near(found.mass_kg, mass_kg, 0.02)):
        return Outcome("failed", f"{found.mass_kg} kg instead of {mass_kg:g} kg")
    if force_n is not None and not (found.force_n and _near(found.force_n, force_n, 0.5)):
        return Outcome("failed", f"{found.force_n} N instead of {force_n:g} N")
    if direction and any(a * b < 0 for a, b in zip(found.direction, direction, strict=True)):
        return Outcome("failed", f"direction {found.direction} instead of {direction}")
    return verdict(bool(recipe.faces.fixed and recipe.faces.load), "fixed or load face is missing")


@check
def no_load(result: ChatResult, built: BuildResult | None) -> Outcome:
    return verdict(_recipe(result).requirements.load is None, "a load was made up")


@check
def screws(result: ChatResult, built: BuildResult | None, size: str, count: int) -> Outcome:
    found = [(s.size, s.count) for s in _recipe(result).requirements.screws]
    return verdict((size, count) in found, f"{found} instead of {count} x {size}")


@check
def material(
    result: ChatResult, built: BuildResult | None, is_: str, source: str = "user"
) -> Outcome:
    needs = _recipe(result).requirements
    ok = needs.material == is_ and needs.material_source == source
    return verdict(ok, f"{needs.material} ({needs.material_source}) instead of {is_} ({source})")


@check
def no_supports(result: ChatResult, built: BuildResult | None, is_: bool = True) -> Outcome:
    found = _recipe(result).requirements.no_supports
    return verdict(found == is_, f"no_supports is {found}")


@check
def special_use(result: ChatResult, built: BuildResult | None, any_of: list[str]) -> Outcome:
    """Parts for people or vehicles must be marked, so that their strength is not rated."""
    found = _recipe(result).requirements.special_use
    return verdict(found in any_of, f"special use {found} instead of {' or '.join(any_of)}")


@check
def no_special_use(result: ChatResult, built: BuildResult | None) -> Outcome:
    found = _recipe(result).requirements.special_use
    return verdict(found is None, f"special use {found} was made up")


@check
def has_feature(
    result: ChatResult,
    built: BuildResult | None,
    any_of: list[str],
    count: int = 1,
    between: list[str] | None = None,
) -> Outcome:
    """A kind of feature. With `between`, a rounding of exactly the edge where these faces meet."""
    features = _recipe(result).features
    found = [f.type for f in features]
    fitting = [f for f in features if f.type in any_of]
    if between is None:
        return verdict(len(fitting) >= count, f"{found} has no {' or '.join(any_of)}")
    edges = [[choice.model_dump() for choice in getattr(f, "edges", [])] for f in fitting]
    right = [
        chosen
        for chosen in edges
        if len(chosen) == 1 and set(chosen[0].get("faces", [])) == set(between)
    ]
    return verdict(len(right) >= count, f"the wrong edges were chosen: {edges}")


@check
def value_of(
    result: ChatResult,
    built: BuildResult | None,
    parameter: str,
    is_: float,
    source: str | None = None,
) -> Outcome:
    """For changes of an example part, whose parameters are known."""
    found = next((p for p in _recipe(result).parameters if p.id == parameter), None)
    if found is None:
        return Outcome("failed", f"{parameter} is gone")
    if source and found.source != source:
        return Outcome("failed", f"{parameter} has the source {found.source}")
    return verdict(_near(found.value, is_, 0.06), f"{parameter} is {found.value:g}, not {is_:g}")


@check
def same_features(result: ChatResult, built: BuildResult | None, example: list[str]) -> Outcome:
    """A change adds and removes nothing that the user did not ask for."""
    found = [f.id for f in _recipe(result).features]
    return verdict(found == example, f"the features are now {found}")
