"""Turns the finished solid into triangles.

`triangulate` and `surface_mesh` give the same triangles in the same order, so a triangle number
from a check also fits the 3D view.

Owner: geometry.
"""

# OCP comes without type information, so its names can't be checked.
# pyright: reportAttributeAccessIssue=false

from __future__ import annotations

import base64
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray
from OCP.BRep import BRep_Tool
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRepTools import BRepTools
from OCP.TopAbs import TopAbs_Orientation
from OCP.TopLoc import TopLoc_Location
from scipy.spatial import cKDTree

from part_whisper.built_part import BuiltPart, Triangles
from part_whisper.contracts import SurfaceMesh
from part_whisper.geometry.areas import FaceError, SeparatedPart, separate_faces

TOLERANCE = 0.1
"""Largest distance between the triangles and the real surface in mm"""
ANGLE = 0.25
"""Largest angle between two neighbouring triangles of a round face, in radians"""
WELD = 1e-4
"""Corners closer than this are one corner, in mm"""


@dataclass(slots=True)
class _Pieces:
    """The triangles of each face, with its own corners, so that edges stay sharp."""

    points: NDArray[np.float64]
    triangles: NDArray[np.int64]
    triangle_faces: NDArray[np.int64]
    edges: NDArray[np.float64]
    """Pairs of points"""
    watertight: bool
    welded: NDArray[np.int64]
    """Number of the shared corner for every point"""
    corners: NDArray[np.float64]


def _shown(part: BuiltPart) -> BuiltPart:
    """The part with the held and loaded areas that the strength check uses."""
    try:
        return separate_faces(part)
    except FaceError:
        return part  # the strength check tells the user why it can't be made


def _face_names(part: BuiltPart) -> list[str]:
    """One recipe name per face of the solid.

    A face with several names gets the one under which it is held, then the one under which it is
    loaded, and otherwise the first one.
    """
    faces = part.recipe.faces
    names: dict[Any, str] = {}
    for name in dict.fromkeys((*faces.fixed, *faces.load, *part.named_faces)):
        for piece in part.named_faces.get(name, ()):
            names.setdefault(piece, name)
    return [names.get(face, "") for face in part.solid.Faces()]


def _pieces(part: BuiltPart, tolerance: float, angle: float = ANGLE) -> _Pieces:
    solid = part.solid
    BRepTools.Clean_s(solid.wrapped)
    BRepMesh_IncrementalMesh(solid.wrapped, tolerance, False, angle, False)
    points: list[tuple[float, float, float]] = []
    triangles: list[tuple[int, int, int]] = []
    triangle_faces: list[int] = []
    for number, face in enumerate(solid.Faces()):
        location = TopLoc_Location()
        mesh = BRep_Tool.Triangulation_s(face.wrapped, location)
        if mesh is None:
            continue
        first = len(points) - 1
        move = location.Transformation()
        for index in range(1, mesh.NbNodes() + 1):
            node = mesh.Node(index).Transformed(move)
            points.append((node.X(), node.Y(), node.Z()))
        turned = face.wrapped.Orientation() == TopAbs_Orientation.TopAbs_REVERSED
        for index in range(1, mesh.NbTriangles() + 1):
            a, b, c = mesh.Triangle(index).Get()
            triangles.append(
                (first + a, first + c, first + b) if turned else (first + a, first + b, first + c)
            )
            triangle_faces.append(number)
    spots = np.array(points, dtype=np.float64).reshape(-1, 3)
    corners, welded = _weld(spots)
    faces = np.array(triangles, dtype=np.int64).reshape(-1, 3)
    owners = np.array(triangle_faces, dtype=np.int64)
    shared = welded[faces]
    real = (
        (shared[:, 0] != shared[:, 1])
        & (shared[:, 1] != shared[:, 2])
        & (shared[:, 2] != shared[:, 0])
    )
    return _Pieces(
        points=spots,
        triangles=faces[real],
        triangle_faces=owners[real],
        edges=_edge_lines(solid, part.borders if isinstance(part, SeparatedPart) else set()),
        watertight=_is_closed(shared[real]),
        welded=welded,
        corners=corners,
    )


