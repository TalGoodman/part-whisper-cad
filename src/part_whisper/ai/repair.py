"""Repairs a new part with arithmetic before the user sees it, or before an AI is asked again.

Each repair is tried on the real part. It is kept only when the built part got better, so a repair
can never make things worse.
"""

from __future__ import annotations

import re
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from part_whisper.ai import place
from part_whisper.ai.draft import GENERATED, assumptions, with_fits
from part_whisper.ai.edits import measured_on, refers_to
from part_whisper.ai.fastening import PILOT
from part_whisper.ai.finish import CLEARANCE, finish, names_used
from part_whisper.ai.layout import Face, lay_out
from part_whisper.ai.purpose import Purpose, closed_versions
from part_whisper.ai.scan import Scan
from part_whisper.contracts import BuildResult, RequirementRow
from part_whisper.recipe.schema import (
    Block,
    CircularPattern,
    Hole,
    LinearPattern,
    Mirror,
    Parameter,
    Profile,
    Recipe,
)

TryBuild = Callable[[Recipe], Awaitable[BuildResult]]
MOST_BUILDS = 24
MOST_SECONDS = 30.0
"""After this time the search for a repair starts no further build"""
"""A build takes a fraction of a second, so this is far quicker than one more answer of an AI"""
RECESS: dict[str, float] = {
    "M2": 4.4, "M2.5": 5.5, "M3": 6.3, "M4": 9.4, "M5": 10.4, "M6": 12.6, "M8": 17.3, "M10": 20.0,
}  # fmt: skip
"""Recess for a countersunk head. Large enough for the heads in geometry/screws.py"""
GROW = (1.25, 1.5, 2.0)
"""A face without room for the holes may become so much larger when its size was only assumed"""

Score = tuple[int, int, int, int, int]


def changed(
    recipe: Recipe, features: list[Any], parameters: list[Parameter], wanted: int | None = None
) -> Recipe | None:
    """The recipe with other features, its sliders and assumptions brought up to date."""
    used = set().union(*(names_used(feature) for feature in features))
    parameters = [p for p in parameters if p.id in used]
    before = {p.id: p for p in recipe.parameters}
    old = {f.id: f for f in recipe.features}
    ids = {f.id for f in features}
    touched = {f.id for f in features if old.get(f.id) != f} | (old.keys() - ids)
    keep = {
        p.id
        for p in parameters
        if before.get(p.id) == p and p.measure and not measured_on(p.measure) & touched
    }
    data = recipe.model_dump()
    data["features"] = [f.model_dump() for f in features]
    data["parameters"] = [
        p.model_dump() | ({} if p.id in keep else {"measure": None}) for p in parameters
    ]
    for role in ("fixed", "load"):
        data["faces"][role] = [f for f in data["faces"][role] if f.split(".", 1)[0] in ids]
    needs = data["requirements"]
    for screws in needs["screws"]:
        screws["holes"] = [name for name in screws["holes"] if name in ids]
        screws["count"] = wanted or screws["count"]
    needs["screws"] = [s for s in needs["screws"] if s["holes"]]
    needs["dimensions"] = [
        d
        for d, was in zip(needs["dimensions"], recipe.requirements.dimensions, strict=True)
        if measured_on(was.measure) <= ids
        and all(goal in used for goal in was.goals() if isinstance(goal, str))
    ]
    try:
        new = Recipe.model_validate(data)
        new = with_fits(finish(new, frozenset(keep)))
        own = [
            sentence
            for sentence in recipe.assumptions
            if not sentence.startswith(GENERATED) and not re.search(r"\d", sentence)
        ]
        return new.model_copy(update={"assumptions": assumptions(new, own)})
    except ValidationError:
        return None


