"""The CAD functions behind every PartWhisper part.

This file stands alone: it uses only CadQuery and the OCP library that comes with it. The exported
CadQuery script carries the parts of this file that it needs, so the app and the script always give
the same solid. Keep it free of imports from part_whisper.

Faces are never known by number. Every feature remembers the faces it made, and a face of the
current part is recognised by lying on the same surface, on the same side, in the same place.

Owner: geometry.
"""

# OCP comes without type information, so its names can't be checked.
# pyright: reportAttributeAccessIssue=false

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Sequence
from functools import cached_property
from typing import Any

import cadquery as cq
from OCP.Bnd import Bnd_Box
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.BRepFilletAPI import BRepFilletAPI_MakeChamfer, BRepFilletAPI_MakeFillet
from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism, BRepPrimAPI_MakeRevol
from OCP.BRepTools import BRepTools
from OCP.BRepTopAdaptor import BRepTopAdaptor_FClass2d
from OCP.GeomAbs import GeomAbs_SurfaceType
from OCP.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Pnt, gp_Pnt2d, gp_Trsf, gp_Vec
from OCP.ShapeAnalysis import ShapeAnalysis_Surface
from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain
from OCP.Standard import Standard_Failure
from OCP.TopAbs import TopAbs_Orientation, TopAbs_State
from OCP.TopTools import TopTools_ListOfShape

LONGEST = 2000.0
"""Longest size and farthest position in mm"""
SHORTEST = 0.01
"""Shortest size in mm"""
MOST_COPIES = 200
"""Most copies that one feature may have"""
CLOSE = 1e-4
"""Distance in mm within which two surfaces are the same"""

Point = Sequence[float]

_AXES = {"x": cq.Vector(1, 0, 0), "y": cq.Vector(0, 1, 0), "z": cq.Vector(0, 0, 1)}
_CAD_ERRORS = (Standard_Failure, RuntimeError, ValueError)


class PartError(ValueError):
    """A part can't be built. Every {} in the text stands for one of the lengths, in mm."""

    def __init__(
        self, text: str, *lengths: float, feature: str = "", size: str = "", code: str = "bad_size"
    ) -> None:
        super().__init__(text.format(*(f"{length:g} mm" for length in lengths)))
        self.text = text
        self.lengths = lengths
        self.feature = feature
        self.size = size
        self.code = code


# --------------------------------------------------------------------------- small helpers


def _spoken(name: str) -> str:
    return f"“{name.replace('_', ' ')}”"


def _pnt(point: cq.Vector) -> gp_Pnt:
    return gp_Pnt(point.x, point.y, point.z)


def _dir(vector: cq.Vector) -> gp_Dir:
    return gp_Dir(vector.x, vector.y, vector.z)


def _sideways(axis: cq.Vector) -> cq.Vector:
    """Some direction at a right angle to an axis."""
    other = _AXES["x"] if abs(axis.x) < 0.9 else _AXES["y"]
    return (other - axis * axis.dot(other)).normalized()


def _check_size(
    feature: str, size: str, words: str, value: float, smallest: float = SHORTEST
) -> None:
    if value < smallest:
        raise PartError(
            f"The {words} of {_spoken(feature)} is {{}}. It must be at least {{}}.",
            round(value, 4),
            smallest,
            feature=feature,
            size=size,
        )
    if value > LONGEST:
        raise PartError(
            f"The {words} of {_spoken(feature)} is {{}}. The longest possible size is {{}}.",
            round(value, 4),
            LONGEST,
            feature=feature,
            size=size,
        )


def _check_places(feature: str, size: str, places: Iterable[Point]) -> None:
    if any(abs(value) > LONGEST for place in places for value in place):
        raise PartError(
            f"{_spoken(feature)} lies more than {{}} away from the middle.",
            LONGEST,
            feature=feature,
            size=size,
        )


def _whole(feature: str, size: str, value: float) -> int:
    number = round(value)
    if abs(value - number) > 1e-6 or number < 1:
        raise PartError(
            f"{_spoken(feature)} needs a whole number of copies, but the recipe gives {value:g}.",
            feature=feature,
            size=size,
            code="bad_count",
        )
    return number


# --------------------------------------------------------------------------- faces


