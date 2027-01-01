"""Reads the finished solid: its surface, its wall thickness, and the places where the calculated
stress has no real limit (sharp inner corners and the border of held faces).

Everything here comes from the geometry alone, never from a calculated stress. The rules are
explained in docs/ENGINEERING.md.

Owner: engineering-checks.
"""

# OCP comes without type information, so its names can't be checked.
# pyright: reportAttributeAccessIssue=false

from __future__ import annotations

from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from typing import Any, Literal

import cadquery as cq
import numpy as np
from numpy.typing import NDArray
from OCP.BRep import BRep_Tool
from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.gp import gp_Pnt
from OCP.TopAbs import TopAbs_IN, TopAbs_REVERSED
from OCP.TopLoc import TopLoc_Location

Array = NDArray[np.float64]
Ints = NDArray[np.int64]

SMOOTH_DEG = 10.0
"""Two faces that meet at a smaller angle than this count as a smooth transition"""
ZONE_SHARE = 0.4
"""Size of a left-out zone, as a share of the wall thickness next to the edge (IIW: 0.4 t)"""
ZONE_MAX_MM = 2.3
"""Never leave out more than this (half the critical distance measured for printed PLA)"""
NECK_SHARE = 0.25
"""Two zones on one face may cover at most half of the surface between them"""
RAY_START = 1e-4
ACROSS = 0.87
AWAY_DEG = 20.0
"""A way through the material leads at least this far away from both faces of its edge. Along a free
surface there is no cross-section, because no force goes through it."""
"""Ways count when they run across the edge, at 60 degrees or more"""
SECTION_SHIFT = 0.2
"""Sections through the wall lie this share of the thickness beside the edge"""
SECTION_DEG = 35.0
"""A section ends on a surface that faces away from its start, give or take this angle"""
SHORTER = 0.95
"""A way to another edge or face counts when it is this much shorter than the ways behind the two
faces of the edge. A longer one is never the weakest place, because the wall itself is thinner."""


@dataclass(slots=True)
class Surface:
    """Triangles of the solid, with the number of the face each one belongs to."""

    points: Array
    triangles: Ints
    face: Ints
    normals: Array
    areas: Array
    faces: list[Any]
    """cadquery.Face per number"""

    @property
    def corners(self) -> Array:
        return self.points[self.triangles]

    @property
    def centres(self) -> Array:
        return self.corners.mean(axis=1)


def read_surface(solid: Any, tolerance: float = 0.05, angle: float = 0.15) -> Surface:
    """Triangles of every face. Works on a copy, so those of the 3D view stay as they are."""
    copy = solid.copy()
    BRepMesh_IncrementalMesh(copy.wrapped, tolerance, False, angle, False)
    points: list[Array] = []
    triangles: list[Ints] = []
    numbers: list[Ints] = []
    start = 0
    faces = list(copy.Faces())
    for number, face in enumerate(faces):
        place = TopLoc_Location()
        mesh = BRep_Tool.Triangulation_s(face.wrapped, place)
        if mesh is None:
            raise ValueError("a face of the part has no surface")
        move = place.Transformation()
        nodes = [mesh.Node(i).Transformed(move) for i in range(1, mesh.NbNodes() + 1)]
        corner = np.array([mesh.Triangle(i).Get() for i in range(1, mesh.NbTriangles() + 1)])
        if face.wrapped.Orientation() == TopAbs_REVERSED:
            corner = corner[:, ::-1]
        points.append(np.array([(p.X(), p.Y(), p.Z()) for p in nodes]))
        triangles.append(corner.astype(np.int64) - 1 + start)
        numbers.append(np.full(len(corner), number, dtype=np.int64))
        start += len(nodes)
    vertices, index = np.concatenate(points), np.concatenate(triangles)
    normals, areas = triangle_normals(vertices, index)
    keep = areas > 1e-9
    return Surface(
        vertices, index[keep], np.concatenate(numbers)[keep], normals[keep], areas[keep], faces
    )