def without(features: list[Any], gone: set[str]) -> list[Any]:
    """The features without these, and without everything that builds on them."""
    kept: list[Any] = []
    gone = set(gone)
    for feature in features:
        if feature.id in gone:
            continue
        if isinstance(feature, LinearPattern | CircularPattern | Mirror):
            left = [name for name in feature.of if name not in gone]
            if not left:
                gone.add(feature.id)
                continue
            feature = feature.model_copy(update={"of": left})
        elif refers_to(feature) & gone:
            gone.add(feature.id)
            continue
        kept.append(feature)
    return kept


def bad_rows(built: BuildResult) -> list[RequirementRow]:
    return [row for row in built.rows if row.status in {"not_met", "warning"}]


@dataclass(slots=True)
class Repair:
    """Looks for a better version of one new part."""

    try_build: TryBuild
    purpose: Purpose
    sunk: bool = False
    bites: bool = False
    """The user said that the screws hold in the plastic itself"""
    onto: bool = False
    """The part is screwed onto a wall or another thing, so the screws go through it"""
    """The user asked for sunk screw heads"""
    builds: int = 0
    tried: set[str] = field(default_factory=set)

    async def build(self, recipe: Recipe) -> BuildResult:
        self.builds += 1
        return await self.try_build(recipe)

    def score(self, built: BuildResult) -> Score:
        """Smaller is better."""
        rows = bad_rows(built)
        wrong = self.purpose.problem(built) if built.ok else None
        return (
            0 if built.ok else 1,
            1 if wrong else 0,
            sum(row.status == "not_met" for row in rows),
            sum(row.status == "warning" for row in rows),
            sum(p.code != "not_measured" for p in built.problems),
        )

    async def improve(self, recipe: Recipe) -> tuple[Recipe, BuildResult]:
        built = await self.build(recipe)
        best = self.score(built)
        better = True
        end = time.monotonic() + MOST_SECONDS
        while better and any(best) and self.builds < MOST_BUILDS and time.monotonic() < end:
            better = False
            async for candidate in self.candidates(recipe, built):
                key = candidate.model_dump_json()
                if key in self.tried:
                    continue
                self.tried.add(key)
                new = await self.build(candidate)
                score = self.score(new)
                if score < best:
                    recipe, built, best, better = candidate, new, score, True
                    break
                if self.builds >= MOST_BUILDS or time.monotonic() >= end:
                    break
        return recipe, built

    async def candidates(self, recipe: Recipe, built: BuildResult) -> AsyncIterator[Recipe]:
        if not built.ok:
            for new in self.leave_out(recipe, {p.feature for p in built.problems if p.feature}):
                yield new
            return
        if built.measurements and self.purpose.problem(built):
            width = min(built.measurements.size[:2])
            for features, parameters in closed_versions(recipe, self.purpose, width):
                if new := changed(recipe, features, parameters):
                    yield new
        for row in bad_rows(built):
            kind, _, number = row.id.rpartition("_")
            if kind not in {"screws", "screw_room"}:
                continue
            needs = recipe.requirements.screws[int(number) - 1]
            if kind == "screws":
                for new in self.other_diameters(recipe, needs.size, needs.holes):
                    yield new
            for name in needs.holes:
                async for new in self.moved(recipe, name, needs.size):
                    yield new
        idle = {p.feature for p in built.problems if p.feature and p.code != "open_hole"}
        for new in self.leave_out(recipe, {name for name in idle if name}):
            yield new
        for problem in built.problems:
            feature = next((f for f in recipe.features if f.id == problem.feature), None)
            if problem.code == "open_hole" and isinstance(feature, Hole):
                count = lay_out(recipe).copies.get(feature.id, 1)
                if count > 1 or feature.for_screw:
                    async for new in self.placed(recipe, [feature.id], feature.on, count):
                        yield new

    def leave_out(self, recipe: Recipe, names: set[str]) -> Iterator[Recipe]:
        """Without a feature that changes nothing or can't be built, if the user named no size."""
        named = {p.id for p in recipe.parameters if p.source == "user"}
        screws = {hole for needs in recipe.requirements.screws for hole in needs.holes}
        for name in sorted(names):
            if name == recipe.features[0].id or name in screws:
                continue
            features = without(recipe.features, {name})
            if screws - {f.id for f in features}:
                continue
            still = set().union(*(names_used(f) for f in features))
            if named <= still and (new := changed(recipe, features, recipe.parameters)):
                yield new

    def other_diameters(self, recipe: Recipe, size: str, holes: list[str]) -> Iterator[Recipe]:
        """A screw goes through a wide hole. A narrow one, in which it cuts its own thread, is only
        for a user who says so, or for a screw that ends in the part. What is screwed onto a wall
        gets holes that go through."""
        own = [f for f in recipe.features if f.id in holes and isinstance(f, Hole)]
        names = {str(f.diameter).strip() for f in own}
        ends = any(f.depth != "through" for f in own)
        through = [
            f.model_copy(update={"depth": "through"}) if f in own else f for f in recipe.features
        ]
        wide, narrow = CLEARANCE[size][1], round(PILOT * float(size[1:]), 1)
        tries: list[tuple[float, list[Any]]] = [(wide, recipe.features)]
        if ends and (self.bites or not self.onto):
            tries.insert(0, (narrow, recipe.features))
        elif ends:
            tries.append((wide, through))
        for value, features in tries:
            parameters = [
                p.model_copy(update={"value": value, "source": "standard", "min": 0, "max": 2000})
                if p.id in names and p.source != "user"
                else p
                for p in recipe.parameters
            ]
            same = parameters == recipe.parameters and features == recipe.features
            if not same and (new := changed(recipe, features, parameters)):
                yield new

    async def moved(self, recipe: Recipe, name: str, size: str) -> AsyncIterator[Recipe]:
        """The same holes, with room for the heads and a screwdriver."""
        hole = next((f for f in recipe.features if f.id == name), None)
        if not isinstance(hole, Hole):
            return
        if hole.style == "countersunk":
            parameters = [
                p.model_copy(update={"value": max(p.value, RECESS[size]), "max": 2000.0})
                if p.id == str(hole.head_diameter).strip() and p.source != "user"
                else p
                for p in recipe.parameters
            ]
            if new := changed(recipe, recipe.features, parameters):
                yield new
        other = place.other_side(recipe.features, hole.on)
        count = lay_out(recipe).copies.get(name, 1)
        for on in (instead_of_edge(recipe, hole), hole.on, other):
            if on and not (hole.style != "plain" and on in recipe.faces.fixed):
                async for new in self.placed(recipe, [name], on, count):
                    yield new
        if hole.style != "plain" and not self.sunk:
            change = {"style": "plain", "head_diameter": None, "head_depth": None}
            plain = hole.model_copy(update=change)
            features = [plain if f.id == name else f for f in recipe.features]
            if new := changed(recipe, features, recipe.parameters):
                yield new

    # ------------------------------------------------------------------ places for holes

    async def placed(
        self, recipe: Recipe, names: list[str], on: str, count: int, grow: bool = False
    ) -> AsyncIterator[Recipe]:
        """Holes evenly spread where there is room. `names` become one feature on one face."""
        holes = [f for f in recipe.features if f.id in names and isinstance(f, Hole)]
        if not holes or self.fixed_by_user(recipe, holes):
            return
        hole = holes[0]
        rest = without(recipe.features, set(names))
        sizes = [recipe.parameters]
        if grow:
            sizes += list(larger(recipe, on))
        for parameters in sizes:
            bare = changed(recipe, rest, parameters)
            if bare is None or self.builds >= MOST_BUILDS:
                return
            built = await self.build(bare)
            face = lay_out(bare).faces.get(on)
            if not built.ok or built.mesh is None or face is None:
                continue
            layout = best_place(Scan.of(built.mesh), face, on, bare, hole, recipe, count)
            if layout is None:
                continue
            # Everything after the first hole may build on it, so the hole keeps its place.
            features = [f for f in recipe.features if f.id not in names[1:]]
            features = [f for f in features if f.id == hole.id or any(f.id == r.id for r in rest)]
            at, added = spread(layout, hole.id, {p.id for p in parameters})
            new_hole = hole.model_copy(update={"on": on, "at": at})
            features = [new_hole if f.id == hole.id else f for f in features]
            if new := changed(recipe, features, [*parameters, *added], count_if(hole, count)):
                yield new

    @staticmethod
    def fixed_by_user(recipe: Recipe, holes: list[Hole]) -> bool:
        """True when a position uses a size that the user named."""
        named = {p.id for p in recipe.parameters if p.source == "user"}
        for hole in holes:
            words = " ".join(str(value) for spot in hole.at for value in spot)
            found = set(re.findall(r"[a-z_][a-z0-9_]*", words)) & named
            # "width / 2 - 8" only follows the size of the part.
            bodies = set().union(
                *(names_used(f) for f in recipe.features if not isinstance(f, Hole))
            )
            if found - bodies:
                return True
        return False

    async def rescue(self, recipe: Recipe, misplaced: set[str], count: int | None) -> Recipe | None:
        """Give holes that do not fit, or are too few, a good place. None when there is none."""
        for name in sorted(misplaced, key=[f.id for f in recipe.features].index):
            hole = next((f for f in recipe.features if f.id == name), None)
            if hole is None:
                continue  # already part of another group
            if not isinstance(hole, Hole):
                return None
            group = [
                f.id
                for f in recipe.features
                if isinstance(f, Hole)
                and f.on == hole.on
                and f.for_screw == hole.for_screw
                and (f.for_screw or f.id == hole.id)
            ]
            layout = lay_out(recipe)
            now = sum(layout.copies.get(other, 1) for other in group)
            elsewhere = [
                f.id
                for f in recipe.features
                if isinstance(f, Hole)
                and f.for_screw
                and f.for_screw == hole.for_screw
                and f.id not in group
            ]
            wanted = count if count and hole.for_screw and not elsewhere else now
            faces = [hole.on]
            if wall := instead_of_edge(recipe, hole):
                faces = [wall]
            elif hole.for_screw and (other := place.other_side(recipe.features, hole.on)):
                faces.append(other)
            found = None
            for on in faces:
                async for new in self.placed(recipe, group, on, wanted, grow=True):
                    found = new
                    break
                if found:
                    break
            if found is None:
                return None
            recipe = found
        return recipe


