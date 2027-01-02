"""Search for a lighter version of a part. Plain trial and error, without any AI.

Every version is built and checked. Only versions that pass the strength check and the print check
count, and the best one has to pass the whole check again at the end. The rules are explained in
docs/ENGINEERING.md.

Owner: engineering-checks.
"""

from __future__ import annotations

import importlib
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from part_whisper.built_part import BuiltPart
from part_whisper.checks import words
from part_whisper.checks.materials import MATERIALS, weight_g
from part_whisper.checks.printing import DIRECTIONS
from part_whisper.checks.run import (
    CALCULATION_SECONDS,
    Printing,
    ProgressGuard,
    check_buckling,
    choose,
    look_at_printing,
    own_faces,
    run_checks,
    stress_case,
)
from part_whisper.checks.solid import (
    Array,
    Surface,
    distance_to_triangles,
    first_hits,
    match_faces,
    read_surface,
    wall_thickness,
)
from part_whisper.contracts import CheckSettings, ChecksResult, LighterResult, PrintDirection
from part_whisper.recipe.schema import Parameter, Recipe

MIN_METAL_WALL_MM = 0.8
"""Recommended smallest wall of machined metal parts (Hubs)"""
QUICK_MARGIN = 1.03
"""The search uses one coarse calculation, so it asks for a little more than the final check"""
HELD_WALL_SHARE = 0.8
"""The wall that is held may lose at most a fifth of its thickness"""
QUICK_ELEMENTS = 36_000
"""Limit for the search. The first calculation may use a third of it."""
RIB_STEPS = (0.8, 0.65, 0.5)
POCKET_SHARES = (0.75, 0.6, 0.45, 0.35, 0.25)
"""Size of a recess as a share of its face. The largest one that fits is tried first."""
POCKET_FACE_MM2 = 400.0
MAX_POCKET_TRIES = 6
SMALLEST_SAVING = 0.01
TIME_LIMIT_S = 120.0
"""After this time the search stops and takes the best version so far"""

# These words mark a gap or a hole. Making it smaller changes what the part is for.
_NOT_A_WALL = ("board", "gap", "room", "hole", "opening", "distance", "shelf", "phone")


@dataclass(slots=True)
class _Version:
    recipe: Recipe
    volume: float
    part: BuiltPart
    changes: list[str] = field(default_factory=list)


@dataclass(slots=True)
class _Original:
    """What a lighter version must not make worse."""

    volume: float
    thinnest: float
    held_wall: float
    needs_supports: bool
    could_fall: bool
    good_rows: set[str]