def triangle_normals(points: Array, triangles: Ints) -> tuple[Array, Array]:
    a, b, c = (points[triangles[:, i]] for i in range(3))
    cross = np.cross(b - a, c - a)
    length = np.linalg.norm(cross, axis=1)
    return cross / np.maximum(length, 1e-30)[:, None], length / 2


def match_faces(solid: Any, named: dict[str, list[Any]]) -> dict[str, list[int]]:
    """Face name to face numbers of the solid. Falls back to position and area."""
    faces = list(solid.Faces())
    centres = np.array([face.Center().toTuple() for face in faces])
    areas = np.array([face.Area() for face in faces])
    found: dict[str, list[int]] = {}
    for name, pieces in named.items():
        numbers = []
        for piece in pieces:
            same = next((i for i, face in enumerate(faces) if face.isSame(piece)), None)
            if same is None:
                away = np.linalg.norm(centres - np.array(piece.Center().toTuple()), axis=1)
                other = np.abs(areas - piece.Area()) / np.maximum(areas, 1e-9)
                best = int(np.argmin(away + other))
                same = best if away[best] < 1e-3 and other[best] < 1e-3 else None
            if same is not None:
                numbers.append(same)
        found[name] = sorted(set(numbers))
    return found


# ------------------------------------------------------------------------------- rays