def instead_of_edge(recipe: Recipe, hole: Hole) -> str | None:
    """The top of an L is only the edge of its wall. Screws go through the wall, not along it."""
    body, _, side = hole.on.partition(".")
    owner = next((f for f in recipe.features if f.id == body), None)
    if not hole.for_screw or not isinstance(owner, Profile) or owner.shape != "l":
        return None
    return f"{body}.inner_wall" if side in {"top", "left", "right", "front"} else None


def along_an_edge(recipe: Recipe) -> set[str]:
    """Screw holes that run along a thin wall instead of through it."""
    holes = [f for f in recipe.features if isinstance(f, Hole)]
    return {f.id for f in holes if instead_of_edge(recipe, f)}


def lopsided(recipe: Recipe) -> set[str]:
    """Three or more screw holes in one feature that mirror in no direction: a slip of the AI."""
    layout = lay_out(recipe)
    found: set[str] = set()
    for hole in recipe.features:
        spots = layout.positions.get(hole.id, [])
        if not isinstance(hole, Hole) or not hole.for_screw or len(spots) < 3:
            continue
        middle = [sum(s[i] for s in spots) / len(spots) for i in range(3)]
        flat = [tuple(round(s[i] - middle[i], 1) for i in range(3)) for s in spots]
        axes = [i for i in range(3) if any(abs(s[i]) > 0.1 for s in flat)]
        flips = [[axis] for axis in axes] + [axes]
        same = any(
            all(
                any(
                    all(abs((-s[i] if i in flip else s[i]) - o[i]) < 0.3 for i in range(3))
                    for o in flat
                )
                for s in flat
            )
            for flip in flips
        )
        if not same:
            found.add(hole.id)
    return found