class _Surface:
    """One face with the surface it lies on, so that it can be recognised again later."""

    def __init__(self, face: cq.Face, copy: int = 0) -> None:
        self.face = face
        self.copy = copy
        self._samples: dict[int, list[cq.Vector]] = {}
        self.adaptor = surface = BRepAdaptor_Surface(face.wrapped)
        self.kind = surface.GetType()
        point, self.normal = self.at(
            (surface.FirstUParameter() + surface.LastUParameter()) / 2,
            (surface.FirstVParameter() + surface.LastVParameter()) / 2,
        )
        self.axis = cq.Vector(0, 0, 0)
        """Direction of the axis of a round face"""
        self.origin = cq.Vector(0, 0, 0)
        """A point on the axis"""
        self.radius = 0.0
        self.outward = True
        """True on a pillar, False in a hole"""
        self.data: tuple[float, ...] = ()
        """Numbers that describe the surface. Two equal surfaces have the same numbers."""
        types = GeomAbs_SurfaceType
        if self.kind == types.GeomAbs_Plane:
            self.data = (*(self.normal * 100).toTuple(), self.normal.dot(point))
        elif self.kind == types.GeomAbs_Cylinder:
            shape = surface.Cylinder()
            self._describe(shape.Axis(), point, shape.Radius())
        elif self.kind == types.GeomAbs_Cone:
            shape = surface.Cone()
            self._describe(shape.Axis(), point, 0.0, shape.Apex(), abs(shape.SemiAngle()) * 100)
        elif self.kind == types.GeomAbs_Torus:
            shape = surface.Torus()
            self._describe(
                shape.Axis(), point, shape.MinorRadius(), shape.Location(), shape.MajorRadius()
            )
        elif self.kind == types.GeomAbs_Sphere:
            shape = surface.Sphere()
            self.origin, self.radius = cq.Vector(shape.Location()), shape.Radius()
            self.outward = (point - self.origin).dot(self.normal) > 0
            self.data = (*self.origin.toTuple(), self.radius, float(self.outward))

    def _describe(
        self,
        line: gp_Ax1,
        point: cq.Vector,
        radius: float,
        place: gp_Pnt | None = None,
        extra: float = 0.0,
    ) -> None:
        axis = cq.Vector(line.Direction())
        first = next(value for value in axis.toTuple() if abs(value) > 1e-6)
        self.axis = axis if first > 0 else axis * -1
        self.origin = cq.Vector(line.Location())
        self.radius = radius
        away = point - self.origin
        away = away - self.axis * away.dot(self.axis)
        if self.kind == GeomAbs_SurfaceType.GeomAbs_Torus and away.Length > 1e-9:
            away = point - (self.origin + away.normalized() * extra)
        self.outward = away.dot(self.normal) > 0
        fixed = self.origin - self.axis * self.origin.dot(self.axis)
        if place is not None:
            fixed = cq.Vector(place)
        self.data = (
            *(self.axis * 100).toTuple(),
            *fixed.toTuple(),
            radius,
            extra,
            float(self.outward),
        )

    @property
    def flat(self) -> bool:
        return self.kind == GeomAbs_SurfaceType.GeomAbs_Plane

    @property
    def round(self) -> bool:
        return self.kind == GeomAbs_SurfaceType.GeomAbs_Cylinder

    def at(self, u: float, v: float) -> tuple[cq.Vector, cq.Vector]:
        """Point and outward direction at a position of the surface."""
        point, along_u, along_v = gp_Pnt(), gp_Vec(), gp_Vec()
        self.adaptor.D1(u, v, point, along_u, along_v)
        if along_u.Crossed(along_v).Magnitude() < 1e-12:  # the tip of a cone or the pole of a ball
            self.adaptor.D1(u + 1e-3, v + 1e-3, gp_Pnt(), along_u, along_v)
        normal = cq.Vector(along_u.Crossed(along_v)).normalized()
        turned = self.face.wrapped.Orientation() == TopAbs_Orientation.TopAbs_REVERSED
        return cq.Vector(point), normal * (-1 if turned else 1)

    @cached_property
    def box(self) -> Bnd_Box:
        box = Bnd_Box()
        BRepBndLib.Add_s(self.face.wrapped, box)
        box.Enlarge(CLOSE)
        return box

    @cached_property
    def edges(self) -> list[cq.Edge]:
        return self.face.Edges()

    @cached_property
    def border(self) -> list[cq.Vector]:
        """Points along all edges"""
        points = []
        for edge in self.edges:
            if BRep_Tool.Degenerated_s(edge.wrapped):
                continue
            curve = BRepAdaptor_Curve(edge.wrapped)
            first, last = curve.FirstParameter(), curve.LastParameter()
            shares = (0.0, 1.0) if edge.geomType() == "LINE" else (0.0, 0.25, 0.5, 0.75, 1.0)
            points += [cq.Vector(curve.Value(first + (last - first) * t)) for t in shares]
        return points

    @cached_property
    def _borders(self) -> BRepTopAdaptor_FClass2d:
        return BRepTopAdaptor_FClass2d(self.face.wrapped, 1e-6)

    @cached_property
    def _unrolled(self) -> ShapeAnalysis_Surface:
        return ShapeAnalysis_Surface(BRep_Tool.Surface_s(self.face.wrapped))

    def _in_borders(self, place: gp_Pnt2d) -> bool:
        return self._borders.Perform(place) in (TopAbs_State.TopAbs_IN, TopAbs_State.TopAbs_ON)

    def holds(self, point: cq.Vector) -> bool:
        """Is this point, which lies on the surface, inside the borders of the face?"""
        return self._in_borders(self._unrolled.ValueOfUV(_pnt(point), 1e-6))

    def touches(self, point: cq.Vector) -> bool:
        """Is this point, which may lie anywhere, on the face?"""
        if self.box.IsOut(_pnt(point)):
            return False
        return cq.Vertex.makeVertex(*point.toTuple()).distance(self.face) < CLOSE

    def places(self, density: int = 4) -> list[tuple[float, float]]:
        """Positions on the surface that lie inside the face, in an even grid."""
        u0, u1, v0, v1 = BRepTools.UVBounds_s(self.face.wrapped)
        grid = [(i + 0.5) / density for i in range(density)]
        spread = [(u0 + (u1 - u0) * i, v0 + (v1 - v0) * j) for i in grid for j in grid]
        return [(u, v) for u, v in spread if self._in_borders(gp_Pnt2d(u, v))]

    def samples(self, density: int = 4) -> list[cq.Vector]:
        if density not in self._samples:
            self._samples[density] = [self.at(u, v)[0] for u, v in self.places(density)]
        return self._samples[density]

    @cached_property
    def rim(self) -> list[cq.Vector]:
        """Points just inside the edges. They also find narrow faces that the grid misses."""
        points = []
        for edge in self.edges:
            if BRep_Tool.Degenerated_s(edge.wrapped):
                continue
            curve = BRepAdaptor_Curve(edge.wrapped)
            first, last = curve.FirstParameter(), curve.LastParameter()
            for share in (0.17, 0.5, 0.83):
                spot, along = gp_Pnt(), gp_Vec()
                curve.D1(first + (last - first) * share, spot, along)
                place = self._unrolled.ValueOfUV(spot, 1e-6)
                normal = self.at(place.X(), place.Y())[1]
                sideways = normal.cross(cq.Vector(along))
                if sideways.Length > 1e-9:
                    step = sideways.normalized() * SHORTEST
                    points += [cq.Vector(spot) + step, cq.Vector(spot) - step]
        return [point for point in points if self.holds(point)]

    @property
    def inner_points(self) -> list[cq.Vector]:
        """Some points inside the face, never none"""
        return self.samples() or self.rim or self.samples(16)

    def same_surface(self, other: _Surface) -> bool:
        if self.kind != other.kind:
            return False
        if self.data and other.data:
            return all(abs(a - b) < CLOSE for a, b in zip(self.data, other.data, strict=True))
        return any(other.touches(point) for point in self.inner_points)

    def overlaps(self, other: _Surface) -> bool:
        """Do two faces on the same surface share some area?"""
        if self.box.IsOut(other.box):
            return False
        for density in (1, 4, 0, 16):  # from fast to thorough
            mine, theirs = (
                surface.samples(density) if density else surface.rim for surface in (self, other)
            )
            if any(other.holds(p) for p in mine) or any(self.holds(p) for p in theirs):
                return True
        return False

    def frame(self) -> tuple[cq.Vector, cq.Vector, cq.Vector]:
        """Centre, U and V of a flat face. U and V point in the positive direction of the axes."""
        sizes = {name: abs(self.normal.dot(axis)) for name, axis in _AXES.items()}
        facing = max("zyx", key=lambda name: sizes[name] + (1e-6 if name == "z" else 0.0))
        first, second = {"x": ("y", "z"), "y": ("x", "z"), "z": ("x", "y")}[facing]
        u = (_AXES[first] - self.normal * self.normal.dot(_AXES[first])).normalized()
        v = self.normal.cross(u)
        v = v if v.dot(_AXES[second]) > 0 else v * -1
        plane = cq.Plane(origin=(0, 0, 0), xDir=u, normal=u.cross(v))
        box = self.face.transformShape(plane.fG).BoundingBox()
        return plane.toWorldCoords(box.center), u, v


def _outward_faces(solid: cq.Shape, wanted: Iterable[Any]) -> list[cq.Face]:
    """The faces of a solid that are the wanted ones, turned so that they look outward."""
    wanted = list(wanted)
    return [face for face in solid.Faces() if any(face.wrapped.IsSame(other) for other in wanted)]


# --------------------------------------------------------------------------- drawing bodies


class _Body:
    """A solid and the faces it was made with, by name."""

    def __init__(self, solid: cq.Shape, faces: dict[str, list[cq.Face]]) -> None:
        self.solid = solid
        self.faces = faces

    def moved(self, move: gp_Trsf) -> _Body:
        transform = BRepBuilderAPI_Transform(self.solid.wrapped, move, True)
        solid = cq.Shape.cast(transform.Shape())
        return _Body(
            solid,
            {
                name: _outward_faces(solid, [transform.ModifiedShape(f.wrapped) for f in faces])
                for name, faces in self.faces.items()
            },
        )


