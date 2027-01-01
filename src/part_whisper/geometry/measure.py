"""Measures the finished solid.

The record of the build only says where to look. Every number comes from the faces that are really
there. When a face is not where it should be, the nearest face that nobody else owns is measured
instead, so a wrong size shows up as a wrong number. When nothing is there, the size is missing.

Owner: geometry.
"""

# OCP comes without type information, so its names can't be checked.
# pyright: reportAttributeAccessIssue=false

from __future__ import annotations

import copy
import math
from collections.abc import Iterable
from dataclasses import dataclass, field
from itertools import pairwise
from typing import Literal

import cadquery as cq
from OCP.Bnd import Bnd_Box
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.BRepIntCurveSurface import BRepIntCurveSurface_Inter
from OCP.gp import gp_Lin
from OCP.TopAbs import TopAbs_State

from part_whisper.built_part import BuiltPart
from part_whisper.contracts import MeasuredHole, Vec3
from part_whisper.geometry.build import TrackedPart, build_part
from part_whisper.geometry.kernel import Part, PartError, _dir, _pnt, _Surface, _Tool
from part_whisper.recipe.schema import (
    Hole,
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
)

Kind = Literal["linear", "diameter", "radius", "count"]

SAME_LINE = 0.01
"""Two axes closer than this are the same axis, in mm"""
NEARBY = 3.0
"""A hole that is not in its place is looked for within this distance, in mm"""
AXES = {"x": cq.Vector(1, 0, 0), "y": cq.Vector(0, 1, 0), "z": cq.Vector(0, 0, 1)}


@dataclass(slots=True)
class Reading:
    """One measured size, with the line that shows it on the part."""

    value: float
    start: cq.Vector
    end: cq.Vector
    away: cq.Vector
    """Direction in which the line can be moved away from the part"""
    kind: Kind = "linear"
    faces: list[str] = field(default_factory=list)


class NotFound(Exception):
    """A size can't be measured. The message is written for the user."""


class Unclear(NotFound):
    """The feature is there, but its shape does not say how large the size is."""


@dataclass(slots=True)
class FoundHole:
    """A round hole in the solid, one piece of wall after the other counts as separate holes."""

    axis: cq.Vector
    origin: cq.Vector
    radius: float
    low: float
    """Where the round wall starts, along the axis from the origin"""
    high: float
    walls: list[_Surface]

    def point(self, along: float) -> cq.Vector:
        return self.origin + self.axis * along

    def offset(self, line: cq.Vector, direction: cq.Vector) -> float:
        """Distance between this axis and another line. Infinite if they are not parallel."""
        if self.axis.cross(direction).Length > 1e-3:
            return math.inf
        return (line - self.origin).cross(self.axis).Length


@dataclass(slots=True)
class Spot:
    """Where one copy of a feature really is in the finished part."""

    copy: int
    centre: cq.Vector
    axis: cq.Vector
    """For a hole, from its face into the part"""


@dataclass(slots=True)
class HoleAt(Spot):
    """A hole of the recipe that was found in the solid."""

    pieces: list[FoundHole] = field(default_factory=list)
    depth: float = 0.0
    head_diameter: float | None = None
    recess: float = 0.0
    """How deep the head sits: from the surface to the start of the narrow wall"""
    cone: bool = False
    """True when the recess is for a countersunk head"""
    through: bool = False
    open_side: bool = False
    """True when the hole breaks through the side of the part. An opening that another feature cuts
    into it on purpose does not count, such as the mouth of a clip."""


@dataclass(slots=True)
class _Drill:
    """A place where the recipe wants a round hole."""

    feature: str
    tool: _Tool
    origin: cq.Vector
    axis: cq.Vector
    radius: float
    deepest: float

    def reaches(self, hole: FoundHole) -> bool:
        """Does a hole in the solid lie where this drill went?"""
        ends = [(hole.point(t) - self.origin).dot(self.axis) for t in (hole.low, hole.high)]
        return max(ends) > -SAME_LINE and min(ends) < self.deepest - SAME_LINE


@dataclass(slots=True)
class _Frame:
    """Directions of a slot or pocket: its length, its width, and into the part."""

    origin: cq.Vector
    length: cq.Vector
    width: cq.Vector
    axis: cq.Vector

    def box(self, surfaces: Iterable[_Surface]) -> tuple[tuple[float, ...], tuple[float, ...]]:
        """Lowest and highest position of some faces in these directions."""
        plane = cq.Plane(origin=self.origin, xDir=self.length, normal=self.axis)
        faces = cq.Compound.makeCompound([surface.face for surface in surfaces])
        low, high = outer_box(faces.transformShape(plane.fG))
        return low.toTuple(), high.toTuple()


End = Literal["wall", "new", "blocked", "open", "other"]
"""What ends the free space in a slot: its own wall, a face that the recipe did not make, another
feature that stands in the way, nothing at all, or something behind the place of the wall"""


@dataclass(slots=True)
class _Gap:
    """Free space between two faces, on a straight line through a slot or pocket."""

    low: float
    high: float
    aside: float
    """Where the line lies, across its direction"""
    ends: set[End]