def count_if(hole: Hole, count: int) -> int | None:
    return count if hole.for_screw else None


def larger(recipe: Recipe, on: str) -> Iterator[list[Parameter]]:
    """The parameters with a larger size of this face, where the user named none."""
    sizes = place.face_size(recipe.features, on) or ("", "")
    limit = recipe.requirements.max_size
    for factor in GROW:
        for size in reversed(sizes):
            names = set(re.findall(r"[a-z_][a-z0-9_]*", size))
            first = next(
                (p for p in recipe.parameters if p.id in names and p.source != "user"), None
            )
            if first is None or limit:
                continue
            value = round(first.value * factor)
            yield [
                p.model_copy(update={"value": float(value), "max": 2000.0, "measure": None})
                if p is first
                else p
                for p in recipe.parameters
            ]


def best_place(
    scan: Scan, face: Face, on: str, bare: Recipe, hole: Hole, recipe: Recipe, count: int
) -> place.Layout | None:
    owner = next((f for f in bare.features if f.id == face.body), None)
    outward = direction(scan, face, on, owner)
    values = recipe.values()
    diameter = values.get(str(hole.diameter).strip(), 5.0)
    on_wall = on in recipe.faces.fixed
    from_face = not on_wall
    around = place.look_at_face(
        scan, face, outward, screw=hole.for_screw is not None, from_face=from_face
    )
    radius = place.room_for(hole, diameter)
    return place.best_layout(around, count, radius, gap=2 * radius + 1)


