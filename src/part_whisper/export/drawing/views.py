"""The finished solid seen from the front, from the right, from above and at an angle.

Open CASCADE finds out which edges can be seen. Its exact way is used for nearly every part. A few
shapes take it many seconds, for example a rounded edge with notches. They are drawn from fine
triangles instead.

Owner: geometry.
"""

# OCP comes without type information, so its names can't be checked.
# pyright: reportAttributeAccessIssue=false

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from functools import cached_property
from itertools import pairwise

import cadquery as cq
import numpy as np
from numpy.typing import NDArray
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.BRepLib import BRepLib
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.GeomAbs import GeomAbs_CurveType, GeomAbs_SurfaceType
from OCP.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt, gp_Vec
from OCP.HLRAlgo import HLRAlgo_Projector
from OCP.HLRBRep import (
    HLRBRep_Algo,
    HLRBRep_HLRToShape,
    HLRBRep_PolyAlgo,
    HLRBRep_PolyHLRToShape,
)

from part_whisper.export.threemf import ExportError
from part_whisper.geometry.measure import Meter

Point2 = tuple[float, float]
Array = NDArray[np.float64]

CLOSE = 1e-5
"""Two lines closer than this share of the size of the part are the same line"""
TRIANGLES = 1 / 5000
"""Largest distance between the triangles and the real surface, as a share of the size"""
_BINS = 72
"""Directions around an axis that are looked at to see how far a round face goes around"""


@dataclass(frozen=True, slots=True)
class Way:
    """A direction to look from."""

    name: str
    title: str
    toward: tuple[float, float, float]
    """From the part to the eye"""
    right: tuple[float, float, float]
    """This direction of the part points to the right on the sheet"""

    @property
    def up(self) -> tuple[float, float, float]:
        up = cq.Vector(*self.toward).cross(cq.Vector(*self.right)).normalized()
        return up.toTuple()

    def flat(self, point: cq.Vector) -> Point2:
        """Where a point of the part is on the sheet, in millimeters of the part."""
        right = cq.Vector(*self.right).normalized()
        return point.dot(right), point.dot(cq.Vector(*self.up))


FRONT = Way("front", "Front view", (0, -1, 0), (1, 0, 0))
RIGHT = Way("right", "Right side view", (1, 0, 0), (0, 1, 0))
TOP = Way("top", "Top view", (0, 0, 1), (1, 0, 0))
CORNER = Way("corner", "3D view", (1, -1, 1), (1, 1, 0))


_T = np.linspace(0, 1, 11)[1:, None]
_STEPS = np.hstack([(1 - _T) ** 3, 3 * (1 - _T) ** 2 * _T, 3 * (1 - _T) * _T**2, _T**3])
"""How much each of the four points of a Bézier piece counts, at ten places along it"""


@dataclass(slots=True)
class Stroke:
    """One line of a view. A curved one is a chain of Bézier pieces."""

    points: Array
    """n x 2. For a curve: the start, then two control points and the end of every piece."""
    curved: bool = False

    def along(self) -> Array:
        """Points on the line, close enough to find out what is near it."""
        if not self.curved:
            return self.points
        found = np.einsum("tk,pkc->ptc", _STEPS, self._pieces())
        return np.vstack([self.points[:1], found.reshape(-1, 2)])

    def _pieces(self) -> Array:
        """The four points of every Bézier piece, n x 4 x 2"""
        starts = np.arange(0, len(self.points) - 1, 3)
        return self.points[starts[:, None] + np.arange(4)]

    def ends(self) -> Array:
        """Points with the exact smallest and largest values in both directions."""
        if not self.curved:
            return self.points
        found = [self.points[::3]]
        for a, b, c, d in self._pieces():
            # A curve turns back where its speed in one direction is zero.
            for bend, slope, speed in zip(d - 3 * c + 3 * b - a, a - 2 * b + c, b - a, strict=True):
                for t in np.roots([bend, 2 * slope, speed]) if bend or slope else ():
                    if abs(t.imag) < 1e-9 and 0 < (t := t.real) < 1:
                        s = 1 - t
                        place = s**3 * a + 3 * s**2 * t * b + 3 * s * t**2 * c + t**3 * d
                        found.append(place[None])
        return np.vstack(found)


