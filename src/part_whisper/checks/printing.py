"""The print check: six directions, overhangs, print bed, height, wall thickness and how firmly the
part stands.

The limits and their sources are in docs/ENGINEERING.md.

Owner: engineering-checks.
"""

# OCP comes without type information, so its names can't be checked.
# pyright: reportAttributeAccessIssue=false

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Literal

import cadquery as cq
import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Surface
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import ConvexHull, QhullError

from part_whisper.built_part import Triangles
from part_whisper.checks.solid import Array, Ints, triangle_normals
from part_whisper.contracts import PrintDirection, PrinterSettings, Verdict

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
SMALLEST_STEP = 0.05
"""mm. Steps lower than this can't be printed: it is half of the thinnest usual layer."""
ANGLE_ROOM = 1.5
"""Degrees. A surface at exactly the limit still counts as printable, also when it is round and its
flat triangles lean a little more than the real surface."""
SMALLEST_OVERHANG = 0.5
"""mm2. Less than this is rounding."""
LEDGE_LINES = 2.0
"""A ledge may reach out this many printed lines without supports"""
FIRST_LAYER = 0.2
"""mm. The usual height of the first layer. What it covers is the area the part stands on."""
PRINT_SPEED = 300.0
"""mm/s. The fastest speed in the standard profile of a common fast printer"""
BRIM_SCALE = 1920.0
"""mm/s. The constant of the brim rule of Bambu Studio and OrcaSlicer"""
SMALLEST_BRIM = 5.0
"""mm. Both programs leave out a brim that would be narrower than this"""
LARGEST_BRIM = 18.0
"""mm. Both programs never make a brim wider than this"""
LEAN_ROOM = 0.01
"""mm. Less than this beside the foot is rounding."""


@dataclass(slots=True)
class Stand:
    """How firmly the part stands on the print bed in one direction."""

    area: float
    """mm2 that the first layer covers"""
    width: float
    """mm. The outer outline of this area in its narrowest direction"""
    brim: float
    """mm. The brim that a slicer would print because of the height. It can be far above the
    largest one, and then a brim alone may not be enough."""
    lean: float
    """mm that the center of mass lies outside of the outline, 0 when it is above the area"""

    @property
    def too_tall(self) -> bool:
        return self.brim >= SMALLEST_BRIM - 1e-6

    @property
    def leans(self) -> bool:
        return self.lean > LEAN_ROOM

    @property
    def could_fall(self) -> bool:
        return self.too_tall or self.leans

    @property
    def useful_brim(self) -> float:
        """The brim to advise, in whole mm"""
        return max(float(math.ceil(min(self.brim, LARGEST_BRIM) - 1e-6)), SMALLEST_BRIM)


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
    stand: Stand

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
    center: Array
    """Center of mass"""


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
    return PrintModel(
        points,
        triangles,
        normals,
        areas,
        np.stack([owner[twin], owner[twin + 1]], axis=1),
        edges[twin],
        np.stack([third[twin], third[twin + 1]], axis=1),
        _hole_walls(solid, points[triangles], normals),
        np.array(solid.Center().toTuple()),
    )


def _hole_walls(solid: Any, corners: Array, normals: Array) -> Array:
    diameter = np.zeros(len(corners))
    for face in solid.Faces():
        if face.geomType() != "CYLINDER":
            continue
        cylinder = BRepAdaptor_Surface(face.wrapped).Cylinder()
        radius = cylinder.Radius()
        middle = cq.Vector(cylinder.Axis().Location())
        base = np.array(middle.toTuple())
        line = np.array(cq.Vector(cylinder.Axis().Direction()).toTuple())
        offset = corners - base
        across = offset - (offset @ line)[..., None] * line
        on_wall = (np.abs(np.linalg.norm(across, axis=-1) - radius) < 1e-3).all(axis=1)
        inward = (normals * across.mean(axis=1)).sum(-1) < 0
        diameter[on_wall & inward] = 2 * radius
    return diameter