class _Search:
    def __init__(
        self,
        settings: CheckSettings,
        build: Callable[[Recipe], BuiltPart],
        tell: ProgressGuard,
        original: _Original,
    ) -> None:
        self.settings = settings
        self.build = build
        self.tell = tell
        self.original = original
        self.tried = self.passed = 0
        self.good: list[_Version] = []
        self._seen: dict[str, _Version | None] = {}
        self._end = time.perf_counter() + TIME_LIMIT_S

    @property
    def late(self) -> bool:
        return time.perf_counter() > self._end

    def attempt(self, recipe: Recipe, cut_from: _Version | None = None) -> _Version | None:
        """Build and check one version. None when it does not pass or saves nothing.

        A recess or a smaller rib is cut from an earlier version. It has to save weight against
        that one, and must not touch the faces where the part is held and loaded.
        """
        key = recipe.model_dump_json(exclude={"name", "summary"})
        if key in self._seen:
            return self._seen[key]
        if self.late:
            return None
        self.tried += 1
        self.tell(min(0.2 + 0.03 * self.tried, 0.8), f"Trying version {self.tried}")
        try:
            version = self._check(recipe, cut_from)
        except Exception as error:
            self.tell.reason(error)  # a stop is passed on, everything else is just a failed try
            version = None
        self._seen[key] = version
        if version is not None:
            self.passed += 1
            self.good.append(version)
        return version

    def _check(self, recipe: Recipe, cut_from: _Version | None) -> _Version | None:
        """The cheap tests come first."""
        whole = self.build(recipe)
        part = own_faces(whole)
        before = self.original
        volume = part.solid.Volume()
        if volume >= (cut_from.volume if cut_from else before.volume) * (1 - 1e-3):
            return None
        if cut_from is not None and not _keeps_faces(part, own_faces(cut_from.part)):
            return None
        surface = read_surface(part.solid)
        printed = MATERIALS[recipe.requirements.material].printed
        least = self.settings.printer.min_wall_mm if printed else MIN_METAL_WALL_MM
        if thinnest_wall(surface) < min(least, before.thinnest) - 1e-3:
            return None
        if held_wall(part, surface) < HELD_WALL_SHARE * before.held_wall - 1e-3:
            return None
        if not before.good_rows <= good_rows(part):
            return None
        view: Printing | None = None
        if printed:
            view = look_at_printing(part, surface, self.settings)
        case = stress_case(part, surface, self.settings)
        if case is None:
            return None
        case.deadline = time.perf_counter() + CALCULATION_SECONDS
        case.calculate(QUICK_ELEMENTS)
        if case.strength_factor(None) < case.required:
            return None
        check_buckling(case, self.tell)
        if case.buckling is None:
            return None
        chosen = choose(view, case, self.settings, recipe.requirements.no_supports)
        up = None
        if view is not None and chosen is not None:
            up = np.array(DIRECTIONS[chosen][1])
            lies = view.views[chosen]
            if lies.needs_supports and not before.needs_supports:
                return None
            if lies.stand.could_fall and not before.could_fall:
                return None
        if case.factor(up) < QUICK_MARGIN * case.required:
            return None
        return _Version(recipe, volume, whole)


def make_lighter(
    recipe: Recipe,
    settings: CheckSettings,
    build: Callable[[Recipe], BuiltPart],
    progress: Callable[[float, str], None],
) -> LighterResult:
    tell = ProgressGuard(progress)
    material = recipe.requirements.material
    tell(0.02, "Checking the part as it is")
    try:
        part = build(recipe)
    except Exception as error:
        tell.reason(error)
        return LighterResult(
            found=False,
            before_g=0.0,
            tried=0,
            passed=0,
            explanation="The part as it is can't be built, so no lighter version was searched.",
        )
    before_g = weight_g(part.solid.Volume(), material)

    def nothing(text: str, tried: int = 0, passed: int = 0) -> LighterResult:
        return LighterResult(
            found=False,
            before_g=round(before_g, 2),
            tried=tried,
            passed=passed,
            explanation=text,
        )

    first = run_checks(part, settings, lambda share, text: tell(0.02 + 0.16 * share, text))
    refusal = _why_not(first)
    if refusal is not None:
        return nothing(refusal)

    held = own_faces(part)
    surface = read_surface(held.solid)
    original = _Original(
        volume=part.solid.Volume(),
        thinnest=thinnest_wall(surface),
        held_wall=held_wall(held, surface),
        needs_supports=_needs_supports(first),
        could_fall=_could_fall(first),
        good_rows=good_rows(part),
    )
    search = _Search(settings, build, tell, original)
    best = _Version(recipe, original.volume, part)
    best = _thinner_walls(search, best)
    best = _smaller_ribs(search, best)
    _pockets(search, best)

    tell(0.82, "Checking the lightest version completely")
    worth = [v for v in search.good if v.volume <= original.volume * (1 - SMALLEST_SAVING)]
    for version in sorted(worth, key=lambda v: v.volume)[:4]:
        result = run_checks(version.part, settings, lambda share, text: tell(0.85, text))
        if not _passes(result, original):
            continue
        after_g = weight_g(version.volume, material)
        tell(1.0, "Done")
        factor = result.stress.safety_factor or 0.0
        return LighterResult(
            found=True,
            recipe=version.recipe,
            before_g=round(before_g, 2),
            after_g=round(after_g, 2),
            tried=search.tried,
            passed=search.passed,
            explanation=(
                f"The part now weighs {_grams(after_g, before_g)} instead of "
                f"{_grams(before_g, before_g)}, which is "
                f"{1 - after_g / before_g:.0%} less. Its strength still looks OK: it has "
                f"{words.times(factor)} times the strength it needs, and "
                f"{result.stress.required_factor or 0:g} times is wanted. Under the load it bends "
                f"{words.length_text(result.stress.max_bending_mm or 0, recipe)} instead of "
                f"{words.length_text(first.stress.max_bending_mm or 0, recipe)}."
            ),
            changes=describe_changes(recipe, version.recipe),
        )
    tell(1.0, "Done")
    if not search.tried:
        return nothing(
            "There is nothing to make thinner: every size that could save weight was set by you, "
            "belongs to a screw, or is already at its smallest value."
        )
    return nothing(
        f"No lighter version passes. {search.tried} versions were tried, and each of them was too "
        "weak, too thin to make, needed supports, could fall over while printing, or broke one of "
        "your requirements.",
        search.tried,
        search.passed,
    )