class _Drawing:
    """A closed outline in a plane. Every line keeps the name of the face it will make."""

    def __init__(self, feature: str, start: cq.Vector) -> None:
        self.feature = feature
        self.start = self.last = start
        self.lines: list[tuple[str, cq.Edge]] = []

    def line(self, name: str, to: cq.Vector) -> _Drawing:
        if (to - self.last).Length > 1e-6:
            self.lines.append((name, cq.Edge.makeLine(self.last, to)))
            self.last = to
        return self

    def arc(self, name: str, via: cq.Vector, to: cq.Vector) -> _Drawing:
        chord, first = to - self.last, via - self.last
        if chord.Length < 1e-6 or (via - to).Length < 1e-6 or first.Length < 1e-6:
            raise PartError(
                f"An arc in the outline of {_spoken(self.feature)} starts, bends and ends in the "
                "same place.",
                feature=self.feature,
                size="outline",
                code="bad_outline",
            )
        if chord.cross(first).Length < 1e-6 * chord.Length:
            if first.dot(via - to) < 0:
                return self.line(name, to)
            raise PartError(
                f"An arc in the outline of {_spoken(self.feature)} has its three points in one "
                "line, with the middle one outside.",
                feature=self.feature,
                size="outline",
                code="bad_outline",
            )
        self.lines.append((name, cq.Edge.makeThreePointArc(self.last, via, to)))
        self.last = to
        return self

    def face(self, closing: str) -> cq.Face:
        self.line(closing, self.start)
        problem = PartError(
            f"The outline of {_spoken(self.feature)} crosses itself or has no area.",
            feature=self.feature,
            size="outline",
            code="bad_outline",
        )
        try:
            wire = cq.Wire.assembleEdges([edge for _, edge in self.lines])
            face = cq.Face.makeFromWires(wire)
        except _CAD_ERRORS as error:
            raise problem from error
        if not face.isValid() or face.Area() < 1e-6:
            raise problem
        return face

    def name_of(self, edge: cq.Edge) -> str:
        middle = edge.positionAt(0.5)
        return min(self.lines, key=lambda line: (line[1].positionAt(0.5) - middle).Length)[0]

    def push(self, closing: str, along: cq.Vector, start: str, end: str) -> _Body:
        """The outline pushed along a straight line."""
        face = self.face(closing)
        prism = BRepPrimAPI_MakePrism(face.wrapped, along.wrapped)
        solid = cq.Shape.cast(prism.Shape())
        made: dict[str, list[Any]] = {start: [prism.FirstShape()], end: [prism.LastShape()]}
        for edge in face.Edges():
            made.setdefault(self.name_of(edge), []).extend(prism.Generated(edge.wrapped))
        return _Body(solid, {name: _outward_faces(solid, made[name]) for name in made})

    def turn(
        self, closing: str, origin: cq.Vector, axis: cq.Vector, degrees: float = 360.0
    ) -> _Body:
        """The outline turned around an axis. Faces are found by a point that lies on them."""
        face = self.face(closing)
        line = gp_Ax1(_pnt(origin), _dir(axis))
        full = degrees > 360.0 - 1e-9
        revolution = (
            BRepPrimAPI_MakeRevol(face.wrapped, line)
            if full
            else BRepPrimAPI_MakeRevol(face.wrapped, line, math.radians(degrees))
        )
        solid = cq.Shape.cast(revolution.Shape())
        half = gp_Trsf()
        half.SetRotation(line, math.radians(degrees / 2))
        made: dict[str, list[cq.Face]] = {}
        left = [_Surface(f) for f in solid.Faces()]
        for name, edge in self.lines:
            point = cq.Vector(_pnt(edge.positionAt(0.5)).Transformed(half))
            distance = (point - origin).cross(axis).Length
            if distance > 1e-6:
                found = [surface for surface in left if surface.touches(point)]
                made.setdefault(name, []).extend(surface.face for surface in found)
                left = [surface for surface in left if surface not in found]
        if not full:
            made["start"] = _outward_faces(solid, [revolution.FirstShape()])
            made["end"] = _outward_faces(solid, [revolution.LastShape()])
        return _Body(solid, made)


def _round_body(
    feature: str,
    origin: cq.Vector,
    axis: cq.Vector,
    steps: Sequence[tuple[str, float, float]],
    cap: str,
) -> _Body:
    """A body turned around an axis. Each step is a line to (face name, radius, position)."""
    side = _sideways(axis)
    drawing = _Drawing(feature, origin + axis * steps[0][2])
    for name, radius, position in steps:
        drawing.line(name, origin + side * radius + axis * position)
    drawing.line(cap, origin + axis * steps[-1][2])
    return drawing.turn("", origin, axis)


class _Tool:
    """A body that a feature adds or cuts at one place. Patterns move it to other places."""

    def __init__(
        self,
        add: bool,
        make: Callable[[float], _Body],
        origin: cq.Vector,
        axis: cq.Vector,
        copy: int = 0,
        through: bool = False,
        move: gp_Trsf | None = None,
        side: cq.Vector | None = None,
    ) -> None:
        self.add = add
        self.make = make
        """Makes the body. Its argument is the length that goes through the whole part."""
        self.first_origin = origin
        self.first_axis = axis
        self.first_side = side or _sideways(axis)
        self.copy = copy
        self.through = through
        self.move = move

    @property
    def origin(self) -> cq.Vector:
        """Where the feature starts, for example the centre of a hole on its face."""
        if self.move is None:
            return self.first_origin
        return cq.Vector(_pnt(self.first_origin).Transformed(self.move))

    @property
    def axis(self) -> cq.Vector:
        """Direction of the feature, for a hole from its face into the part."""
        if self.move is None:
            return self.first_axis
        return cq.Vector(_dir(self.first_axis).Transformed(self.move))

    @property
    def side(self) -> cq.Vector:
        """Direction of the length of a slot or pocket, at a right angle to the axis."""
        if self.move is None:
            return self.first_side
        return cq.Vector(_dir(self.first_side).Transformed(self.move))

    def body(self, part: cq.Shape | None) -> _Body:
        length = 1.0
        if self.through and part is not None:
            box = part.BoundingBox()
            corners = [
                cq.Vector(x, y, z)
                for x in (box.xmin, box.xmax)
                for y in (box.ymin, box.ymax)
                for z in (box.zmin, box.zmax)
            ]
            length = max(1.0, 1.0 + max((c - self.origin).dot(self.axis) for c in corners))
        body = self.make(length)
        return body if self.move is None else body.moved(self.move)

    def moved(self, move: gp_Trsf, copy: int) -> _Tool:
        both = move if self.move is None else move.Multiplied(self.move)
        return _Tool(
            self.add,
            self.make,
            self.first_origin,
            self.first_axis,
            copy,
            self.through,
            both,
            self.first_side,
        )

    def same_place(self, other: _Tool) -> bool:
        """Is this a copy that lands exactly on another one, such as a mirrored middle hole?"""
        if (self.origin - other.origin).Length > CLOSE or (self.axis - other.axis).Length > 1e-6:
            return False
        if self.through or other.through:
            return True
        middles = [cq.Shape.centerOfMass(tool.body(None).solid) for tool in (self, other)]
        return (middles[0] - middles[1]).Length < CLOSE


# --------------------------------------------------------------------------- the part