def look_from(
    model: PrintModel, up: tuple[float, float, float], printer: PrinterSettings
) -> Overhang:
    """Overhangs, print bed and height for one direction."""
    upward = np.array(up)
    height = model.points @ upward
    height -= height.min()
    at = height[model.triangles]
    slope = model.normals @ upward
    on_bed = (at < SMALLEST_STEP).all(axis=1) & (slope < -0.999)
    limit = np.sin(np.radians(printer.overhang_deg + ANGLE_ROOM))
    hanging = (slope < -limit) & ~on_bed & (model.areas > 1e-9)
    # The roof of a small round hole, or of the round end of a slot, holds itself.
    small_hole = (model.hole_diameter > 0) & (
        model.hole_diameter <= printer.unsupported_hole_mm + 1e-6
    )
    hanging &= ~small_hole

    needs = np.zeros(len(slope), dtype=bool)
    # Two hanging surfaces with only a tiny step between them are one surface in the print.
    tiny = (np.ptp(at, axis=1) < SMALLEST_STEP) & (np.abs(slope) < 0.1)
    for region in _regions(model, hanging | tiny):
        real = region[hanging[region]]
        if len(real):
            needs[real] = not _prints_anyway(model, region, real, height, slope, upward, printer)

    flat = [axis for axis in range(3) if abs(up[axis]) < 0.5]
    size = np.ptp(model.points, axis=0)
    return Overhang(
        triangles=np.flatnonzero(needs),
        area=float(model.areas[needs].sum()),
        contact=float(model.areas[on_bed].sum()),
        height=float(height.max()),
        footprint=(float(size[flat[0]]), float(size[flat[1]])),
        starts_in_air=_starts_in_air(model, height, slope),
        stand=_stand(model, height, upward),
    )


def _stand(model: PrintModel, height: Array, upward: Array) -> Stand:
    """Height, foot and center of mass. The rule is explained in docs/ENGINEERING.md, section 9."""
    first = np.eye(3)[int(np.argmin(np.abs(upward)))]
    flat = np.stack([first, np.cross(upward, first)])
    start, end = np.moveaxis(_first_layer(model, height) @ flat.T, 1, 0)
    # Area, center and second moments of the cross-section, from the lines around it.
    cross = start[:, 0] * end[:, 1] - start[:, 1] * end[:, 0]
    cross = cross if cross.sum() >= 0 else -cross
    area = float(cross.sum() / 2)
    nothing = Stand(area=0.0, width=0.0, brim=np.inf, lean=0.0)
    if area < 1e-6:
        return nothing
    middle = ((start + end) * cross[:, None]).sum(axis=0) / (6 * area)
    both = start + end
    moments = sum((p * cross[:, None]).T @ p for p in (start, end, both)) / 24
    moments = moments - area * np.outer(middle, middle)
    try:
        hull = ConvexHull(np.concatenate([start, end]))
    except QhullError:
        return nothing
    sides = hull.equations[:, :2]
    width = np.ptp(hull.points[hull.vertices] @ sides.T, axis=0)
    stiff = np.einsum("ki,ij,kj->k", sides, moments, sides)
    tall = float(height.max())
    brims = tall**2 * width / np.maximum(stiff, 1e-12) / BRIM_SCALE * PRINT_SPEED
    lean = (hull.equations[:, :2] @ (flat @ model.center) + hull.equations[:, 2]).max()
    return Stand(area, float(width.min()), float(brims.max()), max(float(lean), 0.0))


def _first_layer(model: PrintModel, height: Array) -> Array:
    """The outline of the part in the middle of the first layer: start and end of every line, all
    with the material on the same side. Lines x 2 x 3."""
    level = min(FIRST_LAYER, float(height.max())) / 2
    above = height[model.triangles] > level
    cut = np.flatnonzero(above.any(axis=1) & ~above.all(axis=1))
    here, above = model.triangles[cut], above[cut]
    after, next_above = np.roll(here, -1, axis=1), np.roll(above, -1, axis=1)
    ends = []
    for crossing in (above & ~next_above, ~above & next_above):  # one of each in every triangle
        one, two = here[crossing], after[crossing]
        share = (level - height[one]) / (height[two] - height[one])
        ends.append(model.points[one] + share[:, None] * (model.points[two] - model.points[one]))
    return np.stack(ends, axis=1)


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
    real: Ints,
    height: Array,
    slope: Array,
    upward: Array,
    printer: PrinterSettings,
) -> bool:
    """True for a narrow ledge, and for a flat surface that plastic can bridge.

    `region` also holds the tiny steps between the hanging surfaces, `real` leaves them out.
    """
    inside = np.zeros(len(slope), dtype=bool)
    inside[region] = True
    member = inside[model.pairs]
    border = member.sum(axis=1) == 1
    outer = np.where(member[border][:, 0], 1, 0)
    rows = np.flatnonzero(border)
    edge = model.pair_edges[rows]
    edge_height = height[edge].mean(axis=1)
    other = height[model.opposite[rows, outer]]
    held = (other < edge_height - SAME_HEIGHT) | (edge_height < SMALLEST_STEP)
    ends = model.points[edge]

    if held.any():
        spots = np.concatenate(
            [model.points[model.triangles[region]].reshape(-1, 3), ends.mean(axis=1)]
        )
        if _distance_to_lines(spots, ends[held]).max() <= LEDGE_LINES * printer.nozzle_mm + 1e-6:
            return True
    flat = slope[real] < -np.cos(np.radians(1.0))
    return bool(flat.all()) and _is_bridge(ends, held, upward, printer.bridge_mm)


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
    lowest[label[height < SMALLEST_STEP]] = False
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
        could_fall=view.stand.could_fall,
        strength_factor=None if factor is None else round(factor, 3),
    )