def _grams(weight: float, heaviest: float) -> str:
    """Light parts get a decimal, so that "4.2 g instead of 3.5 g" does not look like no change."""
    return f"{weight:.1f} g" if heaviest < 20 else f"{weight:.0f} g"


def _why_not(result: ChecksResult) -> str | None:
    """Why a search makes no sense, in plain words."""
    stress = result.stress
    if stress.verdict == "not_rated":
        return (
            "PartWhisper does not rate the strength of this kind of part, so it can't tell how "
            "much lighter it may get."
        )
    if stress.verdict == "could_not_check":
        return f"The strength could not be checked, so there is nothing to compare. {stress.reason}"
    if stress.verdict != "looks_ok":
        return (
            f"The strength of the part as it is: {stress.headline}. A lighter version would be "
            "even weaker. Make it stronger first."
        )
    if result.printing.status in ("not_possible", "could_not_check"):
        return f"The part as it is can't be printed. {result.printing.reason}"
    return None


def _chosen(result: ChecksResult) -> PrintDirection | None:
    return next((d for d in result.printing.directions if d.id == result.printing.chosen), None)


def _needs_supports(result: ChecksResult) -> bool:
    chosen = _chosen(result)
    return chosen is not None and chosen.needs_supports


def _could_fall(result: ChecksResult) -> bool:
    chosen = _chosen(result)
    return chosen is not None and chosen.could_fall


def _passes(result: ChecksResult, original: _Original) -> bool:
    return (
        result.stress.verdict == "looks_ok"
        and not result.stress.uncertain
        and result.printing.status not in ("not_possible", "could_not_check")
        and (original.needs_supports or not _needs_supports(result))
        and (original.could_fall or not _could_fall(result))
    )


# ------------------------------------------------------------------------------ measuring


def thinnest_wall(surface: Surface) -> float:
    _, thickness = wall_thickness(surface)
    return float(thickness.min()) if len(thickness) else np.inf


def held_wall(part: BuiltPart, surface: Surface) -> float:
    """Typical thickness of the wall behind the held faces.

    The calculation holds the whole face, so it can't show that this wall gets too thin for its
    screws.
    """
    numbers = match_faces(part.solid, part.named_faces)
    held = {i for name in part.recipe.faces.fixed for i in numbers.get(name, [])}
    chosen = np.isin(surface.face, list(held))
    if not chosen.any():
        return 0.0
    corners, normals, areas = (
        surface.corners[chosen],
        surface.normals[chosen],
        surface.areas[chosen],
    )
    # Evenly spread points: the more area a triangle has, the more points it gets.
    spread = np.random.default_rng(0)
    pick = spread.choice(len(corners), size=1500, p=areas / areas.sum())
    a, b = np.sqrt(spread.random(1500)), spread.random(1500)
    weights = np.column_stack([1 - a, a * (1 - b), a * b])
    points = np.einsum("tk,tki->ti", weights, corners[pick])
    length, hit = first_hits(surface, points, -normals[pick])
    parallel = (hit >= 0) & ((surface.normals[hit] * normals[pick]).sum(-1) < -0.94)
    return float(np.percentile(length[parallel], 20)) if parallel.any() else 0.0