@dataclass(slots=True)
class Round:
    """Something round in the part: a hole, a pillar, or half of one."""

    low: cq.Vector
    high: cq.Vector
    """The two ends of its axis"""
    radius: float
    directions: Array
    """Where its round face is, seen from the axis, n x 3. An open side is left out."""


@dataclass(slots=True)
class Cross:
    """The centre of something round that is seen as a circle."""

    middle: Point2
    radius: float
    sides: tuple[bool, bool, bool, bool]
    """Does the circle go around on the right, above, on the left and below?"""


@dataclass
class View:
    way: Way
    visible: list[Stroke] = field(default_factory=list)
    hidden: list[Stroke] = field(default_factory=list)
    smooth: list[Stroke] = field(default_factory=list)
    """Edges without a corner, such as the border of a rounding"""
    crosses: list[Cross] = field(default_factory=list)
    axes: list[Array] = field(default_factory=list)
    """Centre lines of round things that are seen from the side, 2 x 2"""
    rings: list[tuple[Point2, float]] = field(default_factory=list)
    """Circles on which holes lie"""

    @cached_property
    def box(self) -> tuple[float, float, float, float]:
        """Left, bottom, right and top of everything that can be seen."""
        strokes = [stroke.ends() for stroke in (*self.visible, *self.smooth)]
        points = np.vstack(strokes) if strokes else np.zeros((1, 2))
        (left, bottom), (right, top) = points.min(axis=0), points.max(axis=0)
        return float(left), float(bottom), float(right), float(top)


TOO_MANY = "This part has too many sizes for a drawing on one page."
NO_VIEWS = (
    "The PDF drawing could not be made, because the lines of this part can't be found. "
    "Change a size a little and try again, or save the STEP file."
)


def look(meter: Meter, ways: Sequence[Way]) -> list[View]:
    """The views of a finished part. Raises ExportError when they can't be drawn."""
    solid, low, high = meter.solid, meter.low, meter.high
    size = (high - low).Length
    triangles: list[cq.Shape] = []  # made only when they are needed

    def exact(way: Way) -> View:
        return _view(way, _exact(solid, way), size)

    def close(way: Way) -> View:
        if not triangles:
            triangles.append(_with_triangles(solid, size * TRIANGLES))
        return _view(way, _from_triangles(triangles[0], way), size)

    views = []
    for way in ways:
        tries = [(exact, 1e-4), (close, 3 * TRIANGLES)]
        if _is_hard(meter, way):
            tries.reverse()
        for make, share in tries:
            view = make(way)
            if way is CORNER or _fits(view, low, high, share):
                views.append(view)
                break
        else:
            raise ExportError(NO_VIEWS, "no_drawing")  # better than a wrong outline
    return views


def _is_hard(meter: Meter, way: Way) -> bool:
    """A rounded edge with a cut through it takes the exact way many seconds, seen from its side."""
    toward = cq.Vector(*way.toward)
    easy = {
        GeomAbs_SurfaceType.GeomAbs_Plane,
        GeomAbs_SurfaceType.GeomAbs_Cylinder,
        GeomAbs_SurfaceType.GeomAbs_Cone,
    }
    return any(
        not BRep_Tool.Degenerated_s(edge.wrapped) and edge.geomType() not in {"LINE", "CIRCLE"}
        for surface in meter.surfaces
        if surface.kind not in easy and not _along(surface.axis, toward)
        for edge in surface.edges
    )


def _along(axis: cq.Vector, way: cq.Vector) -> bool:
    return axis.Length > 0.5 and axis.cross(way).Length < 1e-6


def _fits(view: View, low: cq.Vector, high: cq.Vector, share: float) -> bool:
    """Does the view have the outer size of the part? If not, lines are missing."""
    near = max((high - low).Length * share, 1e-4)
    ends = [view.way.flat(low), view.way.flat(high)]
    wanted = (*map(min, *ends), *map(max, *ends))
    return all(abs(a - b) < near for a, b in zip(view.box, wanted, strict=True))