class Meter:
    def __init__(self, part: BuiltPart) -> None:
        tracked = part if isinstance(part, TrackedPart) else build_part(part.recipe)
        if not isinstance(tracked, TrackedPart):
            raise TypeError("the part has no record of how it was built")
        self.recipe = part.recipe
        self.solid: cq.Shape = part.solid
        self.plan: Part = tracked.plan
        self.changed = self.plan.shape is None or not self.plan.shape.isSame(self.solid)
        """True when the solid is not the one that the recipe gave, as in tests"""
        if self.changed:
            self.plan = copy.copy(tracked.plan)
            self.plan._set(self.solid)
        self.low, self.high = outer_box(self.solid)
        self.centre = (self.low + self.high) * 0.5
        self.surfaces = self.plan.surfaces()
        self.names: dict[int, list[str]] = {}
        """Names of every surface"""
        for name in self.plan.made:
            for surface in self.plan.find(name):
                self.names.setdefault(id(surface), []).append(name)
        self.free = [surface for surface in self.surfaces if id(surface) not in self.names]
        self.round_holes = self._find_holes()
        self.holes: dict[str, dict[int, HoleAt]] = self._assign_holes()

    # ---- looking for faces

    def _pieces(self, name: str) -> list[tuple[int, _Surface]]:
        """The pieces of a named face by copy. Missing ones are replaced by a face nearby."""
        try:
            found = list(self.plan.matches(name))
        except PartError as error:
            raise NotFound(str(error)) from error
        present = {number for number, _ in found}
        for original in self.plan.made[name]:
            if original.copy not in present:
                nearest = self._nearest(original)
                if nearest is not None:
                    found.append((original.copy, nearest))
        return sorted(found, key=lambda item: item[0])

    def _nearest(self, original: _Surface) -> _Surface | None:
        """A face without a name that could be this one in another place or size."""
        best: tuple[float, _Surface] | None = None
        for surface in self.free:
            if surface.kind != original.kind or surface.outward != original.outward:
                continue
            if original.flat:
                if surface.normal.dot(original.normal) < 0.9999:
                    continue
                step = surface.data[3] - original.data[3]
                if not any(
                    original.holds(point - original.normal * step) for point in surface.inner_points
                ):
                    continue
                distance = abs(step)
            elif original.round:
                if surface.axis.cross(original.axis).Length > 1e-3:
                    continue
                distance = (surface.origin - original.origin).cross(original.axis).Length
                if distance > NEARBY or not self._side_by_side(surface, original):
                    continue
                distance += abs(surface.radius - original.radius)
            else:
                continue
            if best is None or distance < best[0]:
                best = (distance, surface)
        return best[1] if best else None

    @staticmethod
    def _side_by_side(one: _Surface, other: _Surface) -> bool:
        """Do two round faces share a piece of their axis?"""
        low, high = _extent([one], other.axis)
        other_low, other_high = _extent([other], other.axis)
        return low < other_high and other_low < high

    def _flat(self, name: str) -> list[tuple[int, _Surface]]:
        pieces = self._pieces(name)
        if not pieces:
            raise NotFound(f"Nothing is left of the face “{_face_words(name)}”.")
        flat = [(number, surface) for number, surface in pieces if surface.flat]
        if not flat:
            raise NotFound(f"The face “{_face_words(name)}” is not flat.")
        return flat

    # ---- holes

    def _find_holes(self) -> list[FoundHole]:
        """All round holes in the solid, no matter what the recipe says."""
        groups: list[list[_Surface]] = []
        for surface in self.surfaces:
            if surface.round and not surface.outward:
                for group in groups:
                    first = group[0]
                    if (
                        abs(first.radius - surface.radius) < 1e-3
                        and first.axis.cross(surface.axis).Length < 1e-5
                        and (surface.origin - first.origin).cross(first.axis).Length < 1e-3
                    ):
                        group.append(surface)
                        break
                else:
                    groups.append([surface])
        holes = []
        for group in groups:
            first = group[0]
            spans = sorted(
                (*_extent([surface], first.axis, first.origin), index)
                for index, surface in enumerate(group)
            )
            while spans:
                low, high, index = spans.pop(0)
                walls = [group[index]]
                while spans and spans[0][0] < high + 1e-3:
                    _, end, index = spans.pop(0)
                    high = max(high, end)
                    walls.append(group[index])
                holes.append(FoundHole(first.axis, first.origin, first.radius, low, high, walls))
        return holes

    @staticmethod
    def _ring(hole: FoundHole, along: float, radius: float) -> list[cq.Vector]:
        side = AXES["x"] if abs(hole.axis.x) < 0.9 else AXES["y"]
        u = hole.axis.cross(side).normalized()
        v = hole.axis.cross(u)
        angles = [math.tau * (step + 0.5) / 24 for step in range(24)]
        centre = hole.point(along)
        return [centre + (u * math.cos(a) + v * math.sin(a)) * radius for a in angles]

    def _wall_angles(self, hole: FoundHole, along: float) -> set[int]:
        """Directions in which the hole has a wall at this depth."""
        return {
            number
            for number, point in enumerate(self._ring(hole, along, hole.radius))
            if any(wall.holds(point) for wall in hole.walls)
        }

    def _is_round(self, hole: FoundHole) -> bool:
        """Is there a depth at which the wall goes all the way round?"""
        spans = (w.adaptor.LastUParameter() - w.adaptor.FirstUParameter() for w in hole.walls)
        if sum(spans) < math.tau - 0.01:
            return False
        return any(
            len(self._wall_angles(hole, hole.low + (hole.high - hole.low) * share)) == 24
            for share in (0.5, 0.02, 0.98, 0.25, 0.75)
        )

    def _drills(self) -> list[_Drill]:
        """Every place where the recipe wants a round hole."""
        wanted = []
        for feature in self.recipe.features:
            face = {"hole": "wall", "boss": "hole"}.get(feature.type)
            walls = {
                surface.copy: surface
                for surface in self.plan.made.get(f"{feature.id}.{face}", ())
                if surface.round
            }
            for tool in self.plan.tools.get(feature.id, ()):
                if not tool.add and tool.copy in walls:
                    wall = walls[tool.copy]
                    deepest = _extent([wall], tool.axis, tool.origin)[1]
                    wanted.append(
                        _Drill(
                            feature.id,
                            tool,
                            tool.origin,
                            tool.axis,
                            wall.radius,
                            math.inf if tool.through else deepest,
                        )
                    )
        return wanted

    def _assign_holes(self) -> dict[str, dict[int, HoleAt]]:
        found: dict[str, dict[int, HoleAt]] = {}
        taken: set[int] = set()
        places = self._drills()
        # First the holes that are in their place, with the same diameter. Then those nearby.
        for reach, same_size in ((SAME_LINE, True), (SAME_LINE, False), (NEARBY, False)):
            missing = []
            for drill in places:
                candidates = [
                    (round(hole.offset(drill.origin, drill.axis), 3), hole)
                    for hole in self.round_holes
                    if id(hole) not in taken
                    and hole.offset(drill.origin, drill.axis) <= reach
                    and (not same_size or abs(hole.radius - drill.radius) < 1e-3)
                    and drill.reaches(hole)
                ]
                if not candidates:
                    missing.append(drill)
                    continue
                _, best = min(
                    candidates, key=lambda item: (item[0], abs(item[1].radius - drill.radius))
                )
                pieces = [
                    hole
                    for _, hole in candidates
                    if abs(hole.radius - best.radius) < 1e-3
                    and hole.offset(best.origin, best.axis) < 1e-3
                ]
                taken |= {id(piece) for piece in pieces}
                found.setdefault(drill.feature, {})[drill.tool.copy] = self._hole_at(drill, pieces)
            places = missing
        return {feature: dict(sorted(copies.items())) for feature, copies in found.items()}

    def _hole_at(self, drill: _Drill, pieces: list[FoundHole]) -> HoleAt:
        along = drill.axis
        line = pieces[0]
        base = line.origin + line.axis * (drill.origin - line.origin).dot(line.axis)
        pieces = sorted(
            pieces, key=lambda p: min((p.point(t) - base).dot(along) for t in (p.low, p.high))
        )
        first = pieces[0]
        ends = [(first.point(t) - base).dot(along) for t in (first.low, first.high)]
        start, end = min(ends), max(ends)
        wall = start
        head, start, cone = self._head(drill.feature, base, along, first.radius, start)
        middle = (first.low + first.high) / 2
        gaps = set(range(24)) - self._wall_angles(first, middle)
        outside = self._ring(first, middle, first.radius + 0.02)
        openings = [outside[gap] for gap in gaps if not self._inside(outside[gap])]
        return HoleAt(
            copy=drill.tool.copy,
            centre=base + along * start,
            axis=along,
            pieces=pieces,
            depth=end - start,
            head_diameter=head,
            recess=wall - start,
            cone=cone,
            through=self.is_through(base + along * start, along, end - start),
            open_side=bool(openings) and not self._cut_open(drill.feature, openings),
        )

    def _cut_open(self, hole: str, openings: list[cq.Vector]) -> bool:
        """Did another feature cut all of these places away? A screw hole always needs its wall."""
        feature = self.recipe.feature(hole)
        screws = {name for wish in self.recipe.requirements.screws for name in wish.holes}
        if not isinstance(feature, Hole) or feature.for_screw or hole in screws:
            return False
        cuts = [
            BRepClass3d_SolidClassifier(tool.body(self.solid).solid.wrapped)
            for name, tools in self.plan.tools.items()
            if name != hole
            for tool in tools
            if not tool.add
        ]

        def cut(point: cq.Vector) -> bool:
            for solid in cuts:
                solid.Perform(_pnt(point), 1e-7)
                if solid.State() == TopAbs_State.TopAbs_IN:
                    return True
            return False

        return all(cut(point) for point in openings)

    def _head(
        self, feature: str, base: cq.Vector, along: cq.Vector, radius: float, start: float
    ) -> tuple[float | None, float, bool]:
        """Diameter of the recess around the same axis that ends where the hole starts.

        Also returns where the recess starts, and whether it has a cone for a countersunk head.
        """
        around = []
        for surface in self.surfaces:
            owners = {name.partition(".")[0] for name in self.names.get(id(surface), ())}
            if (
                surface.flat
                or surface.outward
                or owners - {feature}
                or surface.axis.cross(along).Length > 1e-3
                or (surface.origin - base).cross(along).Length > SAME_LINE
            ):
                continue
            offsets = [vertex.Center() - base for vertex in surface.face.Vertices()]
            widest = max((o - along * o.dot(along)).Length for o in offsets)
            if widest > radius + 1e-3:
                ends = _extent([surface], along, base)
                around.append((*ends, widest, not surface.round))
        head, cone = None, False
        for low, high, widest, slanted in sorted(around, key=lambda item: -item[1]):
            if abs(high - start) < 1e-3:
                head, start, cone = max(head or 0.0, widest * 2), low, cone or slanted
        return head, start, cone

    def _inside(self, point: cq.Vector) -> bool:
        return self.plan._inside(point)

    def measured_holes(self) -> list[MeasuredHole]:
        """Every round hole of the solid, with the feature it belongs to."""
        holes = []
        owned: set[int] = set()
        for feature, copies in self.holes.items():
            for spot in copies.values():
                for number, piece in enumerate(spot.pieces):
                    owned.add(id(piece))
                    flip = piece.axis.dot(spot.axis) < 0
                    start = piece.point(piece.high if flip else piece.low)
                    length = piece.high - piece.low
                    if number == 0:
                        start, length = spot.centre, spot.depth
                    holes.append(
                        MeasuredHole(
                            feature=feature,
                            position=vec(start),
                            axis=vec(spot.axis),
                            diameter=rounded(piece.radius * 2),
                            depth=rounded(length),
                            through=self.is_through(start, spot.axis, length),
                            head_diameter=rounded(spot.head_diameter)
                            if spot.head_diameter and number == 0
                            else None,
                        )
                    )
        for piece in self.round_holes:
            heads = any(
                piece.offset(spot.centre, spot.axis) < SAME_LINE and spot.head_diameter
                for copies in self.holes.values()
                for spot in copies.values()
                if spot.head_diameter and abs(spot.head_diameter - piece.radius * 2) < 1e-2
            )
            if id(piece) in owned or heads or not self._is_round(piece):
                continue
            names = self.names.get(id(piece.walls[0]), [""])
            length = piece.high - piece.low
            start = piece.point(piece.low)
            holes.append(
                MeasuredHole(
                    feature=names[0].partition(".")[0],
                    position=vec(start),
                    axis=vec(piece.axis),
                    diameter=rounded(piece.radius * 2),
                    depth=rounded(length),
                    through=self.is_through(start, piece.axis, length),
                )
            )
        return holes

    def is_through(self, start: cq.Vector, axis: cq.Vector, length: float) -> bool:
        return not self._inside(start - axis * 0.02) and not self._inside(
            start + axis * (length + 0.02)
        )

    # ---- where the features are

    def real(self, feature: str) -> str:
        """A pattern stands for the first feature that it repeats."""
        repeated = self.plan.groups.get(feature)
        return repeated[0] if repeated else feature

    def wanted(self, feature: str) -> int:
        """How many copies the recipe asks for."""
        tools = self.plan.tools.get(self.real(feature))
        return len({tool.copy for tool in tools}) if tools else 1

    def spots(self, feature: str) -> dict[int, Spot]:
        """Where the copies of a feature are in the finished part, by number from 0."""
        feature = self.real(feature)
        recipe_feature = self.recipe.feature(feature)
        if isinstance(recipe_feature, Hole):
            return dict(self.holes.get(feature, {}))
        tools: dict[int, _Tool] = {}
        for tool in self.plan.tools.get(feature, ()):
            tools.setdefault(tool.copy, tool)
        main = {"slot": "wall", "pocket": "wall", "boss": "side", "cylinder": "side"}.get(
            recipe_feature.type
        )
        names = [
            name
            for name in self.plan.made
            if name.startswith(f"{feature}.") and (main is None or name == f"{feature}.{main}")
        ]
        pieces: dict[int, list[_Surface]] = {}
        for name in names:
            found = self._pieces(name) if main else self.plan.matches(name)
            for number, surface in found:
                pieces.setdefault(number, []).append(surface)
        spots = {}
        for number, tool in sorted(tools.items()):
            if number in pieces:
                spots[number] = Spot(number, self._middle(tool, pieces[number]), tool.axis)
        return spots

    def _middle(self, tool: _Tool, pieces: list[_Surface]) -> cq.Vector:
        """Centre of one copy, at the height where the feature starts."""
        axes = [surface for surface in pieces if surface.round]
        if axes:  # the middle between the round ends of a slot, or the axis of a pillar
            points = []
            for surface in axes:
                along = (tool.origin - surface.origin).dot(surface.axis)
                points.append(surface.origin + surface.axis * along)
            radius = max(surface.radius for surface in axes)
            points = [
                point
                for point, surface in zip(points, axes, strict=True)
                if surface.radius > radius - 1e-3
            ]
            if abs(axes[0].axis.dot(tool.axis)) > 0.999:
                low = cq.Vector(*(min(p.toTuple()[i] for p in points) for i in range(3)))
                high = cq.Vector(*(max(p.toTuple()[i] for p in points) for i in range(3)))
                return (low + high) * 0.5
        low, high = outer_box(cq.Compound.makeCompound([surface.face for surface in pieces]))
        middle = (low + high) * 0.5
        return middle + tool.axis * (tool.origin - middle).dot(tool.axis)

    # ---- the kinds of measuring

    def measure(self, measure: object, expected: float | None = None) -> Reading:
        """Measure one size. When copies differ, the one farthest from `expected` counts."""
        match measure:
            case MeasureSize():
                return self._size(measure.axis)
            case MeasureDistance():
                found = self._distance(*measure.between)
            case MeasureDiameter():
                found = self._diameter(measure.feature, measure.part)
            case MeasureRadius():
                found = self._radius(measure.feature)
            case MeasureSpacing():
                found = [self._spacing(measure.feature, measure.first, measure.second)]
            case MeasureToFace():
                found = [self._to_face(measure.feature, measure.position, measure.face)]
            case MeasureDepth():
                found = self._depth(measure.feature)
            case MeasureExtent():
                found = self._extents(measure.feature, measure.direction)
            case MeasureLeg():
                found = self._leg(measure.feature, measure.along)
            case MeasureCount():
                return self._count(measure.feature)
            case _:
                raise NotFound("This size can't be measured.")
        if expected is None:
            return found[0]
        return max(found, key=lambda reading: round(abs(reading.value - expected), 6))

    def _size(self, axis: str) -> Reading:
        low, high = self.low, self.high
        ends = {
            "x": ((low.x, low.y, low.z), (high.x, low.y, low.z), (0, -1, 0)),
            "y": ((high.x, low.y, low.z), (high.x, high.y, low.z), (1, 0, 0)),
            "z": ((low.x, low.y, low.z), (low.x, low.y, high.z), (-1, 0, 0)),
        }
        start, end, away = (cq.Vector(*point) for point in ends[axis])
        direction = AXES[axis]
        names = []
        for surface in self.surfaces:
            first, last = _extent([surface], direction)
            touches = first < start.dot(direction) + 0.01 or last > end.dot(direction) - 0.01
            sideways = surface.flat and abs(surface.normal.dot(direction)) < 0.999
            if touches and not sideways:
                names += self.names.get(id(surface), [])
        return Reading((end - start).Length, start, end, away, "linear", list(dict.fromkeys(names)))

    def _distance(self, first: str, second: str) -> list[Reading]:
        readings = []
        ones, others = self._flat(first), self._flat(second)
        for number, one in ones:
            partners = [other for copy_number, other in others if copy_number == number]
            for other in partners or [other for _, other in others[:1]]:
                if one.normal.cross(other.normal).Length > 1e-3:
                    raise NotFound(
                        f"“{_face_words(first)}” and “{_face_words(second)}” are not parallel."
                    )
                start = self._good_place(one, other)
                step = (self._on(other) - start).dot(one.normal)
                end = start + one.normal * step
                readings.append(
                    Reading(
                        abs(step), start, end, self._away(start, end), "linear", [first, second]
                    )
                )
        if len(ones) == 1 and len(others) > 1:
            return [*readings, *self._distance(second, first)]
        return readings

    @staticmethod
    def _on(surface: _Surface) -> cq.Vector:
        """A point on a flat face"""
        return surface.normal * surface.data[3]

    def _good_place(self, one: _Surface, other: _Surface) -> cq.Vector:
        """A point on one face, opposite the other face, as far to the front right as possible."""
        points = [vertex.Center() for vertex in one.face.Vertices()] + one.inner_points
        height = self._on(other)
        opposite = [
            point
            for point in points
            if other.holds(point + one.normal * (height - point).dot(one.normal))
        ]
        return max(opposite or points, key=lambda p: round(p.x - p.y, 3) + 1e-3 * p.z)

    def _away(self, start: cq.Vector, end: cq.Vector) -> cq.Vector:
        """The shortest way out of the part, at a right angle to the line."""
        along = end - start
        along = along.normalized() if along.Length > 1e-9 else cq.Vector(0, 0, 0)
        middle = (start + end) * 0.5
        low, high = self.low.toTuple(), self.high.toTuple()
        best = (math.inf, cq.Vector(0, 0, 1))
        for index, axis in enumerate(AXES.values()):
            if abs(axis.dot(along)) > 0.1:
                continue
            place = middle.toTuple()[index]
            for distance, way in ((high[index] - place, axis), (place - low[index], axis * -1)):
                # The front, right and top are seen first, so they win a tie.
                hidden = 0.0 if way.x - way.y + way.z > 0 else 0.01
                if distance + hidden < best[0]:
                    best = (distance + hidden, way)
        return best[1]

    def _across(self, centre: cq.Vector, axis: cq.Vector, radius: float, face: str) -> Reading:
        """A diameter line through a round face."""
        side = next(a for a in (AXES["x"], AXES["y"], AXES["z"]) if abs(a.dot(axis)) < 0.9)
        side = (side - axis * side.dot(axis)).normalized()
        return Reading(
            radius * 2, centre - side * radius, centre + side * radius, axis, "diameter", [face]
        )

    def _diameter(self, feature: str, part: str) -> list[Reading]:
        feature = self.real(feature)
        kind = self.recipe.feature(feature).type
        words = feature.replace("_", " ")
        if kind == "hole":
            readings = []
            for spot in self.holes.get(feature, {}).values():
                head = part == "head"
                radius = (spot.head_diameter or 0) / 2 if head else spot.pieces[0].radius
                if radius:
                    face = f"{feature}.{'head' if head else 'wall'}"
                    readings.append(self._across(spot.centre, spot.axis * -1, radius, face))
            if readings:
                return readings
            what = "head" if part == "head" else "round hole"
            raise NotFound(f"There is no {what} where “{words}” should be.")
        if part == "head":
            raise NotFound(f"“{words}” has no screw head.")
        if part == "hole":
            holes = self.holes.get(feature, {}) if kind == "boss" else {}
            if not holes:
                raise NotFound(f"There is no hole in the centre of “{words}”.")
            self._all_there(feature, len(holes), f"holes in “{words}”")
            return [
                self._across(spot.centre, spot.axis * -1, spot.pieces[0].radius, f"{feature}.hole")
                for spot in holes.values()
            ]
        names = [name for name in self.plan.made if name.startswith(f"{feature}.")]
        main = {"boss": "side", "cylinder": "side", "slot": "wall"}.get(kind)
        pieces = [
            (number, surface, name)
            for name in names
            if main is None or name == f"{feature}.{main}"
            for number, surface in self._pieces(name)
            if surface.round
        ]
        if not pieces:
            raise NotFound(f"Nothing round is left of “{words}”.")
        if main is None:  # the widest round face of a drawn body
            pieces = [max(pieces, key=lambda piece: piece[1].radius)]
        readings = []
        for _, surface, name in pieces:
            low, high = _extent([surface], surface.axis, surface.origin)
            ends = (surface.origin + surface.axis * low, surface.origin + surface.axis * high)
            # The end that is farther from the middle of the part is easier to see.
            outer = max(ends, key=lambda p: round((p - self.centre).Length, 3) + 1e-3 * p.z)
            axis = surface.axis if outer is ends[1] else surface.axis * -1
            readings.append(self._across(outer, axis, surface.radius, name))
        return readings

    def _radius(self, feature: str) -> list[Reading]:
        feature = self.real(feature)
        words = feature.replace("_", " ")
        name = f"{feature}.surface"
        if name not in self.plan.made:
            raise NotFound(f"“{words}” has no rounded edge.")
        chamfer = self.recipe.feature(feature).type == "chamfer"
        readings = []
        for _, surface in self._pieces(name):
            size = self._chamfer_size(surface) if chamfer else surface.radius
            if size <= 0:
                continue
            places = surface.samples(1) or surface.inner_points
            if not places:
                continue
            end = places[0]
            normal = surface.face.normalAt(end)
            start = end - normal * size * (1 if surface.outward or chamfer else -1)
            readings.append(Reading(size, start, end, normal, "radius", [name]))
        if not readings:
            raise NotFound(f"Nothing is left of “{words}”.")
        return readings

    def _chamfer_size(self, surface: _Surface) -> float:
        """How far a chamfer goes along the two faces it joins."""
        if surface.flat:
            # The two long neighbours lean to both sides by the same angle.
            neighbours = [
                other
                for other in self.surfaces
                if other is not surface
                and other.flat
                and any(edge.isSame(e) for edge in surface.edges for e in other.edges)
            ]
            pairs = [
                (a, b)
                for index, a in enumerate(neighbours)
                for b in neighbours[index + 1 :]
                if (a.normal + b.normal).Length > 1e-6
                and (a.normal + b.normal).normalized().dot(surface.normal) > 0.99999
            ]
            if not pairs:
                return 0.0
            a, b = pairs[0]
            edge = a.normal.cross(b.normal).normalized()
            low, high = _extent([surface], surface.normal.cross(edge))
            half = math.acos(max(-1.0, min(1.0, a.normal.dot(b.normal)))) / 2
            return (high - low) / (2 * math.cos(half)) if math.cos(half) > 1e-6 else 0.0
        low, high = _extent([surface], surface.axis)
        return high - low  # a cone at 45 degrees is as high as it is wide

    def _spot(self, feature: str, position: int) -> Spot:
        spots = self.spots(feature)
        words = self.real(feature).replace("_", " ")
        if position - 1 not in spots:
            wanted = self.wanted(feature)
            raise NotFound(
                f"“{words}” has only {wanted} positions, not {position}."
                if position > wanted
                else f"Number {position} of “{words}” is not in the finished part."
            )
        return spots[position - 1]

    def _spacing(self, feature: str, first: int, second: int) -> Reading:
        one, other = self._spot(feature, first), self._spot(feature, second)
        between = other.centre - one.centre
        flat = between - one.axis * between.dot(one.axis)
        if flat.Length > 1e-3 and one.axis.cross(other.axis).Length < 1e-3:
            between = flat
        end = one.centre + between
        names = [
            name
            for name in self.plan.made
            if name.startswith(f"{self.real(feature)}.") and self.plan.find(name)
        ]
        return Reading(
            between.Length, one.centre, end, self._away(one.centre, end), "linear", names[:1]
        )

    def _to_face(self, feature: str, position: int, face: str) -> Reading:
        spot = self._spot(feature, position)
        readings = []
        for _, surface in self._flat(face):
            step = (self._on(surface) - spot.centre).dot(surface.normal)
            end = spot.centre + surface.normal * step
            away = self._away(spot.centre, end)
            if abs(away.dot(spot.axis)) < 0.9 and abs(spot.axis.dot(surface.normal)) < 0.1:
                away = (
                    spot.axis * -1
                    if self.recipe.feature(self.real(feature)).type in {"hole", "slot", "pocket"}
                    else spot.axis
                )
            readings.append(Reading(abs(step), spot.centre, end, away, "linear", [face]))
        nearest = min(readings, key=lambda reading: reading.value)
        names = [
            name
            for name in self.plan.made
            if name.startswith(f"{self.real(feature)}.") and self.plan.find(name)
        ]
        nearest.faces = [*names[:1], face]
        return nearest

    def _depth(self, feature: str) -> list[Reading]:
        feature = self.real(feature)
        kind = self.recipe.feature(feature).type
        words = feature.replace("_", " ")
        readings = []
        if kind == "hole":
            for spot in self.holes.get(feature, {}).values():
                end = spot.centre + spot.axis * spot.depth
                readings.append(
                    Reading(
                        spot.depth,
                        spot.centre,
                        end,
                        self._away(spot.centre, end),
                        "linear",
                        [f"{feature}.wall", f"{feature}.bottom"],
                    )
                )
        elif kind in {"slot", "pocket"}:
            for start, end in self._recesses(feature).values():
                readings.append(
                    Reading(
                        (end - start).Length,
                        start,
                        end,
                        self._away(start, end),
                        "linear",
                        [f"{feature}.wall", f"{feature}.bottom"],
                    )
                )
        else:
            raise NotFound(f"“{words}” has no depth.")
        if not readings:
            raise NotFound(f"“{words}” is not in the finished part.")
        return readings

    def _recesses(self, feature: str) -> dict[int, tuple[cq.Vector, cq.Vector]]:
        """Where each copy of a slot or pocket starts and ends."""
        walls, bottoms = self._pieces(f"{feature}.wall"), self._pieces(f"{feature}.bottom")
        found = {}
        for number, spot in self.spots(feature).items():
            low, high = _extent([piece for n, piece in walls if n == number], spot.axis)
            below = [piece for n, piece in bottoms if n == number]
            if below:
                high = self._on(below[0]).dot(spot.axis)
            start = spot.centre + spot.axis * (low - spot.centre.dot(spot.axis))
            found[number] = (start, start + spot.axis * (high - low))
        return found

    def _extents(self, feature: str, direction: Literal["length", "width"]) -> list[Reading]:
        """Full length or width of every copy of a slot or pocket."""
        feature = self.real(feature)
        words = feature.replace("_", " ")
        if self.recipe.feature(feature).type not in {"slot", "pocket"}:
            raise NotFound(f"“{words}” is not a slot or a pocket.")
        name = f"{feature}.wall"
        walls = self._pieces(name)
        found = len({number for number, _ in walls})
        if not found:
            raise NotFound(f"“{words}” is not in the finished part.")
        self._all_there(feature, found, f"“{words}”")
        readings = []
        for tool in {tool.copy: tool for tool in self.plan.tools.get(feature, ())}.values():
            own = [surface for number, surface in walls if number == tool.copy]
            frame = _Frame(tool.origin, tool.side, tool.axis.cross(tool.side), tool.axis)
            made = [surface for surface in self.plan.made[name] if surface.copy == tool.copy]
            for number, layer in enumerate(self._layers(own, tool.axis)):
                gaps = self._gaps(frame, layer, made, direction)
                if not gaps and number == 0:
                    raise Unclear(
                        f"The {direction} of “{words}” can't be measured, because it runs into "
                        "another opening."
                    )
                along, across = frame.length, frame.width
                if direction == "width":
                    along, across = across, along
                start = max(frame.box(layer)[0][2], frame.box(made)[0][2])
                top = frame.origin + frame.axis * start
                for gap in gaps:
                    start = top + along * gap.low + across * gap.aside
                    readings.append(
                        Reading(
                            gap.high - gap.low,
                            start,
                            start + along * (gap.high - gap.low),
                            frame.axis * -1,
                            "linear",
                            [name],
                        )
                    )
        return readings

    def _leg(self, feature: str, along: Literal["first", "second"]) -> list[Reading]:
        """Length of every copy of a rib along one of its two faces.

        It runs from the other face to the end of the slope. Both are looked up in the solid.
        """
        feature = self.real(feature)
        words = feature.replace("_", " ")
        if self.recipe.feature(feature).type != "rib":
            raise NotFound(f"“{words}” is not a rib.")
        name = f"{feature}.slope"
        slopes = self._pieces(name)
        found = len({number for number, _ in slopes})
        if not found:
            raise NotFound(f"“{words}” is not in the finished part.")
        self._all_there(feature, found, f"“{words}”")
        readings = []
        for tool in {tool.copy: tool for tool in self.plan.tools.get(feature, ())}.values():
            own = [surface for number, surface in slopes if number == tool.copy]
            if not own:
                continue  # a copy in the same place as another one
            way, up = tool.side, tool.axis.cross(tool.side)
            up = up * (1 if own[0].normal.dot(up) > 0 else -1)
            if along == "second":
                way, up = up, way
            wall, floor = self._level(tool.origin, way), self._level(tool.origin, up)
            points = [point for surface in own for point in surface.border]
            last = max(point.dot(way) for point in points)
            ends = [point for point in points if point.dot(way) > last - 1e-3]
            if wall is None or floor is None or min(p.dot(up) for p in ends) > floor + 1e-3:
                raise Unclear(
                    f"The length of “{words}” can't be measured, because one of its ends is cut "
                    "off or covered."
                )
            end = max(ends, key=lambda p: round(p.x - p.y, 3) + 1e-3 * p.z)
            start = end - way * (last - wall)
            readings.append(
                Reading(last - wall, start, end, self._away(start, end), "linear", [name])
            )
        return readings

    def _level(self, point: cq.Vector, normal: cq.Vector) -> float | None:
        """Position of the flat face near a point that looks in this direction."""
        places = [
            surface.data[3]
            for surface in self.surfaces
            if surface.flat and surface.normal.dot(normal) > 1 - 1e-6
        ]
        nearest = min(places, key=lambda place: abs(place - point.dot(normal)), default=math.inf)
        return nearest if abs(nearest - point.dot(normal)) < NEARBY else None

    def _all_there(self, feature: str, found: int, words: str) -> None:
        """A size is not right when one of the copies is gone."""
        wanted = self.wanted(feature)
        if found < wanted:
            raise NotFound(f"The finished part has only {found} of {wanted} {words}.")

    @staticmethod
    def _layers(walls: list[_Surface], axis: cq.Vector) -> list[list[_Surface]]:
        """A slot through a hollow part has walls in every layer that it goes through."""
        layers: list[list[_Surface]] = []
        end = -math.inf
        for low, high, number in sorted(
            (*_extent([wall], axis), number) for number, wall in enumerate(walls)
        ):
            if low > end - 1e-3:
                layers.append([])
            layers[-1].append(walls[number])
            end = max(end, high)
        return layers

    def _gaps(
        self,
        frame: _Frame,
        own: list[_Surface],
        made: list[_Surface],
        direction: Literal["length", "width"],
    ) -> list[_Gap]:
        """The free space from wall to wall, like a caliper would measure it.

        The best reading comes first. The others end at faces that the recipe did not make, so they
        show what was changed. The list is empty when the walls are open toward another feature.
        """
        along, across, main, other = frame.length, frame.width, 0, 1
        if direction == "width":
            along, across, main, other = across, along, 1, 0
        made_low, made_high = frame.box(made)
        ends = []
        for left, right, first, last in zip(*frame.box(own), made_low, made_high, strict=True):
            # A wall can go on beside the slot, when it lies in one plane with another face.
            inner = max(left, first), min(right, last)
            ends.append(inner if inner[1] - inner[0] > SAME_LINE else (left, right))
        low, high = zip(*ends, strict=True)
        middle, half = (low[other] + high[other]) / 2, (high[other] - low[other]) / 2
        gaps: list[_Gap] = []
        closed: list[_Gap] = []
        for level in (0.49, 0.2, 0.8):
            height = frame.axis * (low[2] + (high[2] - low[2]) * level)
            for share in (0.0, 0.4, -0.4, 0.7, -0.7):
                gap = self._gap(
                    frame.origin + height,
                    along,
                    across,
                    middle + half * share,
                    (low[main], high[main]),
                    (made_low[main], made_high[main]),
                    own,
                )
                if gap is not None:
                    gaps.append(gap)
                    if gap.ends == {"wall"} and not self.changed:
                        return [gap]  # other lines could only show what was changed later
            closed = [gap for gap in gaps if gap.ends <= {"wall", "new", "blocked"}]
            if closed:
                break
        if not closed:  # open at the edge of the part: as far as the walls go
            closed = [gap for gap in gaps if "other" not in gap.ends]

        def quality(gap: _Gap) -> tuple[bool, bool, float]:
            return "blocked" not in gap.ends, gap.ends == {"wall"}, round(gap.high - gap.low, 4)

        closed.sort(key=quality, reverse=True)
        changed = [gap for gap in closed[1:] if "new" in gap.ends and "blocked" not in gap.ends]
        return closed[:1] + changed

    def _gap(
        self,
        base: cq.Vector,
        along: cq.Vector,
        across: cq.Vector,
        aside: float,
        walls: tuple[float, float],
        made: tuple[float, float],
        own: list[_Surface],
    ) -> _Gap | None:
        """The longest free piece of one line, between `walls`, the ends of what is left."""
        line = base + across * aside
        hits = self._hits(line, along)
        places = [-math.inf, *(place for place, _ in hits), math.inf]
        free: list[tuple[float, int]] = []
        for number, (low, high) in enumerate(pairwise(places)):
            shared = min(high, walls[1]) - max(low, walls[0])
            middle = (low + high) / 2
            outside = not math.isfinite(middle)  # before the first face, or behind the last one
            if shared > SAME_LINE and (outside or not self._inside(line + along * middle)):
                free.append((shared, number))
        if not free:
            return None
        _, number = max(free)
        gap = _Gap(*walls, aside, set())
        for index, way in ((number - 1, -1), (number, 1)):
            if not 0 <= index < len(hits):
                gap.ends.add("open")
                continue
            place, surface = hits[index]
            own_wall = any(surface is wall for wall in own)
            if own_wall or (self.changed and id(surface) not in self.names):
                gap.ends.add("wall" if own_wall else "new")
                if surface.round and not surface.outward and self._upright(surface, along, across):
                    # The line may meet a round end beside its farthest point.
                    centre = surface.origin - base
                    place = centre.dot(along) + surface.radius * way
                    gap.aside = centre.dot(across)
            else:
                behind = (place - made[way > 0]) * way > SAME_LINE
                gap.ends.add("other" if behind else "blocked")
            if way < 0:
                gap.low = place
            else:
                gap.high = place
        return gap

    @staticmethod
    def _upright(surface: _Surface, along: cq.Vector, across: cq.Vector) -> bool:
        return max(abs(surface.axis.dot(along)), abs(surface.axis.dot(across))) < 1e-6

    def _hits(self, start: cq.Vector, direction: cq.Vector) -> list[tuple[float, _Surface]]:
        """Every face that a straight line goes through, in the order of the line."""
        search = BRepIntCurveSurface_Inter()
        search.Init(self.solid.wrapped, gp_Lin(_pnt(start), _dir(direction)), 1e-7)
        hits = []
        while search.More():
            face = search.Face()
            surface = next(s for s in self.surfaces if s.face.wrapped.IsSame(face))
            hits.append((search.W(), surface))
            search.Next()
        return sorted(hits, key=lambda hit: hit[0])

    def slots(self, feature: str) -> tuple[dict[int, float], dict[int, float]]:
        """Width and depth of every copy of a slot."""
        widths = {
            number: piece.radius * 2
            for number, piece in self._pieces(f"{feature}.wall")
            if piece.round
        }
        depths = {
            number: (end - start).Length for number, (start, end) in self._recesses(feature).items()
        }
        return widths, depths

    def _count(self, feature: str) -> Reading:
        spots = self.spots(feature)
        names = [
            name
            for name in self.plan.made
            if name.startswith(f"{self.real(feature)}.") and self.plan.find(name)
        ]
        first = next(iter(spots.values()), None)
        place = first.centre if first else self.centre
        away = first.axis * -1 if first else AXES["z"]
        return Reading(float(len(spots)), place, place, away, "count", names[:1])