def _keeps_faces(part: BuiltPart, before: BuiltPart) -> bool:
    """Are the held and the loaded faces as large as before?"""
    faces = part.recipe.faces
    return all(
        _area(part, name) >= 0.99 * _area(before, name) for name in (*faces.fixed, *faces.load)
    )


def _area(part: BuiltPart, name: str) -> float:
    return sum(face.Area() for face in part.named_faces.get(name, []))


def good_rows(part: BuiltPart) -> set[str]:
    """Requirements that the measured part meets, as the geometry code reports them."""
    describe = getattr(importlib.import_module("part_whisper.geometry"), "describe", None)
    if describe is None:
        return set()
    return {row.id for row in describe(part).rows if row.status == "met"}


# ------------------------------------------------------------------------------ thinner


def wall_sliders(recipe: Recipe) -> list[Parameter]:
    """Sliders the search may lower: wall and rib thickness that the user did not fix."""
    return [
        slider
        for slider in words.thickness_parameters(recipe)
        if slider.source == "assumed"
        and not any(word in f"{slider.id} {slider.label}".lower() for word in _NOT_A_WALL)
    ]


def with_values(recipe: Recipe, values: dict[str, float]) -> Recipe:
    data = recipe.model_dump(mode="json")
    for slider in data["parameters"]:
        if slider["id"] in values:
            slider["value"] = values[slider["id"]]
    return Recipe.model_validate(data)


def _thinner_walls(search: _Search, start: _Version) -> _Version:
    printed = MATERIALS[start.recipe.requirements.material].printed
    wall = search.settings.printer.min_wall_mm if printed else MIN_METAL_WALL_MM
    sliders = wall_sliders(start.recipe)
    lowest = {s.id: _on_grid(s, max(s.min, wall), up=True) for s in sliders}
    sliders = [s for s in sliders if lowest[s.id] < s.value - 1e-9]
    if not sliders:
        return start
    best = start

    def together(share: float) -> Recipe:
        values = {
            s.id: _on_grid(s, lowest[s.id] + share * (s.value - lowest[s.id])) for s in sliders
        }
        return with_values(start.recipe, values)

    # All walls together first, by halving the range, then each one alone.
    works, fails = 1.0, 0.0
    lightest = search.attempt(together(0.0))
    if lightest is not None:
        return lightest
    for _ in range(4):
        middle = (works + fails) / 2
        version = search.attempt(together(middle))
        if version is None:
            fails = middle
        else:
            works = middle
            best = _lighter(best, version)
    for slider in sliders:
        low, high = lowest[slider.id], best.recipe.parameter(slider.id).value
        for round_ in range(3):
            value = low if round_ == 0 else _on_grid(slider, (low + high) / 2)
            if value >= high - 1e-9 or (round_ and value <= low + 1e-9):
                break
            version = search.attempt(with_values(best.recipe, {slider.id: value}))
            if version is None:
                low = value
            else:
                best, high = _lighter(best, version), value
                if round_ == 0:
                    break
    return best


def _lighter(one: _Version, other: _Version) -> _Version:
    return other if other.volume < one.volume else one


def _on_grid(slider: Parameter, value: float, up: bool = False) -> float:
    """The nearest value that the slider can show, between its limits and not above its value."""
    steps = (value - slider.min) / slider.step
    steps = np.ceil(steps - 1e-9) if up else np.round(steps)
    return round(float(min(slider.min + steps * slider.step, slider.value)), 6)