# ---------------------------------------------------------------------------- choosing

_ORDER: dict[bool, list[tuple[Verdict, bool]]] = {
    # Supports were ruled out by the user: a borderline part without them comes before a part that
    # looks OK but needs them. A part that is likely too weak never does.
    True: [
        ("looks_ok", False),
        ("borderline", False),
        ("looks_ok", True),
        ("borderline", True),
        ("likely_too_weak", False),
        ("likely_too_weak", True),
    ],
    # Otherwise strength comes first, because supports can be removed after printing.
    False: [
        ("looks_ok", False),
        ("looks_ok", True),
        ("borderline", False),
        ("borderline", True),
        ("likely_too_weak", False),
        ("likely_too_weak", True),
    ],
}


def rank(
    view: Overhang,
    printer: PrinterSettings,
    verdict: Verdict | None,
    spare: float | None,
    no_supports: bool,
) -> tuple[float, ...]:
    """Smaller is better. `spare` is the safety factor divided by the required one.

    Whether the part could fall over in the printer only decides between directions that are equal
    in strength and supports.
    """
    group = _ORDER[no_supports].index((verdict or "looks_ok", view.needs_supports))
    # Small differences in strength must not decide, and more than twice the need helps nobody.
    strength = 0.0 if spare is None else -round(min(spare, 2.0) * 5) / 5
    return (
        0.0 if fits(view, printer) else 1.0,
        group,
        round(view.area, 1),
        strength,
        1.0 if view.stand.could_fall else 0.0,
        -round(view.contact, 1),
        round(view.height, 1),
    )


def firmer(
    number: int, views: list[Overhang], verdicts: list[Verdict | None], printer: PrinterSettings
) -> int | None:
    """Another direction in which the part stands firmly and that passes as well: it fits, needs no
    supports, and the strength looks OK or was not checked. The one with the largest foot."""
    good = [
        i
        for i, view in enumerate(views)
        if i != number
        and not view.stand.could_fall
        and not view.needs_supports
        and fits(view, printer)
        and verdicts[i] in (None, "looks_ok")
    ]
    return max(good, key=lambda i: views[i].stand.area, default=None)


def explain(
    number: int,
    views: list[Overhang],
    verdicts: list[Verdict | None],
    spares: list[float | None],
    printer: PrinterSettings,
) -> str:
    """One sentence on why this direction was chosen, compared with the best other one."""
    label = DIRECTIONS[number][2]
    chosen = views[number]
    start = (
        f"Printed {label}, the part needs {'supports' if chosen.needs_supports else 'no supports'}"
    )
    spare = spares[number]
    others = [i for i in range(len(views)) if i != number and fits(views[i], printer)]

    def weaker(i: int) -> bool:
        other = spares[i]
        return spare is not None and other is not None and min(other, 2.0) < 0.95 * min(spare, 2.0)

    if not chosen.needs_supports:
        rivals = [i for i in others if not views[i].needs_supports and weaker(i)]
        if rivals:
            # Name the one that looks most tempting on the print bed.
            rival = max(rivals, key=lambda i: views[i].contact)
            return (
                f"{start} and is stronger than {DIRECTIONS[rival][2]}, because there the load "
                "pulls more at the joints between the layers."
            )
        strong = [i for i in others if views[i].needs_supports and spare is not None]
        better = [i for i in strong if (spares[i] or 0) > 1.1 * (spare or 0)]
        if better and verdicts[number] != "looks_ok":
            best = max(better, key=lambda i: spares[i] or 0)
            return f"{start}, but it would be stronger {DIRECTIONS[best][2]}, with supports."
        if chosen.stand.could_fall:
            return f"{start}, but it does not stand firmly on the print bed."
        if any(views[i].needs_supports for i in others):
            return f"{start}, and it lies well on the print bed."
        return f"{start}, like in every other direction, and it lies well on the print bed."
    free = [i for i in others if not views[i].needs_supports and weaker(i)]
    if free:
        rival = max(free, key=lambda i: spares[i] or 0)
        return (
            f"{start}, but it is stronger than {DIRECTIONS[rival][2]}, where no supports are "
            "needed but the load pulls more at the joints between the layers."
        )
    return f"{start}, because parts of it hang over in every direction. This one needs the fewest."