Shapes = tuple[list[cq.Shape], list[cq.Shape], list[cq.Shape]]
"""What can be seen, what is hidden, and smooth edges that can be seen"""


def _projector(way: Way) -> HLRAlgo_Projector:
    return HLRAlgo_Projector(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(*way.toward), gp_Dir(*way.right)))


def _exact(solid: cq.Shape, way: Way) -> Shapes:
    search = HLRBRep_Algo()
    search.Add(solid.wrapped, 0)
    search.Projector(_projector(way))
    search.Update()
    search.Hide()
    return _sorted_out(HLRBRep_HLRToShape(search))


def _with_triangles(solid: cq.Shape, tolerance: float) -> cq.Shape:
    copy = solid.copy()  # the triangles of the 3D view stay as they are
    BRepMesh_IncrementalMesh(copy.wrapped, tolerance, False, 0.25, True)
    return copy


def _from_triangles(solid: cq.Shape, way: Way) -> Shapes:
    search = HLRBRep_PolyAlgo()
    search.Load(solid.wrapped)
    search.Projector(_projector(way))
    search.Update()
    found = HLRBRep_PolyHLRToShape()
    found.Update(search)
    return _sorted_out(found)


def _sorted_out(found: HLRBRep_HLRToShape | HLRBRep_PolyHLRToShape) -> Shapes:
    def shapes(*compounds: object) -> list[cq.Shape]:
        kept = []
        for compound in compounds:
            if compound is not None and not compound.IsNull():
                BRepLib.BuildCurves3d_s(compound)
                kept.append(cq.Shape(compound))
        return kept

    return (
        shapes(found.VCompound(), found.OutLineVCompound()),
        shapes(found.HCompound(), found.OutLineHCompound()),
        shapes(found.Rg1LineVCompound()),
    )


# --------------------------------------------------------------------------- lines