def fixed_by_user(recipe: Recipe, *sizes: Any) -> bool:
    """Does one of these formulas use a slider that the user set, or that belongs to a standard?"""
    names = set().union(*(words.names_in(size) for size in sizes))
    return any(recipe.parameter(name).source != "assumed" for name in names)


def _smaller_ribs(search: _Search, start: _Version) -> _Version:
    best = start
    for feature in start.recipe.features:
        if feature.type != "rib" or fixed_by_user(start.recipe, *feature.legs):
            continue
        for share in RIB_STEPS:
            data = best.recipe.model_dump(mode="json")
            sliders = {slider["id"]: slider for slider in data["parameters"]}
            legs = []
            for leg in feature.legs:
                if isinstance(leg, str) and leg in sliders and _uses(start.recipe, leg) == 1:
                    # The slider belongs to this leg alone, so it moves too and shows the new size.
                    before = start.recipe.parameter(leg)
                    sliders[leg]["value"] = _on_grid(before, max(before.value * share, before.min))
                    legs.append(leg)
                else:
                    legs.append(_scaled(leg, share))
            _feature_data(data, feature.id)["legs"] = legs
            version = search.attempt(Recipe.model_validate(data), best)
            if version is None:
                break
            best = _lighter(best, version)
    return best


def _uses(recipe: Recipe, slider: str) -> int:
    """How many sizes of the part use this slider."""

    def count(value: Any) -> int:
        if isinstance(value, dict):
            return sum(count(item) for item in value.values())
        if isinstance(value, list):
            return sum(count(item) for item in value)
        return int(slider in words.names_in(value))

    return sum(count(feature.model_dump(exclude={"id", "type"})) for feature in recipe.features)


def _scaled(size: float | str, share: float) -> float | str:
    return f"({size}) * {share:g}" if isinstance(size, str) else round(size * share, 3)


def _feature_data(data: dict[str, Any], feature: str) -> dict[str, Any]:
    return next(item for item in data["features"] if item["id"] == feature)


# ------------------------------------------------------------------------------ pockets


@dataclass(slots=True)
class _Place:
    """A face that may get a recess, with the sizes that fit on it."""

    face: str
    at: Array
    sizes: list[Array]
    depth: float
    gain: float


def _pockets(search: _Search, start: _Version) -> _Version:
    """Recesses in large flat faces, and openings through ribs."""
    best, tries = start, 0
    for place in _pocket_places(start, search.settings):
        for size in place.sizes[:2]:
            if tries >= MAX_POCKET_TRIES or search.late:
                return best
            tries += 1
            version = search.attempt(_with_pocket(best.recipe, place, size), best)
            if version is not None:
                best = version
                break
    return best


def _pocket_places(version: _Version, settings: CheckSettings) -> list[_Place]:
    """Flat, large faces where the part is neither held nor loaded."""
    part, recipe = version.part, version.recipe
    surface = read_surface(part.solid)
    numbers = match_faces(part.solid, part.named_faces)
    held = {i for name in recipe.faces.fixed for i in numbers.get(name, [])}
    loaded = {i for name in recipe.faces.load for i in numbers.get(name, [])}
    printed = MATERIALS[recipe.requirements.material].printed
    wall = settings.printer.min_wall_mm if printed else MIN_METAL_WALL_MM
    places = []
    for name, faces in part.named_faces.items():
        found = numbers.get(name, [])
        if len(faces) != 1 or len(found) != 1 or found[0] in held | loaded:
            continue
        face = surface.faces[found[0]]
        normal = np.array(face.normalAt().toTuple()) if face.geomType() == "PLANE" else np.zeros(3)
        if np.abs(normal).max() < 1 - 1e-6 or face.Area() < POCKET_FACE_MM2:
            continue
        chosen = surface.face == found[0]
        length, hit = first_hits(surface, surface.centres[chosen], -surface.normals[chosen])
        if not (hit >= 0).all() or set(surface.face[hit].tolist()) & held:
            continue  # the wall with the screws stays whole
        thickness = float(length.min())
        is_rib = recipe.feature(name.partition(".")[0]).type == "rib"
        depth = thickness + 1 if is_rib else min(thickness - wall, 0.6 * thickness)
        if depth < 0.5:
            continue
        corners = surface.corners[chosen]
        flat = np.abs(normal) < 0.5
        low, high = corners.min(axis=(0, 1)), corners.max(axis=(0, 1))
        wall_there = min(thickness, float((high - low)[flat].min()))
        if not is_rib and _is_fixed_size(recipe, name.partition(".")[0], wall_there):
            continue
        centre = np.array(face.Center().toTuple())
        margin = max(2 * wall, 2.0)
        sizes = [
            (high - low)[flat] * share
            for share in POCKET_SHARES
            if _fits_on(corners, centre, (high - low) * share / 2 + margin * flat)
        ]
        if sizes:
            gain = float(np.prod(sizes[0])) * min(thickness, depth)
            offset = (centre - (low + high) / 2)[flat]
            places.append(_Place(name, offset, sizes, round(depth, 2), gain))
    return sorted(places, key=lambda place: -place.gain)[:3]