def first_hits(
    surface: Surface, starts: Array, directions: Array, longest: float = 1e6
) -> tuple[Array, Ints]:
    """Distance from each start to the first triangle it meets, and the number of that triangle."""
    corners = surface.corners
    a = corners[:, 0]
    edge1, edge2 = corners[:, 1] - a, corners[:, 2] - a
    normal = np.cross(edge1, edge2)
    size = (normal**2).sum(-1)[:, None]
    to_u, to_v = np.cross(edge2, normal) / size, np.cross(normal, edge1) / size
    plane, base_u, base_v = ((m * a).sum(-1) for m in (normal, to_u, to_v))
    distance = np.full(len(starts), longest)
    hit = np.full(len(starts), -1, dtype=np.int64)
    step = max(1, 4_000_000 // max(1, len(a)))
    for begin in range(0, len(starts), step):
        part = slice(begin, begin + step)
        start, ray = starts[part], directions[part]
        with np.errstate(divide="ignore", invalid="ignore"):
            t = (plane - start @ normal.T) / (ray @ normal.T)
            u = start @ to_u.T + t * (ray @ to_u.T) - base_u
            v = start @ to_v.T + t * (ray @ to_v.T) - base_v
            good = (t > RAY_START) & (u >= -1e-7) & (v >= -1e-7) & (u + v <= 1 + 1e-7)
        t[~good] = np.inf
        best = np.argmin(t, axis=1)
        nearest = t[np.arange(len(best)), best]
        near = nearest < longest
        distance[part] = np.where(near, nearest, longest)
        hit[part] = np.where(near, best, -1)
    return distance, hit


def wall_thickness(surface: Surface, limit: int = 4000) -> tuple[Array, Array]:
    """Thickness behind the surface at sample points. Only walls with nearly parallel sides count,
    so the tip of a wedge is not reported as a thin wall. Returns the points and the thickness."""
    centres, normals = surface.centres, surface.normals
    points, directions = [centres], [normals]
    # Large triangles get more points, so that a thin place in the middle of a flat face is found.
    corners = surface.corners
    for weights in ((0.6, 0.2, 0.2), (0.2, 0.6, 0.2), (0.2, 0.2, 0.6), (0.9, 0.05, 0.05)):
        big = surface.areas > np.median(surface.areas)
        points.append(np.einsum("k,tki->ti", np.array(weights), corners[big]))
        directions.append(normals[big])
    start, normal = np.concatenate(points), np.concatenate(directions)
    if len(start) > limit:
        chosen = np.linspace(0, len(start) - 1, limit).astype(int)
        start, normal = start[chosen], normal[chosen]
    distance, hit = first_hits(surface, start, -normal)
    facing = (normal * surface.normals[hit]).sum(-1) < -np.cos(np.radians(20))
    good = (hit >= 0) & facing
    return start[good], distance[good]


# ------------------------------------------------------------------------ left-out zones


@dataclass(slots=True)
class Sections:
    """Lines through the wall along one edge, one per row."""

    starts: Array
    directions: Array
    lengths: Array
    neck: Array | None = None
    """For lines from one sharp edge to another one, which have a stress peak at both ends: the
    direction straight through the cross-section that the line and the edge span"""
    shifted: bool = True
    """Starts a little beside the edge. Otherwise the line starts right at the peak."""


@dataclass(slots=True)
class _Edge:
    """A sharp edge before its surroundings are measured."""

    kind: Literal["inner_corner", "held_edge"]
    faces: tuple[int, int]
    points: Array
    tangents: Array
    normals: tuple[Array, Array]
    line: Array
    """The whole edge with its ends, as a row of points"""


@dataclass(slots=True)
class Zone:
    """One sharp edge, as a row of points, with the size of the zone around each point."""

    kind: Literal["inner_corner", "held_edge"]
    faces: tuple[int, int]
    points: Array
    radius: Array
    thickness: Array
    sections: list[Sections]
    tight: bool = False
    """Another sharp edge is nearer than the other side of the wall, so this is a narrow neck"""


class Inside:
    """Tells whether a point lies in the material."""

    def __init__(self, solid: Any) -> None:
        self._classifier = BRepClass3d_SolidClassifier(solid.wrapped)

    def __call__(self, point: Array) -> bool:
        self._classifier.Perform(gp_Pnt(*(float(c) for c in point)), 1e-6)
        return self._classifier.State() == TopAbs_IN


def find_zones(solid: Any, surface: Surface, held: Iterable[int]) -> list[Zone]:
    """The sharp inner corners of the part and the borders of its held faces."""
    fixed = set(held)
    inside = Inside(solid)
    faces = surface.faces
    edges: dict[Any, list[int]] = {}
    for number, face in enumerate(faces):
        for edge in face.Edges():
            edges.setdefault(edge, []).append(number)

    raw: list[_Edge] = []
    for edge, owners in edges.items():
        if len(owners) != 2 or edge.Length() < 1e-3:
            continue
        one, two = owners
        border = (one in fixed) != (two in fixed)
        if one in fixed and two in fixed:
            continue
        count = int(np.clip(np.ceil(edge.Length() / 3.0), 3, 40))
        shares = (np.arange(count) + 0.5) / count
        points = np.array([p.toTuple() for p in edge.positions(shares)])
        tangents = np.array([t.toTuple() for t in edge.tangents(shares)])
        normal1 = np.array([faces[one].normalAt(cq.Vector(*p)).toTuple() for p in points])
        normal2 = np.array([faces[two].normalAt(cq.Vector(*p)).toTuple() for p in points])
        turn = np.degrees(np.arccos(np.clip((normal1 * normal2).sum(-1), -1, 1)))
        sharp = turn > SMOOTH_DEG
        if not border:
            if not sharp.any():
                continue
            middle = int(np.argmax(turn))
            step = normal1[middle] - normal2[middle]
            step *= min(0.02, edge.Length() / 50) / np.linalg.norm(step)
            if not inside(points[middle] + step):
                continue  # an outer edge
        kind = "held_edge" if border else "inner_corner"
        line = np.array([p.toTuple() for p in edge.positions(np.linspace(0, 1, count + 1))])
        raw.append(_Edge(kind, (one, two), points, tangents, (normal1, normal2), line))

    return [_measure(surface, inside, edge, raw) for edge in raw]


def _measure(surface: Surface, inside: Inside, edge: _Edge, all_edges: Sequence[_Edge]) -> Zone:
    (one, two), points, tangents = edge.faces, edge.points, edge.tangents
    normal1, normal2 = edge.normals
    into1 = _into_face(surface, one, points, tangents, normal1)
    into2 = _into_face(surface, two, points, tangents, normal2)
    # Three lines through the wall: behind each face, and through the corner between them.
    both = normal1 + normal2
    both /= np.maximum(np.linalg.norm(both, axis=1), 1e-9)[:, None]
    ways = ((-normal1, into1), (-normal2, into2), (-both, 0 * both))
    lengths = np.stack([_through(surface, points + 0.02 * in_, way) for way, in_ in ways], axis=1)
    lengths = np.where(lengths < 0.2, np.inf, lengths)
    thinnest = lengths.min(axis=1)
    wall = lengths[:, :2].min(axis=1)
    reach = SHORTER * np.where(np.isfinite(wall), wall, np.ptp(surface.points))
    if edge.kind == "held_edge":
        reach *= 0  # what runs from here to another edge is held itself
    necks, to_edge = _ways_to_edges(inside, edge, all_edges, reach, (into1, into2))
    others, to_face = _ways_to_faces(surface, edge, reach, (into1, into2))
    thickness = np.minimum(np.minimum(thinnest, to_edge), to_face)
    thickness = np.where(np.isfinite(thickness), thickness, 1.0)

    # The zones at both ends of a neck, and of a strip of surface, must leave half of it free.
    across = to_edge
    for face, into in ((one, into1), (two, into2)):
        across = np.minimum(across, _distance_to_next_zone(face, points, into, edge, all_edges))
    radius = np.minimum(np.minimum(ZONE_SHARE * thickness, ZONE_MAX_MM), NECK_SHARE * across)
    radius = np.maximum(radius, 0.05)

    # Every cross-section behind the edge counts, also a thick one right beside a thin one.
    sections = [*necks, *others]
    for which, (way, into) in enumerate(ways):
        own = np.where(np.isfinite(lengths[:, which]), lengths[:, which], 0.0)
        shift = np.minimum(np.minimum(SECTION_SHIFT * own, ZONE_MAX_MM), NECK_SHARE * across)
        starts = points + shift[:, None] * into
        length, hit = first_hits(surface, starts + RAY_START * way, way)
        straight = (way * surface.normals[hit]).sum(-1) > np.cos(np.radians(SECTION_DEG))
        good = (own > 0) & (hit >= 0) & straight & (length > 0.2)
        if good.any():
            sections.append(Sections(starts[good], way[good], length[good]))
    return Zone(edge.kind, (one, two), points, radius, thickness, sections, bool(necks))


def _ways_to_edges(
    inside: Inside, edge: _Edge, all_edges: Sequence[_Edge], reach: Array, along: Sequence[Array]
) -> tuple[list[Sections], Array]:
    """The shortest ways through the material to other sharp edges, and the shortest per point.

    Two sharp edges that face each other are the neck of a step-shaped joint. No line that runs
    straight into a face shows its real width. `along` are the directions of the two faces.
    """
    points = edge.points
    shortest = np.full(len(points), np.inf)
    found = []
    for other in all_edges:
        if other is edge or other.kind == "held_edge" or set(other.faces) == set(edge.faces):
            continue
        way = _closest_on_line(points, other.line) - points
        length = np.linalg.norm(way, axis=1)
        good = (length > 0.05) & (length < reach)
        # Two edges that meet in a corner come as close as one likes there. That is no neck.
        for end in (edge.line[0], edge.line[-1]):
            if np.linalg.norm(other.line[[0, -1]] - end, axis=1).min() < 1e-3:
                good &= length < 0.5 * np.linalg.norm(points - end, axis=1)
        direction = way / np.maximum(length, 1e-9)[:, None]
        plane = np.cross(direction, edge.tangents)
        size = np.linalg.norm(plane, axis=1)
        good &= (size > ACROSS) & _leads_away(direction, along)
        for row in np.flatnonzero(good):
            good[row] = all(inside(points[row] + share * way[row]) for share in (0.1, 0.5, 0.9))
        if good.any():
            shortest[good] = np.minimum(shortest[good], length[good])
            plane = plane[good] / size[good][:, None]
            found.append(Sections(points[good], direction[good], length[good], plane, False))
    return found, shortest


def _ways_to_faces(
    surface: Surface, edge: _Edge, reach: Array, along: Sequence[Array]
) -> tuple[list[Sections], Array]:
    """The shortest ways through the material to faces that are not straight behind the edge.

    They show a slanted wall, or a hole that comes close to the edge from the side.
    """
    points = edge.points
    shortest = np.full(len(points), np.inf)
    found = []
    if not (reach > 0).any():
        return found, shortest
    distance, triangle = distance_to_faces(points, surface)
    for face in range(len(surface.faces)):
        rows = np.flatnonzero((distance[:, face] > 0.05) & (distance[:, face] < reach))
        if face in edge.faces or not len(rows):
            continue
        number = triangle[rows, face]
        way = _closest_on_triangles(points[rows], surface.corners[number]) - points[rows]
        length = np.linalg.norm(way, axis=1)
        way /= np.maximum(length, 1e-9)[:, None]
        good = (way * surface.normals[number]).sum(-1) > np.cos(np.radians(SECTION_DEG))
        good &= np.linalg.norm(np.cross(way, edge.tangents[rows]), axis=1) > ACROSS
        good &= _leads_away(way, [into[rows] for into in along])
        seen, _ = first_hits(surface, points[rows] + RAY_START * way, way)
        good &= np.abs(seen - length) < 0.02 * length + 0.01
        if good.any():
            shortest[rows[good]] = np.minimum(shortest[rows[good]], length[good])
            found.append(Sections(points[rows[good]], way[good], length[good], shifted=False))
    return found, shortest


def _leads_away(ways: Array, along: Sequence[Array]) -> Any:
    """Do these directions lead into the material, and not along a face of the edge?"""
    most = np.cos(np.radians(AWAY_DEG))
    one, two = ((ways * into).sum(-1) < most for into in along)
    return one & two


def _through(surface: Surface, points: Array, directions: Array) -> Array:
    """Length of the lines through the material that start at surface points."""
    return first_hits(surface, points + RAY_START * directions, directions)[0]


def _into_face(
    surface: Surface, face: int, points: Array, tangents: Array, normals: Array
) -> Array:
    """The direction that runs from the edge into the face, along its surface."""
    side = np.cross(normals, tangents)
    side /= np.maximum(np.linalg.norm(side, axis=1), 1e-12)[:, None]
    triangles = surface.corners[surface.face == face]
    step = 0.05
    plus = distance_to_triangles(points + step * side, triangles)
    minus = distance_to_triangles(points - step * side, triangles)
    return np.where((plus <= minus)[:, None], side, -side)


def _distance_to_next_zone(
    face: int, points: Array, into: Array, edge: _Edge, all_edges: Sequence[_Edge]
) -> Array:
    """How far it is, across this face, to another sharp edge of the same face."""
    found = np.full(len(points), np.inf)
    for other in all_edges:
        if face not in other.faces:
            continue
        line = other.points
        if len(line) < 2:
            continue
        for row, (point, ahead, along) in enumerate(zip(points, into, edge.tangents, strict=True)):
            offset = line - point
            forward, sideways = offset @ ahead, offset @ along
            crosses = np.flatnonzero(sideways[:-1] * sideways[1:] <= 0)
            for k in crosses:
                span = sideways[k] - sideways[k + 1]
                share = sideways[k] / span if abs(span) > 1e-12 else 0.0
                away = forward[k] + share * (forward[k + 1] - forward[k])
                if away > 0.05:
                    found[row] = min(found[row], float(away))
    return found


def along_edge(zone: Zone, spacing: float) -> Array:
    """Points on the whole edge of a zone, no farther apart than `spacing`."""
    rows = []
    for row in range(len(zone.points)):
        middle = zone.points[row]
        for other in (row - 1, row + 1):
            if 0 <= other < len(zone.points):
                end = (middle + zone.points[other]) / 2
            else:
                inner = zone.points[row - 1 if other > row else row + 1]
                end = middle + (middle - inner) / 2
            count = int(np.ceil(np.linalg.norm(end - middle) / spacing)) + 1
            rows.append(middle + np.linspace(0, 1, count)[:, None] * (end - middle))
    return np.concatenate(rows)


def _closest_on_line(points: Array, line: Array) -> Array:
    """The nearest point of a row of connected lines, for each point."""
    start, along = line[:-1], line[1:] - line[:-1]
    offset = points[:, None] - start[None]
    share = (offset * along).sum(-1) / np.maximum((along**2).sum(-1), 1e-30)
    spots = start + np.clip(share, 0, 1)[..., None] * along
    best = np.argmin(np.linalg.norm(points[:, None] - spots, axis=-1), axis=1)
    return spots[np.arange(len(points)), best]


def _closest_on_triangles(points: Array, triangles: Array) -> Array:
    """The nearest point of one triangle for each point, in pairs."""
    a, b, c = (triangles[:, i] for i in range(3))
    normal = np.cross(b - a, c - a)
    normal /= np.maximum(np.linalg.norm(normal, axis=1), 1e-30)[:, None]
    spots = [points - ((points - a) * normal).sum(-1)[:, None] * normal]
    within = np.ones(len(points), dtype=bool)
    for start, end in ((a, b), (b, c), (c, a)):
        along = end - start
        within &= (np.cross(normal, along) * (spots[0] - start)).sum(-1) >= -1e-9
        share = ((points - start) * along).sum(-1) / np.maximum((along**2).sum(-1), 1e-30)
        spots.append(start + np.clip(share, 0, 1)[:, None] * along)
    away = np.stack([np.linalg.norm(points - spot, axis=1) for spot in spots], axis=1)
    away[~within, 0] = np.inf
    return np.stack(spots, axis=1)[np.arange(len(points)), np.argmin(away, axis=1)]


def distance_to_triangles(points: Array, triangles: Array) -> Array:
    """Shortest distance from each point to a set of triangles (k x 3 x 3)."""
    if not len(triangles):
        return np.full(len(points), np.inf)
    found = [square.min(axis=1) for square in _squares(points, triangles)]
    return np.sqrt(np.maximum(np.concatenate(found), 0)) if found else np.empty(0)


def distance_to_faces(points: Array, surface: Surface) -> tuple[Array, Ints]:
    """Distance from each point to each face, and the number of the nearest triangle there."""
    distance = np.full((len(points), len(surface.faces)), np.inf)
    triangle = np.full(distance.shape, -1, dtype=np.int64)
    numbers = [np.flatnonzero(surface.face == face) for face in range(len(surface.faces))]
    begin = 0
    for square in _squares(points, surface.corners):
        rows = np.arange(len(square))
        for face, own in enumerate(numbers):
            if len(own):
                best = np.argmin(square[:, own], axis=1)
                distance[begin + rows, face] = np.sqrt(np.maximum(square[rows, own[best]], 0))
                triangle[begin + rows, face] = own[best]
        begin += len(square)
    return distance, triangle


def _squares(points: Array, triangles: Array) -> Iterator[Array]:
    """Squared distances between points and triangles, in blocks of points."""
    # Written with matrix products only, because this runs for many thousand points.
    origin = triangles.reshape(-1, 3).mean(axis=0)
    triangles, points = triangles - origin, points - origin
    normal = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
    normal /= np.maximum(np.linalg.norm(normal, axis=1), 1e-30)[:, None]
    level = (normal * triangles[:, 0]).sum(-1)
    step = max(1, 2_000_000 // len(triangles))
    for begin in range(0, len(points), step):
        part = points[begin : begin + step]
        square = (part**2).sum(-1)[:, None]
        nearest = np.full((len(part), len(triangles)), np.inf)
        within = np.ones(nearest.shape, dtype=bool)
        for corner in range(3):
            start = triangles[:, corner]
            along = triangles[:, (corner + 1) % 3] - start
            inward = np.cross(normal, along)
            within &= part @ inward.T >= (inward * start).sum(-1) - 1e-12
            length = np.maximum((along**2).sum(-1), 1e-30)
            forward = part @ along.T - (along * start).sum(-1)
            share = np.clip(forward / length, 0, 1)
            away = square - 2 * part @ start.T + (start**2).sum(-1)
            np.minimum(nearest, away + share * (share * length - 2 * forward), out=nearest)
        height = (part @ normal.T - level) ** 2
        yield np.where(within, height, nearest)