class Part:
    """A part that grows feature by feature. Faces are called "<feature>.<face>"."""

    def __init__(self, tidy: bool = True) -> None:
        self.shape: cq.Shape | None = None
        self.notes: list[tuple[str, PartError]] = []
        """What the user should know, as (feature, text). Nothing here stops the part."""
        self.order: list[str] = []
        self.made: dict[str, list[_Surface]] = {}
        """Every face as its own feature made it, before anything was cut away"""
        self.tools: dict[str, list[_Tool]] = {}
        self.rounds: dict[str, tuple[list[tuple[str, ...]], float, bool]] = {}
        self.groups: dict[str, list[str]] = {}
        """Which features a pattern repeats"""
        self.tidy = tidy
        self._steps: list[tuple[Any, ...]] = []
        """Every step again, to build the part without some of its roundings"""
        self._split = ""
        """The feature after which the part was no longer one piece"""
        self._current: list[_Surface] | None = None
        self._found: dict[str, list[tuple[int, _Surface]]] = {}
        self._test: BRepClass3d_SolidClassifier | None = None

    # ---- looking at the part

    def _solid(self) -> cq.Shape:
        if self.shape is None:
            raise PartError("The part has no body yet.", code="no_body")
        return self.shape

    def _set(self, shape: cq.Shape) -> None:
        self.shape = shape
        self._current = None
        self._found = {}
        self._test = None

    def surfaces(self) -> list[_Surface]:
        if self._current is None:
            self._current = [_Surface(face) for face in self._solid().Faces()]
        return self._current

    def matches(self, name: str) -> list[tuple[int, _Surface]]:
        """What is left of a named face in the current part, with the number of its copy."""
        if name not in self.made:
            feature, _, face = name.partition(".")
            raise PartError(
                f"{_spoken(feature)} has no face called “{face}”.",
                feature=feature,
                code="unknown_face",
            )
        if name not in self._found:
            self._found[name] = [
                (original.copy, surface)
                for original in self.made[name]
                for surface in self.surfaces()
                if surface.same_surface(original) and surface.overlaps(original)
            ]
        return self._found[name]

    def find(self, name: str) -> list[_Surface]:
        """What is left of a named face in the current part. Each piece comes once."""
        return list(dict.fromkeys(surface for _, surface in self.matches(name)))

    def _flat_faces(self, feature: str, size: str, name: str) -> list[_Surface]:
        """A named flat face as its own feature made it, to place something on it."""
        self.matches(name)  # refuses a name that does not exist
        faces = self.made[name]
        if not faces or not all(face.flat for face in faces):
            raise PartError(
                f"{_spoken(feature)} needs a flat face, but “{name}” is not flat.",
                feature=feature,
                size=size,
                code="face_not_flat",
            )
        return faces

    def _note(self, feature: str, code: str, text: str, *lengths: float, size: str = "") -> None:
        self.notes.append(
            (feature, PartError(text, *lengths, feature=feature, size=size, code=code))
        )

    # ---- adding and cutting

    def _join(self, add: bool, bodies: list[cq.Shape]) -> cq.Shape:
        if self.shape is None and len(bodies) == 1:
            return bodies[0]
        old = [self.shape] if self.shape is not None else [bodies.pop(0)]
        operation = BRepAlgoAPI_Fuse() if add else BRepAlgoAPI_Cut()
        for setter, shapes in ((operation.SetArguments, old), (operation.SetTools, bodies)):
            items = TopTools_ListOfShape()
            for shape in shapes:
                items.Append(shape.wrapped)
            setter(items)
        operation.SetRunParallel(True)
        operation.Build()
        if not operation.IsDone() or operation.Shape().IsNull():
            raise PartError("The shapes can't be joined.", code="cad_failed")
        return self._tidied(cq.Shape.cast(operation.Shape()))

    def _tidied(self, shape: cq.Shape) -> cq.Shape:
        """Merge faces that lie in one plane, and unpack a collection that holds one solid."""
        if self.tidy:
            try:
                upgrade = ShapeUpgrade_UnifySameDomain(shape.wrapped, True, True, True)
                upgrade.AllowInternalEdges(False)
                upgrade.Build()
                shape = cq.Shape.cast(upgrade.Shape())
            except _CAD_ERRORS:
                pass
        solids = shape.Solids()
        return solids[0] if len(solids) == 1 else shape

    def _apply(self, feature: str, tools: list[_Tool]) -> None:
        """Add and cut the bodies of one feature, and remember their faces."""
        self._steps.append(("tools", feature, tools))
        before = self.shape.Volume() if self.shape is not None else 0.0
        for add in (True, False):
            bodies = [(tool, tool.body(self.shape)) for tool in tools if tool.add is add]
            if not bodies:
                continue
            try:
                self._set(self._join(add, [body.solid for _, body in bodies]))
            except _CAD_ERRORS as error:
                raise PartError(
                    f"{_spoken(feature)} can't be joined with the rest of the part. "
                    "Try slightly different sizes.",
                    feature=feature,
                    code="cad_failed",
                ) from error
            for tool, body in bodies:
                for name, faces in body.faces.items():
                    if not name:
                        continue
                    known = self.made.setdefault(f"{feature}.{name}", [])
                    for face in faces:
                        if not add:  # the material is on the other side of a cut
                            face = cq.Face(face.wrapped.Reversed())
                        known.append(_Surface(face, tool.copy))
        pieces = len(self._solid().Solids())
        if not pieces:
            raise PartError(
                f"Nothing is left of the part after {_spoken(feature)}.",
                feature=feature,
                code="empty",
            )
        self._split = "" if pieces == 1 else (self._split or feature)
        if abs(self._solid().Volume() - before) < 1e-6:
            self._note(
                feature, "no_effect", f"{_spoken(feature)} does not change the part where it is."
            )

    def _feature(self, feature: str, tools: list[_Tool]) -> None:
        self.order.append(feature)
        self.tools[feature] = tools
        self._apply(feature, tools)

    # ---- bodies

    def block(self, name: str, size: Point, at: Point = (0, 0, 0), operation: str = "add") -> None:
        """A box. `at` is the centre of its bottom."""
        for words, value in zip(("width", "depth", "height"), size, strict=True):
            _check_size(name, "size", words, value)
        _check_places(name, "at", [at])
        x, y, z = (float(value) for value in size)
        base = cq.Vector(*at)

        def make(_: float) -> _Body:
            corner = base + cq.Vector(-x / 2, -y / 2, 0)
            drawing = _Drawing(name, corner)
            drawing.line("front", corner + cq.Vector(x, 0, 0))
            drawing.line("right", corner + cq.Vector(x, y, 0))
            drawing.line("back", corner + cq.Vector(0, y, 0))
            return drawing.push("left", cq.Vector(0, 0, z), "bottom", "top")

        self._feature(name, [_Tool(operation == "add", make, base, _AXES["z"])])

    def cylinder(
        self,
        name: str,
        diameter: float,
        length: float,
        axis: str = "z",
        at: Point = (0, 0, 0),
        operation: str = "add",
    ) -> None:
        """A round bar or disc. `at` is the centre of the bottom of its outer box."""
        _check_size(name, "diameter", "diameter", diameter)
        _check_size(name, "length", "length", length)
        _check_places(name, "at", [at])
        direction = _AXES[axis]
        start = cq.Vector(*at)
        if axis != "z":
            start = start + cq.Vector(0, 0, diameter / 2) - direction * (length / 2)
        first, last = {"x": ("left", "right"), "y": ("front", "back"), "z": ("bottom", "top")}[axis]
        steps = [(first, diameter / 2, 0.0), ("side", diameter / 2, length)]
        self._feature(
            name,
            [
                _Tool(
                    operation == "add",
                    lambda _: _round_body(name, start, direction, steps, last),
                    start,
                    direction,
                )
            ],
        )

    def profile(
        self,
        name: str,
        shape: str,
        width: float,
        depth: float,
        height: float,
        thickness: float,
        at: Point = (0, 0, 0),
    ) -> None:
        """An L, U or T profile. `at` is the centre of the bottom of its outer box."""
        sizes = {"width": width, "depth": depth, "height": height, "thickness": thickness}
        for size, value in sizes.items():
            _check_size(name, size, size, value)
        _check_places(name, "at", [at])
        t, x, y = thickness, width / 2, depth / 2
        room = {"l": depth - t, "u": width - 2 * t, "t": depth - t}[shape]
        if min(room, height - t) < SHORTEST:
            raise PartError(
                f"The walls of {_spoken(name)} are {{}} thick. That is too thick for its size.",
                t,
                feature=name,
                size="thickness",
            )
        # (face name, end of its line), seen from the side for l and t and from the front for u
        outlines: dict[str, tuple[Point, tuple[tuple[str, Point], ...]]] = {
            "l": (
                (y, 0),
                (
                    ("back", (y, height)),
                    ("top", (y - t, height)),
                    ("inner_wall", (y - t, t)),
                    ("inner_floor", (-y, t)),
                    ("front", (-y, 0)),
                ),
            ),
            "u": (
                (x, 0),
                (
                    ("right", (x, height)),
                    ("top_right", (x - t, height)),
                    ("inner_right", (x - t, t)),
                    ("inner_floor", (t - x, t)),
                    ("inner_left", (t - x, height)),
                    ("top_left", (-x, height)),
                    ("left", (-x, 0)),
                ),
            ),
            "t": (
                (y, 0),
                (
                    ("back", (y, t)),
                    ("floor_back", (t / 2, t)),
                    ("wall_back", (t / 2, height)),
                    ("top", (-t / 2, height)),
                    ("wall_front", (-t / 2, t)),
                    ("floor_front", (-y, t)),
                    ("front", (-y, 0)),
                ),
            ),
        }
        start, lines = outlines[shape]
        base = cq.Vector(*at)
        from_front = shape == "u"

        def place(point: Point) -> cq.Vector:
            a, b = point
            return base + (cq.Vector(a, -y, b) if from_front else cq.Vector(-x, a, b))

        def make(_: float) -> _Body:
            drawing = _Drawing(name, place(start))
            for face, end in lines:
                drawing.line(face, place(end))
            if from_front:
                return drawing.push("bottom", cq.Vector(0, depth, 0), "front", "back")
            return drawing.push("bottom", cq.Vector(width, 0, 0), "left", "right")

        self._feature(name, [_Tool(True, make, base, _AXES["z"])])

    def _outline(
        self,
        name: str,
        start: Point,
        segments: Sequence[Sequence[Any]],
        place: Callable[[float, float], cq.Vector],
    ) -> tuple[_Drawing, str]:
        """Segments are ("line", to) or ("arc", via, to). They make edge_1, edge_2 and so on."""
        _check_places(name, "outline", [start, *(p for s in segments for p in s[1:])])
        drawing = _Drawing(name, place(*start))
        for number, (kind, *points) in enumerate(segments, 1):
            if kind == "arc":
                drawing.arc(f"edge_{number}", place(*points[0]), place(*points[1]))
            else:
                drawing.line(f"edge_{number}", place(*points[0]))
        return drawing, f"edge_{len(segments) + 1}"

    def extrude(
        self,
        name: str,
        plane: str,
        start: Point,
        segments: Sequence[Sequence[Any]],
        length: float,
        offset: float = 0.0,
        operation: str = "add",
    ) -> None:
        """An outline in the plane xy, xz or yz, pushed along the third axis."""
        _check_size(name, "length", "length", length)
        _check_places(name, "offset", [(offset,)])
        first, second = _AXES[plane[0]], _AXES[plane[1]]
        third = _AXES[({*"xyz"} - {*plane}).pop()]

        def make(_: float) -> _Body:
            drawing, closing = self._outline(
                name, start, segments, lambda a, b: first * a + second * b + third * offset
            )
            return drawing.push(closing, third * length, "start", "end")

        self._feature(name, [_Tool(operation == "add", make, third * offset, third)])

    def revolve(
        self,
        name: str,
        axis: str,
        start: Point,
        segments: Sequence[Sequence[Any]],
        angle: float = 360.0,
        operation: str = "add",
    ) -> None:
        """An outline of (radius, position on the axis), turned around an axis.

        A part of a turn starts at the next axis (X for Z, Y for X, Z for Y) and goes to the left
        when you look against the axis.
        """
        if not 0.1 <= angle <= 360.0:
            raise PartError(
                f"The angle of {_spoken(name)} is {angle:g}°. It must lie between 0.1° and 360°.",
                feature=name,
                size="angle",
            )
        if min(start[0], *(point[0] for s in segments for point in s[1:])) < -1e-9:
            raise PartError(
                f"The outline of {_spoken(name)} crosses its own axis.",
                feature=name,
                size="outline",
                code="bad_outline",
            )
        direction = _AXES[axis]
        outward = _AXES[{"z": "x", "x": "y", "y": "z"}[axis]]
        middle = cq.Vector(0, 0, 0)

        def make(_: float) -> _Body:
            drawing, closing = self._outline(
                name, start, segments, lambda radius, along: outward * radius + direction * along
            )
            return drawing.turn(closing, middle, direction, angle)

        self._feature(name, [_Tool(operation == "add", make, middle, direction)])

    # ---- holes, slots, pockets and bosses

    def _spots(
        self, name: str, on: str, at: Sequence[Point]
    ) -> list[tuple[int, cq.Vector, cq.Vector, cq.Vector, cq.Vector]]:
        """Every position on every piece of a face: number, point, U, V, and the way outward."""
        _check_places(name, "at", at)
        spots = []
        for face in self._flat_faces(name, "on", on):
            centre, u, v = face.frame()
            for a, b in at:
                spots.append((len(spots), centre + u * a + v * b, u, v, face.normal))
        if len(spots) > MOST_COPIES:
            raise PartError(
                f"{_spoken(name)} would be made {len(spots)} times. The most is {MOST_COPIES}.",
                feature=name,
                size="at",
                code="too_many",
            )
        return spots

    def hole(
        self,
        name: str,
        on: str,
        at: Sequence[Point] = ((0, 0),),
        diameter: float = 0.0,
        depth: float | str = "through",
        style: str = "plain",
        head_diameter: float | None = None,
        head_depth: float | None = None,
        head_angle: float = 90.0,
    ) -> None:
        """Round holes into a flat face, with an optional recess for the screw head."""
        _check_size(name, "diameter", "diameter", diameter)
        radius = diameter / 2
        through = isinstance(depth, str)
        head: list[tuple[str, float, float]] = []
        if style != "plain":
            head_radius = (head_diameter or 0.0) / 2
            _check_size(name, "head_diameter", "head", head_radius * 2, diameter + SHORTEST)
            sunk = head_depth or 0.0
            if style == "countersunk":
                if not 30.0 <= head_angle <= 150.0:
                    raise PartError(
                        f"The head angle of {_spoken(name)} is {head_angle:g}°. "
                        "It must lie between 30° and 150°.",
                        feature=name,
                        size="head_angle",
                    )
                cone = (head_radius - radius) / math.tan(math.radians(head_angle / 2))
                sunk = max(0.0, sunk - cone)
                head = [("", head_radius, 0.0), ("head", head_radius, sunk)]
                head.append(("head", radius, sunk + cone))
            else:
                _check_size(name, "head_depth", "head depth", sunk)
                head = [("", head_radius, 0.0), ("head", head_radius, sunk), ("head", radius, sunk)]
        deepest = head[-1][2] if head else 0.0
        if not isinstance(depth, str):
            _check_size(name, "depth", "depth", depth, deepest + SHORTEST)

        def tool(number: int, point: cq.Vector, inward: cq.Vector) -> _Tool:
            def make(length: float) -> _Body:
                end = max(length, deepest + 1.0) if isinstance(depth, str) else depth
                steps = [*(head or [("", radius, 0.0)]), ("wall", radius, end)]
                return _round_body(name, point, inward, steps, "bottom")

            return _Tool(False, make, point, inward, number, through)

        self._feature(
            name,
            [tool(number, point, n * -1) for number, point, _, _, n in self._spots(name, on, at)],
        )

    def _recess(
        self,
        name: str,
        on: str,
        at: Sequence[Point],
        depth: float | str,
        draw: Callable[[Callable[[float, float], cq.Vector]], _Drawing],
        angle: float = 0.0,
    ) -> None:
        cos, sin = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        if not isinstance(depth, str):
            _check_size(name, "depth", "depth", depth)

        def tool(
            number: int, point: cq.Vector, u: cq.Vector, v: cq.Vector, inward: cq.Vector
        ) -> _Tool:
            def make(length: float) -> _Body:
                drawing = draw(lambda a, b: point + u * a + v * b)
                end = length if isinstance(depth, str) else depth
                return drawing.push("wall", inward * end, "", "bottom")

            through = isinstance(depth, str)
            return _Tool(False, make, point, inward, number, through, None, u * cos + v * sin)

        self._feature(
            name,
            [tool(number, p, u, v, n * -1) for number, p, u, v, n in self._spots(name, on, at)],
        )

    def slot(
        self,
        name: str,
        on: str,
        at: Sequence[Point] = ((0, 0),),
        length: float = 0.0,
        width: float = 0.0,
        angle: float = 0.0,
        depth: float | str = "through",
    ) -> None:
        """Long holes with round ends. The angle turns from U toward V."""
        _check_size(name, "width", "width", width)
        _check_size(name, "length", "length", length, width)
        cos, sin = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        straight, radius = max(0.0, length - width) / 2, width / 2

        def draw(place: Callable[[float, float], cq.Vector]) -> _Drawing:
            def turned(a: float, b: float) -> cq.Vector:
                return place(a * cos - b * sin, a * sin + b * cos)

            drawing = _Drawing(name, turned(-straight, -radius))
            drawing.line("wall", turned(straight, -radius))
            drawing.arc("wall", turned(straight + radius, 0), turned(straight, radius))
            drawing.line("wall", turned(-straight, radius))
            return drawing.arc("wall", turned(-straight - radius, 0), turned(-straight, -radius))

        self._recess(name, on, at, depth, draw, angle)

    def pocket(
        self,
        name: str,
        on: str,
        at: Sequence[Point] = ((0, 0),),
        size: Point = (0, 0),
        depth: float | str = "through",
        corner_radius: float = 0.0,
    ) -> None:
        """Rectangular recesses in a flat face."""
        _check_size(name, "size", "width", size[0])
        _check_size(name, "size", "height", size[1])
        if corner_radius:
            _check_size(name, "corner_radius", "corner radius", corner_radius)
        x, y = size[0] / 2, size[1] / 2
        r = min(corner_radius, x, y)
        if r < corner_radius:
            self._note(
                name,
                "reduced",
                f"The corner radius of {_spoken(name)} was reduced from {{}} to {{}}, "
                "because a larger one does not fit.",
                corner_radius,
                r,
                size="corner_radius",
            )
        k = r * (1 - math.sqrt(0.5))

        def draw(place: Callable[[float, float], cq.Vector]) -> _Drawing:
            drawing = _Drawing(name, place(r - x, -y))
            for a, b, level in ((1, -1, True), (1, 1, False), (-1, 1, True), (-1, -1, False)):
                near_x, near_y = place(a * (x - r), b * y), place(a * x, b * (y - r))
                drawing.line("wall", near_x if level else near_y)
                if r > 0:
                    middle = place(a * (x - k), b * (y - k))
                    drawing.arc("wall", middle, near_y if level else near_x)
            return drawing

        self._recess(name, on, at, depth, draw)

    def boss(
        self,
        name: str,
        on: str,
        at: Sequence[Point] = ((0, 0),),
        diameter: float = 0.0,
        height: float = 0.0,
        hole_diameter: float | None = None,
        hole_depth: float | None = None,
    ) -> None:
        """Round pillars on a flat face, with an optional hole from the top."""
        _check_size(name, "diameter", "diameter", diameter)
        _check_size(name, "height", "height", height)
        pillar = [("", diameter / 2, 0.0), ("side", diameter / 2, height)]
        tools: list[_Tool] = []
        drilled = height if hole_depth is None else hole_depth
        if hole_diameter is not None:
            _check_size(name, "hole_diameter", "hole", hole_diameter)
            _check_size(name, "hole_depth", "hole depth", drilled)
            if hole_diameter > diameter - SHORTEST:
                raise PartError(
                    f"The hole in {_spoken(name)} is {{}} wide. That is too wide for a pillar "
                    "of {}.",
                    hole_diameter,
                    diameter,
                    feature=name,
                    size="hole_diameter",
                )
        for number, point, _, _, outward in self._spots(name, on, at):

            def raised(_: float, p: cq.Vector = point, n: cq.Vector = outward) -> _Body:
                return _round_body(name, p, n, pillar, "top")

            tools.append(_Tool(True, raised, point, outward, number))
            if hole_diameter is not None:
                steps = [("", hole_diameter / 2, 0.0), ("hole", hole_diameter / 2, drilled)]

                def drill(
                    _: float,
                    p: cq.Vector = point + outward * height,
                    n: cq.Vector = outward * -1,
                    steps: list[tuple[str, float, float]] = steps,
                ) -> _Body:
                    return _round_body(name, p, n, steps, "hole")

                tools.append(_Tool(False, drill, point + outward * height, outward * -1, number))
        self._feature(name, tools)

    def rib(
        self,
        name: str,
        between: Sequence[str],
        legs: Point,
        thickness: float,
        offset: float = 0.0,
    ) -> None:
        """A triangular stiffener in the corner between two flat faces.

        A leg that is longer than its face would stick out of the part, so it ends with the face.
        """
        _check_size(name, "legs", "first leg", legs[0])
        _check_size(name, "legs", "second leg", legs[1])
        _check_size(name, "thickness", "thickness", thickness)
        _check_places(name, "offset", [(offset,)])
        first = self._flat_faces(name, "between", between[0])[0]
        second = self._flat_faces(name, "between", between[1])[0]
        if abs(first.normal.dot(second.normal)) > 1e-6:
            raise PartError(
                f"{_spoken(name)} needs two faces at a right angle, but “{between[0]}” and "
                f"“{between[1]}” are not.",
                feature=name,
                size="between",
                code="no_corner",
            )
        # The corner is the line that lies in both faces.
        line = first.normal.cross(second.normal)
        line = line * (1 if max(line.toTuple(), key=abs) > 0 else -1)
        centre = first.frame()[0]
        corner = centre + second.normal * (second.frame()[0] - centre).dot(second.normal)
        spans = []
        for face in (first, second):
            ends = [(v.Center() - corner).dot(line) for v in face.face.Vertices()]
            spans.append((min(ends), max(ends)))
        shorter = min(spans, key=lambda span: span[1] - span[0])
        middle = corner + line * (sum(shorter) / 2)
        for face, away in ((first, second.normal), (second, first.normal)):
            reach = max((v.Center() - corner).dot(away) for v in face.face.Vertices())
            if reach < 1e-6:
                raise PartError(
                    f"{_spoken(name)} needs two faces that meet in an inner corner, but "
                    f"“{between[0]}” and “{between[1]}” do not.",
                    feature=name,
                    size="between",
                    code="no_corner",
                )

        start = middle + line * (offset - thickness / 2)
        lengths = []
        for face, away, leg, ref in (
            (first, second.normal, legs[0], between[0]),
            (second, first.normal, legs[1], between[1]),
        ):
            fits = self._reach(face, start, away * leg, line * thickness)
            if SHORTEST < fits < leg - CLOSE:
                self._note(
                    name,
                    "reduced",
                    f"The length of {_spoken(name)} along {_spoken(ref.partition('.')[2])} was "
                    "reduced from {} to {}, because the part ends there.",
                    round(leg, 4),
                    round(fits, 4),
                    size="legs",
                )
                leg = fits
            lengths.append(leg)

        def make(_: float) -> _Body:
            drawing = _Drawing(name, start)
            drawing.line("", start + second.normal * lengths[0])
            drawing.line("slope", start + first.normal * lengths[1])
            return drawing.push("", line * thickness, "side_low", "side_high")

        origin = middle + line * offset
        self._feature(name, [_Tool(True, make, origin, line, side=second.normal)])

    def _reach(
        self, face: _Surface, start: cq.Vector, along: cq.Vector, across: cq.Vector
    ) -> float:
        """How far the part goes on below a strip that lies on a flat face.

        Everything in the plane of the face counts, so a floor made of two flush features is one.
        On a round end, the side of the strip that comes to the border first decides.
        """
        corners = [start, start + along, start + along + across, start + across]
        strip = cq.Face.makeFromWires(cq.Wire.makePolygon(corners, close=True))
        below = [surface.face for surface in self.surfaces() if surface.same_surface(face)]
        common = BRepAlgoAPI_Common()
        for setter, shapes in ((common.SetArguments, [strip]), (common.SetTools, below)):
            items = TopTools_ListOfShape()
            for shape in shapes:
                items.Append(shape.wrapped)
            setter(items)
        try:
            common.Build()
            vertices = cq.Shape.cast(common.Shape()).Vertices()
        except _CAD_ERRORS:
            return 0.0
        points = [vertex.Center() - start for vertex in vertices]
        way, side = along.normalized(), across.normalized()
        ends = [
            max((p.dot(way) for p in points if abs(p.dot(side) - place) < CLOSE), default=0.0)
            for place in (0.0, across.Length)
        ]
        if min(ends) > CLOSE:
            return min(ends)
        return max((p.dot(way) for p in points), default=0.0)

    # ---- rounding edges

    def _edges(self, feature: str, choice: Sequence[str]) -> list[cq.Edge]:
        """The edges of ("between", face, face), ("around", face) or ("along", feature, axis)."""
        kind, *names = choice
        if kind == "along":
            own = [name for name in self.made if name.startswith(f"{names[0]}.")]
            first = second = [surface for name in own for surface in self.find(name)]
        else:
            first = self.find(names[0])
            second = (
                self.find(names[1])
                if kind == "between"
                else [surface for surface in self.surfaces() if surface not in first]
            )
        # When copies get the same chamfer later, the edges of the first chamfer stay as they are.
        done = self.find(f"{feature}.surface") if f"{feature}.surface" in self.made else []
        second = [surface for surface in second if surface not in done]
        found: list[cq.Edge] = []
        for one in first:
            for edge in one.edges:
                others = [
                    other
                    for other in second
                    if other is not one and any(edge.isSame(e) for e in other.edges)
                ]
                if not others or any(edge.isSame(known) for known in found):
                    continue
                middle = edge.positionAt(0.5)
                a, b = (surface.face.normalAt(middle) for surface in (one, others[0]))
                if a.cross(b).Length < 0.02:  # the faces already meet smoothly
                    continue
                if kind == "along":
                    straight = edge.geomType() == "LINE"
                    if not straight or edge.tangentAt(0.5).cross(_AXES[names[1]]).Length > 1e-6:
                        continue
                    if self._inside(middle + (a - b).normalized() * 0.005):  # an inner corner
                        continue
                found.append(edge)
        return found

    def _inside(self, point: cq.Vector) -> bool:
        check = self._test
        if check is None:  # it reads the whole part, so once per part is enough
            self._test = check = BRepClass3d_SolidClassifier(self._solid().wrapped)
        check.Perform(_pnt(point), 1e-7)
        return check.State() == TopAbs_State.TopAbs_IN

    def _rounded(
        self, edges: list[cq.Edge], size: float, chamfer: bool
    ) -> tuple[cq.Shape, list[cq.Face]] | None:
        """Round the edges. Returns None when this size does not fit."""
        before = self._solid()
        builder = (BRepFilletAPI_MakeChamfer if chamfer else BRepFilletAPI_MakeFillet)(
            before.wrapped
        )
        made: list[Any] = []
        try:
            for edge in edges:
                builder.Add(size, edge.wrapped)
            builder.Build()
            if not builder.IsDone():
                return None
            shape = cq.Shape.cast(builder.Shape())
            for contour in range(1, builder.NbContours() + 1):
                for number in range(1, builder.NbEdges(contour) + 1):
                    edge = builder.Edge(contour, number)
                    made.extend(builder.Generated(edge))
                    for vertex in cq.Edge(edge).Vertices():
                        made.extend(builder.Generated(vertex.wrapped))
        except _CAD_ERRORS:
            return None
        solids = shape.Solids()
        if len(solids) != len(before.Solids()) or not shape.isValid():
            return None
        old, new = before.BoundingBox(), shape.BoundingBox()
        grown = max(old.xmin - new.xmin, old.ymin - new.ymin, old.zmin - new.zmin)
        grown = max(grown, new.xmax - old.xmax, new.ymax - old.ymax, new.zmax - old.zmax)
        if grown > 1e-3 or shape.Volume() <= 0:
            return None
        shape = solids[0] if len(solids) == 1 else shape
        return shape, _outward_faces(shape, made)

    def _round(
        self, feature: str, choices: list[tuple[str, ...]], size: float, chamfer: bool
    ) -> None:
        self._steps.append(("round", feature, choices, size, chamfer))
        what, field = ("chamfer", "size") if chamfer else ("rounding", "radius")
        known = self.made.setdefault(f"{feature}.surface", [])
        edges: list[cq.Edge] = []
        for choice in choices:
            edges += [
                edge
                for edge in self._edges(feature, choice)
                if not any(edge.isSame(other) for other in edges)
            ]
        if not edges:
            self._note(
                feature, "no_edges", f"{_spoken(feature)} finds no edge to work on.", size="edges"
            )
            return
        result = self._rounded(edges, size, chamfer)
        if result is None:
            # Find the largest size that fits, in round numbers.
            steps = ((0.5, 0.01), (5.0, 0.05), (20.0, 0.1), (LONGEST, 0.5))
            step = next(step for limit, step in steps if size <= limit)
            fits, fails = 0, math.ceil(size / step - 1e-9)
            while fails - fits > 1:
                middle = (fits + fails) // 2
                attempt = self._rounded(edges, round(middle * step, 4), chamfer)
                if attempt is None:
                    fails = middle
                else:
                    fits, result = middle, attempt
            if result is None:
                self._note(
                    feature,
                    "left_out",
                    f"The {what} {_spoken(feature)} was left out, because it does not fit here.",
                    size=field,
                )
                return
            self._note(
                feature,
                "reduced",
                f"The {what} {_spoken(feature)} was reduced from {{}} to {{}}, because a larger "
                "one does not fit.",
                round(size, 4),
                round(fits * step, 4),
                size=field,
            )
        shape, faces = result
        self._set(shape)
        known += [_Surface(face) for face in faces]

    def _add_round(
        self, name: str, edges: Sequence[Sequence[str]], size: float, chamfer: bool
    ) -> None:
        choices = [tuple(choice) for choice in edges]
        self.order.append(name)
        self.rounds[name] = (choices, size, chamfer)
        self._round(name, choices, size, chamfer)

    def fillet(self, name: str, edges: Sequence[Sequence[str]], radius: float) -> None:
        """Round edges. A radius that is too large is reduced to the largest one that works."""
        _check_size(name, "radius", "radius", radius)
        self._add_round(name, edges, radius, False)

    def chamfer(self, name: str, edges: Sequence[Sequence[str]], size: float) -> None:
        """Cut edges at 45 degrees. A size that is too large is reduced."""
        _check_size(name, "size", "size", size)
        self._add_round(name, edges, size, True)

    # ---- hollowing out

    def _without(self, rounds: set[str]) -> Part:
        """The same part built again without some of its roundings."""
        plain = Part(self.tidy)
        plain.order = self.order[:1]
        for kind, feature, *values in self._steps:
            if kind == "tools":
                plain._apply(feature, *values)
            elif kind == "hollow":
                plain.hollow(feature, *values)
            elif feature not in rounds:
                plain._round(feature, *values)
        return plain

    def hollow(self, name: str, wall: float, open: Sequence[str] = ()) -> None:
        """Hollow out everything built so far. The open faces are removed."""
        _check_size(name, "wall", "wall", wall)
        before = self._solid()
        for face in open:
            if not self.find(face):
                raise PartError(
                    f"{_spoken(name)} can't open “{face}”, because nothing is left of that face.",
                    feature=name,
                    size="open",
                    code="face_gone",
                )
        opened = [surface for face in open for surface in self.find(face)]
        outer = [key for key in self.made if key.startswith(f"{self.order[0]}.")]
        outside = {
            f"{name}.inner_{key.partition('.')[2]}": [s for s in self.find(key) if s not in opened]
            for key in outer
        }

        # A rounding that is smaller than the wall has no place on the inside.
        small = {
            round_name
            for round_name, (_, size, chamfer) in self.rounds.items()
            if size <= wall * (0.6 if chamfer else 1.0) + 1e-3
        }
        result: tuple[cq.Shape, list[_Surface]] | None = None
        for left_out in (small, set(self.rounds)):
            if result is None:
                result = self._hollowed(before, wall, open, opened, left_out)
        if result is None:
            raise PartError(
                f"{_spoken(name)} can't hollow out this shape with walls of {{}}. "
                "Try thinner walls, or hollow it out before adding details.",
                wall,
                feature=name,
                size="wall",
                code="cant_hollow",
            )
        shape, inner_faces = result
        self._set(shape)
        self.order.append(name)
        self._steps.append(("hollow", name, wall, open))
        # An inner face lies one wall behind its outer face.
        for inner, surfaces in outside.items():
            if not surfaces:
                continue
            known = self.made.setdefault(inner, [])
            for surface, density in [(s, d) for d in (4, 16) for s in surfaces]:
                if density == 16 and known:
                    break
                for u, v in surface.places(density):
                    point, normal = surface.at(u, v)
                    point = point - normal * wall
                    for new in inner_faces:
                        if (
                            new not in known
                            and new.touches(point)
                            and new.face.normalAt(point).dot(normal) < -0.999
                        ):
                            known.append(new)

    def _hollowed(
        self,
        before: cq.Shape,
        wall: float,
        open: Sequence[str],
        opened: list[_Surface],
        left_out: set[str],
    ) -> tuple[cq.Shape, list[_Surface]] | None:
        """The hollow part and its new inner faces. Returns None when it does not work out."""
        base = self._without(left_out) if left_out else self
        solids = base._solid().Solids()
        if len(solids) != 1:
            return None
        removed = [surface.face for face in open for surface in base.find(face)]
        for kind in ("arc", "intersection"):
            try:
                shape = solids[0].hollow(removed, -wall, 1e-4, kind)
                if left_out:
                    shape = before.cut(solids[0].cut(shape))
                shape = self._tidied(shape)
                if not shape.isValid() or len(shape.Solids()) != 1:
                    continue
                inner = self._inner_faces(before, shape, wall, opened)
            except _CAD_ERRORS:
                continue
            if inner:
                return shape, inner
        return None

    def _inner_faces(
        self, before: cq.Shape, after: cq.Shape, wall: float, opened: list[_Surface]
    ) -> list[_Surface]:
        """The new faces of a hollow part, or nothing if a wall is thinner than it should be."""
        if not 1e-6 < after.Volume() < before.Volume() - 1e-6:
            return []
        old = self.surfaces()
        inner = [
            surface
            for surface in map(_Surface, after.Faces())
            if not any(surface.same_surface(o) and surface.overlaps(o) for o in old)
        ]
        closed = [surface.face for surface in old if surface not in opened]
        outside = cq.Compound.makeCompound(closed)
        for surface in inner:
            for point in surface.samples(2) or surface.inner_points:
                corner = cq.Vertex.makeVertex(*point.toTuple())
                if corner.distance(outside) < wall - 1e-3 or not self._inside(point):
                    return []
        return inner

    # ---- repeating features

    def _repeat(self, name: str, of: Sequence[str], moves: list[gp_Trsf]) -> None:
        wanted: set[str] = set()
        for feature in of:
            wanted |= {feature, *self.groups.get(feature, ())}
        wanted -= set(self.groups)
        features = [feature for feature in self.order if feature in wanted]
        for feature in features:
            if feature not in self.tools and feature not in self.rounds:
                raise PartError(
                    f"{_spoken(name)} can't repeat {_spoken(feature)}, because hollowing out "
                    "works on the whole part.",
                    feature=name,
                    size="of",
                    code="cant_repeat",
                )
        for feature in features:
            originals = list(self.tools.get(feature, ()))
            places = 1 + max((tool.copy for tool in originals), default=0)
            if places * (len(moves) + 1) > MOST_COPIES:
                raise PartError(
                    f"{_spoken(name)} would make {places * (len(moves) + 1)} copies. "
                    f"The most is {MOST_COPIES}.",
                    feature=name,
                    size="count",
                    code="too_many",
                )
            added: list[_Tool] = []
            for move in moves:
                numbers: dict[int, int] = {}
                for tool in originals:
                    copy = tool.moved(move, places)
                    if tool.copy not in numbers:
                        twin = next(
                            (
                                known
                                for known in originals + added
                                if known.add is copy.add and known.same_place(copy)
                            ),
                            None,
                        )
                        numbers[tool.copy] = places if twin is None else twin.copy
                        places += twin is None
                    copy.copy = numbers[tool.copy]
                    added.append(copy)
            if added:
                self.tools[feature] = originals + added
                self._apply(feature, added)
        for feature in features:  # round the same edges of the copies
            if feature in self.rounds and moves:
                self._round(feature, *self.rounds[feature])
        self.groups[name] = features
        self.order.append(name)

    def linear_pattern(
        self,
        name: str,
        of: Sequence[str],
        axis: str,
        count: float,
        spacing: float,
        second_axis: str | None = None,
        second_count: float = 1,
        second_spacing: float = 0.0,
    ) -> None:
        """Repeat features in a row or a grid. The counts include the original."""
        columns = _whole(name, "count", count)
        rows = _whole(name, "second_count", second_count) if second_axis else 1
        _check_places(name, "spacing", [(spacing, second_spacing)])
        if columns * rows > MOST_COPIES:
            raise PartError(
                f"{_spoken(name)} would make {columns * rows} copies. The most is {MOST_COPIES}.",
                feature=name,
                size="count",
                code="too_many",
            )
        for number, distance, size in (
            (columns, spacing, "spacing"),
            (rows, second_spacing, "second_spacing"),
        ):
            if number > 1 and abs(distance) < SHORTEST:
                raise PartError(
                    f"The copies of {_spoken(name)} lie on top of each other.",
                    feature=name,
                    size=size,
                )
        moves = []
        for row in range(rows):
            for column in range(columns):
                if row or column:
                    step = _AXES[axis] * (spacing * column)
                    step = step + _AXES[second_axis or axis] * (second_spacing * row)
                    move = gp_Trsf()
                    move.SetTranslation(step.wrapped)
                    moves.append(move)
        self._repeat(name, of, moves)

    def circular_pattern(
        self,
        name: str,
        of: Sequence[str],
        axis: str = "z",
        center: Point = (0, 0, 0),
        count: float = 1,
        angle: float = 360.0,
    ) -> None:
        """Repeat features around an axis. The count includes the original."""
        number = _whole(name, "count", count)
        _check_places(name, "center", [center])
        if number > MOST_COPIES:
            raise PartError(
                f"{_spoken(name)} would make {number} copies. The most is {MOST_COPIES}.",
                feature=name,
                size="count",
                code="too_many",
            )
        if not 0.1 <= abs(angle) <= 360.0:
            raise PartError(
                f"The angle of {_spoken(name)} is {angle:g}°. It must lie between 0.1° and 360°.",
                feature=name,
                size="angle",
            )
        full = abs(angle) > 360.0 - 1e-9
        step = angle / (number if full else max(1, number - 1))
        line = gp_Ax1(gp_Pnt(*center), _dir(_AXES[axis]))
        moves = []
        for index in range(1, number):
            move = gp_Trsf()
            move.SetRotation(line, math.radians(step * index))
            moves.append(move)
        self._repeat(name, of, moves)

    def mirror(self, name: str, of: Sequence[str], plane: str, offset: float = 0.0) -> None:
        """Copy features to the other side of a plane, and keep the original."""
        _check_places(name, "offset", [(offset,)])
        across = _AXES[({*"xyz"} - {*plane}).pop()]
        move = gp_Trsf()
        move.SetMirror(gp_Ax2(_pnt(across * offset), _dir(across)))
        self._repeat(name, of, [move])

    # ---- the result

    def finish(self) -> cq.Solid:
        """The finished part: one closed, valid solid."""
        solids = self._solid().Solids()
        if not solids or self._solid().Volume() < 1e-6:
            raise PartError("Nothing is left of the part.", code="empty")
        if len(solids) > 1:
            raise PartError(
                f"After {_spoken(self._split or self.order[-1])} the part consists of "
                f"{len(solids)} separate pieces. It must be one connected piece.",
                feature=self._split or self.order[-1],
                code="separate_pieces",
            )
        solid = solids[0]
        if not solid.isValid():
            raise PartError(
                "These sizes give a shape with errors. Try slightly different sizes.",
                code="invalid",
            )
        box = solid.BoundingBox()
        longest = max(box.xlen, box.ylen, box.zlen)
        if longest > LONGEST:
            raise PartError(
                "The part is {} long. The longest possible size is {}.",
                round(longest, 1),
                LONGEST,
                code="too_large",
            )
        return solid