def direction(scan: Scan, face: Face, on: str, owner: Any) -> float:
    """+1 when the face looks to the positive end of its axis."""
    side = on.split(".", 1)[1]
    if side in {"right", "back", "top", "inner_floor", "inner_bottom", "inner_left"}:
        return 1.0
    if side in {"left", "front", "bottom", "inner_wall", "inner_right", "inner_top"}:
        return -1.0
    middle = (scan.low + scan.high)[face.axis] / 2
    if isinstance(owner, Block | Profile):
        return 1.0 if side in {"floor_front", "floor_back", "wall_back"} else -1.0
    return 1.0 if face.center[face.axis] >= middle else -1.0


def spread(
    layout: place.Layout, hole: str, taken: set[str]
) -> tuple[list[list[float | str]], list[Parameter]]:
    """Positions as formulas with sliders for the distances between the holes."""
    added: list[Parameter] = []

    def slider(name: str, label: str, value: float) -> str:
        names = (f"{hole[:24]}_{name}", *(f"{hole[:24]}_{name}_{i}" for i in range(2, 99)))
        new = next(n for n in names if n not in taken)
        taken.add(new)
        added.append(
            Parameter(
                id=new, label=label, value=round(value, 3), unit="mm", min=-2000, max=2000,
                source="assumed",
            )
        )  # fmt: skip
        return new

    words = hole.replace("_", " ").capitalize()
    rows = layout.rows
    middle = (rows[0] + rows[-1]) / 2
    centre = slider("height", f"{words}: distance from the middle", middle) if middle else ""
    across = [0.0] * layout.columns
    wide = ""
    if layout.columns > 1:
        pitch = 2 * layout.across / (layout.columns - 1)
        wide = slider("distance", f"{words}: distance side by side", pitch)
        across = [i - (layout.columns - 1) / 2 for i in range(layout.columns)]
    up = [0.0] * len(rows)
    high = ""
    if len(rows) > 1:
        pitch = (rows[-1] - rows[0]) / (len(rows) - 1)
        high = slider("rise", f"{words}: distance one above the other", pitch)
        up = [i - (len(rows) - 1) / 2 for i in range(len(rows))]

    def times(share: float, name: str) -> str:
        return f"{share:g} * {name}" if name and share else ""

    def joined(*parts: str) -> float | str:
        found = [part for part in parts if part]
        return " + ".join(found) if found else 0.0

    at = [[joined(times(u, wide)), joined(centre, times(v, high))] for v in up for u in across]
    return at, added