def _weld(points: NDArray[np.float64]) -> tuple[NDArray[np.float64], NDArray[np.int64]]:
    """Join the corners that two faces share."""
    if not len(points):
        return points, np.zeros(0, dtype=np.int64)
    parent = np.arange(len(points))
    pairs = cKDTree(points).query_pairs(WELD, output_type="ndarray")
    # Every point joins the lowest number in its group. Repeat until nothing changes.
    while len(pairs):
        low = np.minimum(parent[pairs[:, 0]], parent[pairs[:, 1]])
        before = parent.copy()
        np.minimum.at(parent, pairs[:, 0], low)
        np.minimum.at(parent, pairs[:, 1], low)
        parent = parent[parent]
        if np.array_equal(before, parent):
            break
    kept, welded = np.unique(parent, return_inverse=True)
    return points[kept], welded.reshape(-1).astype(np.int64)


def _is_closed(triangles: NDArray[np.int64]) -> bool:
    """Every edge must be used once in each direction."""
    if not len(triangles):
        return False
    edges = np.concatenate([triangles[:, [0, 1]], triangles[:, [1, 2]], triangles[:, [2, 0]]])
    size = int(edges.max()) + 1
    forward = np.sort(edges[:, 0] * size + edges[:, 1])
    backward = np.sort(edges[:, 1] * size + edges[:, 0])
    return bool(np.array_equal(forward, backward))


def _edge_lines(solid: Any, hidden: set[Any]) -> NDArray[np.float64]:
    """The visible edges as short straight lines. Seams of round faces are left out."""
    segments: list[NDArray[np.float64]] = []
    faces = solid.Faces()
    for edge in solid.Edges():
        if BRep_Tool.Degenerated_s(edge.wrapped) or edge in hidden:
            continue
        for face in faces:
            location = TopLoc_Location()
            mesh = BRep_Tool.Triangulation_s(face.wrapped, location)
            if mesh is None:
                continue
            line = BRep_Tool.PolygonOnTriangulation_s(edge.wrapped, mesh, location)
            if line is None:
                continue
            if not BRep_Tool.IsClosed_s(edge.wrapped, face.wrapped):
                move = location.Transformation()
                nodes = [
                    mesh.Node(line.Node(i)).Transformed(move) for i in range(1, line.NbNodes() + 1)
                ]
                spots = np.array([(p.X(), p.Y(), p.Z()) for p in nodes])
                segments.append(np.stack([spots[:-1], spots[1:]], axis=1).reshape(-1, 3))
            break
    return np.concatenate(segments) if segments else np.zeros((0, 3))


def triangulate(
    part: BuiltPart, tolerance: float = TOLERANCE, angle: float = ANGLE, divided: bool = True
) -> Triangles:
    """A closed triangle mesh of the part. Neighbouring triangles share their corners.

    With `divided`, the held and loaded faces have their own triangles, as in the 3D view.
    """
    part = _shown(part) if divided else part
    pieces = _pieces(part, tolerance, angle)
    return Triangles(
        vertices=pieces.corners,
        triangles=pieces.welded[pieces.triangles],
        triangle_faces=pieces.triangle_faces,
        face_names=_face_names(part),
    )


def _packed(values: NDArray[Any], kind: str) -> str:
    return base64.b64encode(values.astype(kind).tobytes()).decode("ascii")


def surface_mesh(part: BuiltPart) -> tuple[SurfaceMesh, bool]:
    """The triangles for the 3D view, and whether they close the part completely."""
    part = _shown(part)
    pieces = _pieces(part, TOLERANCE)
    mesh = SurfaceMesh(
        positions=_packed(pieces.points, "<f4"),
        indices=_packed(pieces.triangles, "<u4"),
        triangle_faces=_packed(pieces.triangle_faces, "<u2"),
        edges=_packed(pieces.edges, "<f4"),
        vertex_count=len(pieces.points),
        triangle_count=len(pieces.triangles),
        edge_segment_count=len(pieces.edges) // 2,
        face_names=_face_names(part),
    )
    return mesh, pieces.watertight