def _extent(
    surfaces: Iterable[_Surface], direction: cq.Vector, origin: cq.Vector | None = None
) -> tuple[float, float]:
    """Lowest and highest position of some faces along a direction."""
    base = origin.dot(direction) if origin else 0.0
    ends: list[float] = []
    for surface in surfaces:
        if surface.round and surface.axis.cross(direction).Length < 1e-6:
            # The second position on a cylinder is the distance along its axis.
            line = cq.Vector(surface.adaptor.Cylinder().Axis().Direction())
            ends += [
                surface.origin.dot(direction) + line.dot(direction) * along
                for along in (
                    surface.adaptor.FirstVParameter(),
                    surface.adaptor.LastVParameter(),
                )
            ]
        else:
            ends += [point.dot(direction) for point in surface.border]
    return min(ends) - base, max(ends) - base


def outer_box(shape: cq.Shape) -> tuple[cq.Vector, cq.Vector]:
    """Lowest and highest corner of the exact outer box.

    The triangles of the 3D view must not be used for it, because they make round parts larger.
    """
    box = Bnd_Box()
    BRepBndLib.AddOptimal_s(shape.wrapped, box, False, False)
    low, high = box.CornerMin(), box.CornerMax()
    gap = box.GetGap()
    return (
        cq.Vector(low.X() + gap, low.Y() + gap, low.Z() + gap),
        cq.Vector(high.X() - gap, high.Y() - gap, high.Z() - gap),
    )


def _face_words(name: str) -> str:
    feature, _, face = name.partition(".")
    return f"{face.replace('_', ' ')} of {feature.replace('_', ' ')}"


def rounded(value: float) -> float:
    """Without the noise of the last digits."""
    return round(value, 6) + 0.0


def vec(vector: cq.Vector) -> Vec3:
    x, y, z = (rounded(value) for value in vector.toTuple())
    return x, y, z
