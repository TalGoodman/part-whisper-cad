"""The print check: six directions, overhangs, print bed, height and wall thickness.

The limits and their sources are in docs/ENGINEERING.md.

Owner: engineering-checks.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

import cadquery as cq
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

from part_whisper.built_part import Triangles
from part_whisper.checks.solid import Array, Ints, triangle_normals
from part_whisper.contracts import PrintDirection, PrinterSettings

DirectionId = Literal["x+", "x-", "y+", "y-", "z+", "z-"]

DIRECTIONS: tuple[tuple[DirectionId, tuple[float, float, float], str], ...] = (
    ("z+", (0.0, 0.0, 1.0), "standing as drawn"),
    ("z-", (0.0, 0.0, -1.0), "upside down"),
    ("x+", (1.0, 0.0, 0.0), "lying on its left side"),
    ("x-", (-1.0, 0.0, 0.0), "lying on its right side"),
    ("y+", (0.0, 1.0, 0.0), "lying on its front"),
    ("y-", (0.0, -1.0, 0.0), "lying on its back"),
)
SAME_HEIGHT = 1e-3
ANGLE_ROOM = 0.2
"""Degrees. A face at exactly the limit still counts as printable."""
SMALLEST_OVERHANG = 0.5
"""mm2. Less than this is rounding."""


@dataclass(slots=True)
class Overhang:
    """One print direction, looked at without strength."""

    triangles: Ints
    """Triangles of the build mesh that need supports"""
    area: float
    contact: float
    height: float
    footprint: tuple[float, float]
    starts_in_air: bool
    small_holes: int = 0
    bridges: int = 0

    @property
    def needs_supports(self) -> bool:
        return self.area > SMALLEST_OVERHANG or self.starts_in_air or self.contact <= 0


@dataclass(slots=True)
class PrintModel:
    """The triangles of the part with everything that does not depend on the direction."""

    points: Array
    triangles: Ints
    normals: Array
    areas: Array
    pairs: Ints
    """Triangle numbers on both sides of every edge, n x 2"""
    pair_edges: Ints
    """The two points of every edge, n x 2"""
    opposite: Ints
    """For every edge: the third point of both triangles, n x 2"""
    hole_diameter: Array
    """Per triangle: diameter of the round hole it belongs to, 0 when there is none"""
    hole_axis: Array
    warnings: list[str] = field(default_factory=list)


def read_model(solid: Any, mesh: Triangles) -> PrintModel:
    """Join the triangles at their corners and find the walls of round holes."""
    _, first, index = np.unique(
        np.round(mesh.vertices / 1e-4).astype(np.int64),
        axis=0,
        return_index=True,
        return_inverse=True,
    )
    points = np.asarray(mesh.vertices, dtype=float)[first]
    triangles = index.reshape(-1)[np.asarray(mesh.triangles, dtype=np.int64)]
    normals, areas = triangle_normals(points, triangles)

    edges = np.concatenate([triangles[:, [0, 1]], triangles[:, [1, 2]], triangles[:, [2, 0]]])
    third = np.concatenate([triangles[:, 2], triangles[:, 0], triangles[:, 1]])
    owner = np.tile(np.arange(len(triangles)), 3)
    edges = np.sort(edges, axis=1)
    order = np.lexsort((edges[:, 1], edges[:, 0]))
    edges, third, owner = edges[order], third[order], owner[order]
    twin = np.flatnonzero((edges[1:] == edges[:-1]).all(axis=1))
    diameter, axis = _hole_walls(solid, points[triangles], normals)
    return PrintModel(
        points,
        triangles,
        normals,
        areas,
        np.stack([owner[twin], owner[twin + 1]], axis=1),
        edges[twin],
        np.stack([third[twin], third[twin + 1]], axis=1),
        diameter,
        axis,
    )


def _hole_walls(solid: Any, corners: Array, normals: Array) -> tuple[Array, Array]:
    diameter = np.zeros(len(corners))
    axes = np.zeros((len(corners), 3))
    for face in solid.Faces():
        if face.geomType() != "CYLINDER":
            continue
        cylinder = face._geomAdaptor().Cylinder()
        radius = cylinder.Radius()
        middle = cq.Vector(cylinder.Axis().Location())
        base = np.array(middle.toTuple())
        line = np.array(cq.Vector(cylinder.Axis().Direction()).toTuple())
        offset = corners - base
        across = offset - (offset @ line)[..., None] * line
        on_wall = (np.abs(np.linalg.norm(across, axis=-1) - radius) < 1e-3).all(axis=1)
        inward = (normals * across.mean(axis=1)).sum(-1) < 0
        found = on_wall & inward
        diameter[found] = 2 * radius
        axes[found] = line
    return diameter, axes


def look_from(model: PrintModel, up: tuple[float, float, float], printer: PrinterSettings) -> Overhang:
    """Overhangs, print bed and height for one direction."""
    upward = np.array(up)
    height = model.points @ upward
    height -= height.min()
    at = height[model.triangles]
    slope = model.normals @ upward
    on_bed = (at < SAME_HEIGHT).all(axis=1) & (slope < -0.999)
    limit = np.sin(np.radians(printer.overhang_deg + ANGLE_ROOM))
    hanging = (slope < -limit) & ~on_bed & (model.areas > 1e-9)

    needs = np.zeros(len(slope), dtype=bool)
    small_holes = bridges = 0
    for region in _regions(model, hanging):
        kind = _prints_anyway(model, region, height, slope, upward, printer)
        small_holes += kind == "hole"
        bridges += kind == "bridge"
        needs[region] = kind is None

    flat = [axis for axis in range(3) if abs(up[axis]) < 0.5]
    size = np.ptp(model.points, axis=0)
    return Overhang(
        triangles=np.flatnonzero(needs),
        area=float(model.areas[needs].sum()),
        contact=float(model.areas[on_bed].sum()),
        height=float(height.max()),
        footprint=(float(size[flat[0]]), float(size[flat[1]])),
        starts_in_air=_starts_in_air(model, height, slope),
        small_holes=small_holes,
        bridges=bridges,
    )


def fits(view: Overhang, printer: PrinterSettings) -> bool:
    long, short = max(view.footprint), min(view.footprint)
    bed_long, bed_short = max(printer.bed_mm[:2]), min(printer.bed_mm[:2])
    return (
        long <= bed_long + 1e-6
        and short <= bed_short + 1e-6
        and view.height <= printer.bed_mm[2] + 1e-6
    )


def _regions(model: PrintModel, hanging: Any) -> list[Ints]:
    """Groups of hanging triangles that touch each other along an edge."""
    numbers = np.flatnonzero(hanging)
    if not len(numbers):
        return []
    place = np.full(len(hanging), -1, dtype=np.int64)
    place[numbers] = np.arange(len(numbers))
    pairs = place[model.pairs]
    pairs = pairs[(pairs >= 0).all(axis=1)]
    links = coo_matrix(
        (np.ones(len(pairs)), (pairs[:, 0], pairs[:, 1])), shape=(len(numbers), len(numbers))
    )
    count, label = connected_components(links, directed=False)
    return [numbers[label == group] for group in range(count)]


def _prints_anyway(
    model: PrintModel,
    region: Ints,
    height: Array,
    slope: Array,
    upward: Array,
    printer: PrinterSettings,
) -> Literal["hole", "bridge", "ledge"] | None:
    """Why this hanging surface needs no supports, or None when it needs them."""
    diameter = model.hole_diameter[region]
    small_hole = (diameter > 0) & (diameter <= printer.unsupported_hole_mm + 1e-6)
    if small_hole.all():
        return "hole"

    inside = np.zeros(len(slope), dtype=bool)
    inside[region] = True
    member = inside[model.pairs]
    border = member.sum(axis=1) == 1
    outer = np.where(member[border][:, 0], 1, 0)
    rows = np.flatnonzero(border)
    edge = model.pair_edges[rows]
    edge_height = height[edge].mean(axis=1)
    other = height[model.opposite[rows, outer]]
    held = (other < edge_height - SAME_HEIGHT) | (edge_height < SAME_HEIGHT)
    ends = model.points[edge]

    if held.any():
        spots = np.concatenate(
            [model.points[model.triangles[region]].reshape(-1, 3), ends.mean(axis=1)]
        )
        if _distance_to_lines(spots, ends[held]).max() <= printer.nozzle_mm + 1e-6:
            return "ledge"
    flat = slope[region] < -np.cos(np.radians(1.0))
    if (flat | small_hole).all() and _is_bridge(ends, held, upward, printer.bridge_mm):
        return "bridge"
    return None


def _distance_to_lines(points: Array, lines: Array) -> Array:
    start, along = lines[:, 0], lines[:, 1] - lines[:, 0]
    length = np.maximum((along**2).sum(-1), 1e-18)
    offset = points[:, None] - start[None]
    share = np.clip((offset * along[None]).sum(-1) / length, 0, 1)
    return np.linalg.norm(offset - share[..., None] * along[None], axis=-1).min(axis=1)


def _is_bridge(ends: Array, held: Any, upward: Array, longest: float) -> bool:
    """True when straight lines of plastic can span the surface from wall to wall.

    One direction is enough, but in this direction every line must end on a wall on both sides.
    """
    first = np.eye(3)[int(np.argmin(np.abs(upward)))]
    second = np.cross(upward, first)
    flat = np.stack([ends @ first, ends @ second], axis=-1)
    for angle in np.radians(np.arange(0, 180, 5)):
        along = flat @ np.array([np.cos(angle), np.sin(angle)])
        side = flat @ np.array([-np.sin(angle), np.cos(angle)])
        low, high = side.min(), side.max()
        if high - low < 1e-6:
            continue
        for line in low + (np.arange(40) + 0.5) / 40 * (high - low):
            crossing = (side[:, 0] - line) * (side[:, 1] - line) < 0
            if not held[crossing].all():
                break
            share = (line - side[crossing, 0]) / (side[crossing, 1] - side[crossing, 0])
            where = along[crossing, 0] + share * (along[crossing, 1] - along[crossing, 0])
            where = np.sort(where)
            if len(where) % 2 or (where[1::2] - where[::2] > longest + 1e-6).any():
                break
        else:
            return True
    return False


def _starts_in_air(model: PrintModel, height: Array, slope: Array) -> bool:
    """True when some part of the model begins above the bed with nothing below it."""
    count = len(height)
    one, two = model.pair_edges.T
    level = np.abs(height[one] - height[two]) < SAME_HEIGHT
    links = coo_matrix((np.ones(level.sum()), (one[level], two[level])), shape=(count, count))
    groups, label = connected_components(links, directed=False)
    lowest = np.ones(groups, dtype=bool)
    lowest[label[one[height[one] > height[two] + SAME_HEIGHT]]] = False
    lowest[label[two[height[two] > height[one] + SAME_HEIGHT]]] = False
    lowest[label[height < SAME_HEIGHT]] = False
    if not lowest.any():
        return False
    # At the bottom of a hollow the surface looks up. At a hanging tip it looks down.
    facing = np.zeros(groups)
    for corner in range(3):
        np.add.at(facing, label[model.triangles[:, corner]], slope * model.areas)
    return bool((lowest & (facing < -1e-9)).any())


def direction_result(
    number: int, view: Overhang, printer: PrinterSettings, factor: float | None
) -> PrintDirection:
    name, up, label = DIRECTIONS[number]
    return PrintDirection(
        id=name,
        up=up,
        label=label,
        overhang_mm2=round(view.area, 2),
        bed_contact_mm2=round(view.contact, 2),
        height_mm=round(view.height, 3),
        fits_printer=fits(view, printer),
        needs_supports=view.needs_supports,
        strength_factor=None if factor is None else round(factor, 3),
    )