@dataclass(slots=True)
class _Lines:
    """The edges of one kind. Pieces of one straight line or circle are kept together, so that
    dashes on top of each other can't fill their gaps."""

    near: float
    straight: dict[tuple[int, ...], list[tuple[float, float]]] = field(
        default_factory=lambda: defaultdict(list)
    )
    circles: dict[tuple[int, ...], list[tuple[float, float]]] = field(
        default_factory=lambda: defaultdict(list)
    )
    others: dict[tuple[int, ...], Stroke] = field(default_factory=dict)

    def add(self, shapes: Iterable[cq.Shape]) -> None:
        for shape in shapes:
            for edge in shape.Edges():
                self._edge(BRepAdaptor_Curve(edge.wrapped))

    def _edge(self, curve: BRepAdaptor_Curve) -> None:
        first, last = curve.FirstParameter(), curve.LastParameter()
        kind = curve.GetType()
        if kind == GeomAbs_CurveType.GeomAbs_Line:
            self._line(_flat(curve.Value(first)), _flat(curve.Value(last)))
            return
        if kind == GeomAbs_CurveType.GeomAbs_Circle:
            circle = curve.Circle()
            if abs(circle.Axis().Direction().Z()) > 1 - 1e-12:
                self._circle(circle, curve.Value(first), last - first)
                return
        points = _curve(curve, first, last)
        flat = _straight(points, self.near)
        if flat is not None:  # a circle that is seen from its side
            self._line(*flat)
            return
        key = self._key(*sorted((*points[0], *points[-1])), *points[len(points) // 2])
        self.others.setdefault(key, Stroke(points, curved=True))

    def _circle(self, circle: gp_Circ, start: gp_Pnt, turn: float) -> None:
        x, y = circle.Location().X(), circle.Location().Y()
        angle = math.atan2(start.Y() - y, start.X() - x) % math.tau
        if circle.Axis().Direction().Z() < 0:
            angle = (angle - turn) % math.tau
        key = self._key(x, y, circle.Radius())
        self.circles[key] += _in_one_turn(angle, angle + turn)

    def _key(self, *values: float) -> tuple[int, ...]:
        return tuple(round(value / (4 * self.near)) for value in values)

    def _line(self, one: Array, other: Array) -> None:
        step = other - one
        length = math.hypot(*step)
        if length < self.near:
            return
        way = step / length
        if way[0] < -1e-6 or (abs(way[0]) <= 1e-6 and way[1] < 0):
            way = -way
        across = np.array([-way[1], way[0]])
        # The direction is rounded too, so that it can be read from the key again.
        angle = round(math.atan2(way[1], way[0]) * 1e6)
        key = (angle, round(float(one @ across) / (4 * self.near)))
        ends = sorted((float(one @ way), float(other @ way)))
        self.straight[key].append((ends[0], ends[1]))

    def strokes(self, *above: _Lines) -> list[Stroke]:
        """All lines without the pieces that lie below other lines."""
        found = []
        for key, pieces in self.straight.items():
            covered = [piece for other in above for piece in _close_by(other.straight, key)]
            angle, place = key[0] / 1e6, key[1] * 4 * self.near
            way = np.array([math.cos(angle), math.sin(angle)])
            base = np.array([-way[1], way[0]]) * place
            for low, high in _without(_joined(pieces, self.near), covered, self.near):
                found.append(Stroke(np.array([base + way * low, base + way * high])))
        for key, pieces in self.circles.items():
            covered = [piece for other in above for piece in _close_by(other.circles, key)]
            x, y, radius = (value * 4 * self.near for value in key)
            slack = self.near / radius
            left = _without(_joined(pieces, slack), covered, slack)
            # A piece that ends after one turn goes on where the first one starts.
            if len(left) > 1 and left[0][0] < slack and left[-1][1] > math.tau - slack:
                first = left.pop(0)
                left[-1] = (left[-1][0], first[1] + math.tau)
            for low, high in left:
                found.append(Stroke(_arc(x, y, radius, low, high), curved=True))
        covered_keys = {key for other in above for key in other.others}
        found += [stroke for key, stroke in self.others.items() if key not in covered_keys]
        return found


def _close_by(
    pieces: dict[tuple[int, ...], list[tuple[float, float]]], key: tuple[int, ...]
) -> list[tuple[float, float]]:
    """Pieces on the same line or circle, also when the last digit of the place differs."""
    found = []
    *others, last = key
    for step in (-1, 0, 1):
        found += pieces.get((*others, last + step), [])
    return found


def _flat(point: gp_Pnt) -> Array:
    return np.array([point.X(), point.Y()])


def _curve(curve: BRepAdaptor_Curve, first: float, last: float) -> Array:
    """A curve as Bézier pieces with the same points and directions at their ends."""
    if curve.GetType() in {GeomAbs_CurveType.GeomAbs_Circle, GeomAbs_CurveType.GeomAbs_Ellipse}:
        count = max(2, math.ceil((last - first) / (math.pi / 8)))
    else:
        count = min(96, max(8, 4 * curve.NbKnots()))
    step = (last - first) / count
    points = []
    point, speed = gp_Pnt(), gp_Vec()
    for number in range(count + 1):
        curve.D1(first + step * number, point, speed)
        x, y, u, v = point.X(), point.Y(), speed.X() * step / 3, speed.Y() * step / 3
        points += [(x - u, y - v), (x, y), (x + u, y + v)]
    return np.array(points[1:-1])


def _arc(x: float, y: float, radius: float, low: float, high: float) -> Array:
    count = max(1, math.ceil((high - low) / (math.pi / 4) - 1e-6))
    step = (high - low) / count
    pull = 4 / 3 * math.tan(step / 4) * radius
    points = []
    for number in range(count + 1):
        angle = low + step * number
        u, v = math.cos(angle), math.sin(angle)
        a, b = x + u * radius, y + v * radius
        points += [(a + v * pull, b - u * pull), (a, b), (a - v * pull, b + u * pull)]
    return np.array(points[1:-1])


def _straight(points: Array, near: float) -> tuple[Array, Array] | None:
    """The two ends of a curve that looks like a straight line."""
    far = points[np.argmax(np.linalg.norm(points - points[0], axis=1))]
    step = far - points[0]
    length = math.hypot(*step)
    if length < near:
        return points[0], points[0]
    way = step / length
    if np.abs((points - points[0]) @ np.array([-way[1], way[0]])).max() > near:
        return None
    places = (points - points[0]) @ way
    return points[0] + way * places.min(), points[0] + way * places.max()


def _in_one_turn(low: float, high: float) -> list[tuple[float, float]]:
    if high - low >= math.tau - 1e-9:
        return [(0.0, math.tau)]
    if high > math.tau:
        return [(low, math.tau), (0.0, high - math.tau)]
    return [(low, high)]


def _joined(pieces: Iterable[tuple[float, float]], near: float) -> list[tuple[float, float]]:
    """Pieces that touch or overlap become one."""
    found: list[tuple[float, float]] = []
    for low, high in sorted(pieces):
        if found and low <= found[-1][1] + near:
            found[-1] = (found[-1][0], max(found[-1][1], high))
        else:
            found.append((low, high))
    return found


def _without(
    pieces: list[tuple[float, float]], covered: list[tuple[float, float]], near: float
) -> list[tuple[float, float]]:
    """What is left of the pieces beside the covered ones."""
    for low, high in _joined(covered, near):
        left = []
        for start, end in pieces:
            if high <= start or low >= end:
                left.append((start, end))
                continue
            left += [(a, b) for a, b in ((start, low), (high, end)) if b - a > near]
        pieces = left
    return pieces


def _view(way: Way, shapes: Shapes, size: float) -> View:
    near = size * CLOSE
    kinds = []
    for found in shapes:
        lines = _Lines(near)
        lines.add(found)
        kinds.append(lines)
    visible, hidden, smooth = kinds
    return View(
        way,
        visible=_chained(visible.strokes(), near),
        hidden=_chained(hidden.strokes(visible, smooth), near),
        smooth=_chained(smooth.strokes(visible), near),
    )


def _chained(strokes: list[Stroke], near: float) -> list[Stroke]:
    """Short straight pieces of a curve become one line, so that its dashes are even."""
    if len(strokes) < 2:
        return strokes
    ends: dict[tuple[int, int], list[int]] = defaultdict(list)

    def key(point: Array) -> tuple[int, int]:
        return round(point[0] / (20 * near)), round(point[1] / (20 * near))

    for number, stroke in enumerate(strokes):
        if not stroke.curved:
            ends[key(stroke.points[0])].append(number)
            ends[key(stroke.points[-1])].append(number)
    used: set[int] = set()
    found = [stroke for stroke in strokes if stroke.curved]
    for number, stroke in enumerate(strokes):
        if stroke.curved or number in used:
            continue
        used.add(number)
        chain = [stroke.points[0], stroke.points[-1]]
        for _ in range(2):  # from one end, then from the other
            while True:
                last, way = chain[-1], chain[-1] - chain[-2]
                follow = None
                for other in ends[key(last)]:
                    if other in used:
                        continue
                    one, two = strokes[other].points[0], strokes[other].points[-1]
                    if key(two) == key(last):
                        one, two = two, one
                    step = two - one
                    share = float(step @ way) / (math.hypot(*step) * math.hypot(*way))
                    if share > 0.9:
                        follow = other, two
                        break
                if follow is None:
                    break
                used.add(follow[0])
                chain.append(follow[1])
            chain.reverse()
        found.append(Stroke(np.array(chain)))
    return found


# --------------------------------------------------------------------------- round things


def round_things(meter: Meter) -> list[Round]:
    """Holes and pillars that need a centre line. A rounded edge needs none."""
    groups: list[tuple[cq.Vector, cq.Vector, float, bool, set[int], list[float]]] = []
    known = np.zeros((0, 8))  # the same as numbers, because a part may have hundreds of holes
    for surface in meter.surfaces:
        if not surface.round:
            continue
        axis, origin = surface.axis, surface.origin
        own = np.array([*axis.toTuple(), *origin.toTuple(), surface.radius, surface.outward])
        same = (
            (np.abs(known[:, 6:] - own[6:]) < 1e-3).all(axis=1)
            & (np.linalg.norm(np.cross(known[:, :3], own[:3]), axis=1) < 1e-5)
            & (np.linalg.norm(np.cross(known[:, 3:6] - own[3:6], own[:3]), axis=1) < 1e-3)
        )
        if same.any():
            group = groups[int(same.argmax())]
        else:
            group = axis, origin, surface.radius, surface.outward, set[int](), []
            groups.append(group)
            known = np.vstack([known, own])
        axis, origin, _, _, seen, places = group
        u, v = _beside(axis)
        shell = surface.adaptor
        first, last = shell.FirstUParameter(), shell.LastUParameter()
        middle = (shell.FirstVParameter() + shell.LastVParameter()) / 2
        angles = []
        for place in (first, first + 1e-3):
            away = surface.at(place, middle)[0] - origin
            angles.append(math.atan2(away.dot(v), away.dot(u)))
        turn = 1 if (angles[1] - angles[0]) % math.tau < math.pi else -1
        steps = (np.arange(2 * _BINS) + 0.5) / (2 * _BINS) * (last - first) * turn
        seen |= set((((angles[0] + steps) % math.tau) / math.tau * _BINS).astype(int).tolist())
        places += [(point - origin).dot(axis) for point in surface.border]
    found = []
    for axis, origin, radius, outward, seen, places in groups:
        filled = sorted(seen)
        gap = max(b - a for a, b in pairwise([*filled, filled[0] + _BINS]))
        # A hole may be open on one side, such as in a clip. A pillar may have notches.
        if gap <= (_BINS / 3 if outward else _BINS / 2 + 1):
            ends = origin + axis * min(places), origin + axis * max(places)
            u, v = _beside(axis)
            angles = (np.array(filled) + 0.5) / _BINS * math.tau
            ways = np.outer(np.cos(angles), u.toTuple()) + np.outer(np.sin(angles), v.toTuple())
            found.append(Round(*ends, radius, ways))
    return found


def _beside(axis: cq.Vector) -> tuple[cq.Vector, cq.Vector]:
    """Two directions across an axis."""
    side = cq.Vector(1, 0, 0) if abs(axis.x) < 0.9 else cq.Vector(0, 1, 0)
    u = axis.cross(side).normalized()
    return u, axis.cross(u)


def add_centres(view: View, things: list[Round], rings: list[list[cq.Vector]]) -> None:
    """Centre lines of everything round, and the circles on which holes lie."""
    toward = cq.Vector(*view.way.toward).normalized()
    crosses: dict[tuple[int, int], Cross] = {}
    across = np.array(view.way.right) / math.hypot(*view.way.right)
    up = np.array(view.way.up)
    lines = _Lines(1e-3)
    for thing in things:
        along = (thing.high - thing.low).normalized()
        low, high = view.way.flat(thing.low), view.way.flat(thing.high)
        if abs(along.dot(toward)) > 0.9999:
            key = round(low[0] * 100), round(low[1] * 100)
            if key not in crosses or crosses[key].radius < thing.radius:
                x, y = thing.directions @ across, thing.directions @ up
                right, above, left, below = (bool(way.max() > 0.9) for way in (x, y, -x, -y))
                crosses[key] = Cross(low, thing.radius, (right, above, left, below))
        elif abs(along.dot(toward)) < 1e-4:
            lines._line(np.array(low), np.array(high))
    view.crosses = list(crosses.values())
    view.axes = [stroke.points for stroke in lines.strokes()]
    for points in rings:
        flat = np.array([view.way.flat(point) for point in points])
        middle = flat.mean(axis=0)
        radii = np.linalg.norm(flat - middle, axis=1)
        if np.ptp(radii) < 1e-3 < radii[0]:
            view.rings.append(((float(middle[0]), float(middle[1])), float(radii[0])))