def _is_fixed_size(recipe: Recipe, feature: str, thickness: float) -> bool:
    """Is the wall as thick as the user said? Then no recess may go into it, from any side."""
    sizes = [value for _, value in words.sizes_of(recipe.feature(feature))]
    names = set().union(*(words.names_in(size) for size in sizes))
    sliders = [recipe.parameter(name) for name in names]
    return any(
        slider.source != "assumed" and slider.unit == "mm" and abs(slider.value - thickness) < 0.05
        for slider in sliders
    )


def _fits_on(corners: Array, centre: Array, half: Array) -> bool:
    """Is the face whole under a rectangle around `centre`, without an edge or a hole in it?"""
    steps = np.linspace(-1, 1, 9)
    grid = np.array(np.meshgrid(steps, steps, steps)).reshape(3, -1).T * half
    points = centre + np.unique(np.round(grid, 6), axis=0)
    return bool(distance_to_triangles(points, corners).max() < 1e-2)


def _with_pocket(recipe: Recipe, place: _Place, size: Array) -> Recipe:
    data = recipe.model_dump(mode="json")
    taken = {feature["id"] for feature in data["features"]}
    number = next(i for i in range(1, 100) if f"saving_{i}" not in taken)
    data["features"].append(
        {
            "id": f"saving_{number}",
            "type": "pocket",
            "on": place.face,
            "at": [[round(float(value), 1) for value in place.at]],
            "size": [round(float(value), 1) for value in size],
            "depth": place.depth,
            "corner_radius": round(min(3.0, float(size.min()) / 4), 1),
        }
    )
    return Recipe.model_validate(data)


# ------------------------------------------------------------------------------- telling


def describe_changes(before: Recipe, after: Recipe) -> list[str]:
    """What is different, in plain words."""
    changes = []
    for old in before.parameters:
        new = after.parameter(old.id)
        if abs(new.value - old.value) > 1e-9:
            changes.append(
                f"{old.label}: {words.length_text(new.value, after)} instead of "
                f"{words.length_text(old.value, before)}"
            )
    known: dict[str, Any] = {feature.id: feature for feature in before.features}
    for feature in after.features:
        if feature.id not in known:
            changes.append(_pocket_text(after, feature))
        elif feature != known[feature.id]:
            changes.append("Smaller rib")
    return changes


def _pocket_text(recipe: Recipe, feature: Any) -> str:
    size = " x ".join(words.length_text(float(v), recipe).split(" ")[0] for v in feature.size)
    where = words.face_words(recipe, feature.on) or "a flat side"
    kind = "Opening" if recipe.feature(feature.on.partition(".")[0]).type == "rib" else "Recess"
    return f"{kind} of {size} {recipe.display_unit} in {where}"
