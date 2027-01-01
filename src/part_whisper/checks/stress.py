"""Judges the calculated stress. The rules are explained in docs/ENGINEERING.md.

Owner: engineering-checks.
"""

from __future__ import annotations

import itertools
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from scipy.spatial import KDTree

from part_whisper.checks import fem
from part_whisper.checks.fem import Array, CalculationError, Ints, Solution, von_mises
from part_whisper.checks.materials import GRAVITY, MATERIALS, MaterialData
from part_whisper.checks.solid import (
    Sections,
    Surface,
    Zone,
    along_edge,
    distance_to_triangles,
    find_zones,
    wall_thickness,
)
from part_whisper.contracts import Verdict

MESH_STEPS = (1.0, 0.7, 0.5)
"""Element sizes of the first, second and third calculation"""
MESH_AGREEMENT = 0.10
MORE_ELEMENTS = 1.4
"""A finer calculation has at least this many times the elements of the one before"""
MAX_ELEMENTS = 60_000
BORDERLINE_SHARE = 2 / 3
LINE_POINTS = 15
NECK_ALLOWANCE = 1.25
"""Between two sharp edges the calculated stress misses 20 to 30 % of the real force and moment at
this element size, because both ends are peaks. Measured against equilibrium in a stepped joint."""
CORNER_REACH = 5.0
"""The second bending moment of a neck comes from the part of it that is this many times as long as
the neck is thick. Further away, the load can be another one."""
ONE_WAY_BELOW = 0.1
"""A neck is bent in one direction when the smaller moment causes less than this share of the stress
of the larger one. This is the accuracy of the moments. Twice as much counts in full."""
MOST_ALONG_NECK = 200
"""Elements along the edge of a neck. More would make the calculation too slow."""
ROUGH_SHARE = 0.5
"""A neck needs at least two elements across"""
ROUGH_ERROR = 3.0
"""With fewer elements, the real stress in the neck may be this many times higher"""

Step = Callable[[float, str], None]


def verdict_for(factor: float, required: float) -> Verdict:
    """The limits decided by the owner: full factor, two thirds of it, and below."""
    if factor >= required * (1 - 1e-9):
        return "looks_ok"
    return "borderline" if factor >= required * BORDERLINE_SHARE * (1 - 1e-9) else "likely_too_weak"


# --------------------------------------------------------------------------- strength


def utilisation(stress: Array, material: MaterialData, strength: float, up: Array | None) -> Array:
    """Share of the strength that is used, per stress state (n x 6).

    Metal: von Mises stress against the yield strength. Printed plastic: the same against the
    strength along the layers, and also the pull and the shear between the layers against the lower
    strength there. The higher of the two counts.
    """
    along = von_mises(stress) / strength
    if up is None or material.layer_strength is None:
        return along
    return np.maximum(along, layer_stress(stress, up) / material.layer_strength)


def layer_stress(stress: Array, up: Array) -> Array:
    """Pull and shear on the plane between two layers, as one comparison value.

    Shear counts with the factor of the von Mises rule, because no better source was found.
    """
    xx, yy, zz, yz, xz, xy = np.moveaxis(stress, -1, 0)
    x, y, z = up
    pull = np.stack([xx * x + xy * y + xz * z, xy * x + yy * y + yz * z, xz * x + yz * y + zz * z])
    normal = pull[0] * x + pull[1] * y + pull[2] * z
    shear2 = np.maximum((pull**2).sum(axis=0) - normal**2, 0)
    return np.sqrt(np.maximum(normal, 0) ** 2 + 3 * shear2)


# ------------------------------------------------------------------------------- load


def load_force(load: Any) -> Array:
    """Newtons as a vector. X kilograms pull with X times 9.81 N."""
    size = load.force_n if load.force_n is not None else load.mass_kg * GRAVITY
    direction = np.array(load.direction, dtype=float)
    return size * direction / np.linalg.norm(direction)


def load_share(
    surface: Surface, loaded: Sequence[int], held: Sequence[int], area: str
) -> Callable[[Array], Array]:
    """Which points of the load face are pulled: 1 inside the loaded part, 0 outside.

    The "outer third" is the third of the face area that is farthest from where the part is held.
    When the whole face is equally far away, it is the third at one end of its longer side.
    """
    if area == "whole_face":
        return lambda points: np.ones(len(points))
    chosen = np.isin(surface.face, list(loaded))
    centres, weights = _small_pieces(surface.corners[chosen])
    fixed = surface.corners[np.isin(surface.face, list(held))]
    size = np.ptp(centres, axis=0)

    def far(points: Array) -> Array:
        return distance_to_triangles(points, fixed)

    score = far(centres)
    measure = far
    if np.ptp(score) < 0.05 * size.max():
        axis = int(np.argmax(size))
        middle = surface.corners[np.isin(surface.face, list(held))].mean(axis=(0, 1))[axis]
        sign = 1.0 if centres[:, axis].mean() >= middle - 1e-6 else -1.0

        def measure(points: Array) -> Array:
            return sign * points[:, axis]

        score = measure(centres)
    order = np.argsort(-score)
    reached = np.cumsum(weights[order]) >= weights.sum() / 3
    limit = score[order][int(np.argmax(reached))]
    return lambda points: (measure(points) >= limit).astype(float)


def load_pieces(case: StressCase, face: int) -> tuple[Array, Array]:
    """Small pieces of a loaded face: where they are, and the area that is pulled."""
    centres, areas = _small_pieces(case.surface.corners[case.surface.face == face])
    return centres, areas * case.share(centres)


def _small_pieces(corners: Array) -> tuple[Array, Array]:
    """Centres and areas of the triangles, cut up until they are small against the face."""
    goal = np.linalg.norm(np.ptp(corners.reshape(-1, 3), axis=0)) / 60
    for _ in range(9):
        longest = np.linalg.norm(corners - np.roll(corners, 1, axis=1), axis=2).max(axis=1)
        big = longest > goal
        if not big.any() or len(corners) > 40_000:
            break
        a, b, c = (corners[big][:, i] for i in range(3))
        ab, bc, ca = (a + b) / 2, (b + c) / 2, (c + a) / 2
        parts = [(a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca)]
        corners = np.concatenate([corners[~big], *(np.stack(part, axis=1) for part in parts)])
    cross = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    return corners.mean(axis=1), np.linalg.norm(cross, axis=1) / 2


# -------------------------------------------------------------------------- calculation


@dataclass(slots=True)
class Calculated:
    """What one mesh gives: every stress state that counts for the judgment, and where it is."""

    solution: Solution
    points: Array
    stress: Array
    outline: Ints
    """Surface triangles (numbers of nodes), four per outer side of an element"""
    left_out: Any
    """Per node of the mesh: lies in a left-out zone"""
    rough_neck: float
    """Highest share of the strength in a neck that is too narrow for the elements"""


@dataclass(slots=True)
class StressCase:
    """Everything about the loaded part that does not depend on the print direction."""

    surface: Surface
    material: MaterialData
    strength: float
    required: float
    force: Array
    held: list[int]
    loaded: list[int]
    share: Callable[[Array], Array]
    zones: list[Zone]
    thinnest: float
    mesher: fem.Mesher
    sizes: fem.SizeRule
    results: list[Calculated] = field(default_factory=list)
    buckling: float | None = None
    """How many times the load it takes until a thin wall gives way to the side"""
    buckling_spot: Array | None = None
    deadline: float = np.inf
    """Time of `time.perf_counter` at which a calculation gives up"""

    @property
    def elements(self) -> list[int]:
        return [result.solution.solid_mesh.elements for result in self.results]

    def used(self, stress: Array, up: Array | None) -> Array:
        return utilisation(stress, self.material, self.strength, up)

    def governing_strength(self, stress: Array, up: Array | None) -> float:
        """The strength that decides for one stress state: along the layers, or between them."""
        layers = self.material.layer_strength
        if up is None or layers is None:
            return self.strength
        along = float(von_mises(stress)[0]) / self.strength
        between = float(layer_stress(stress, up)[0]) / layers
        return layers if between > along else self.strength

    def worst(self, result: Calculated, up: Array | None) -> tuple[float, int]:
        used = self.used(result.stress, up)
        place = int(np.argmax(used))
        return float(used[place]), place

    def factor(self, up: Array | None) -> float:
        """Safety factor: the lower one of strength and buckling."""
        strength = self.strength_factor(up)
        return strength if self.buckling is None else min(strength, self.buckling)

    def strength_factor(self, up: Array | None) -> float:
        """Strength divided by stress on the finest mesh. If two disagree, the lower one counts."""
        used = [self.worst(result, up)[0] for result in self.results[-2:]]
        highest = max(used) if self.difference(up) > MESH_AGREEMENT else used[-1]
        return 1 / max(highest, 1e-9)

    def difference(self, up: Array | None) -> float:
        if len(self.results) < 2:
            return 0.0
        before, after = (self.worst(result, up)[0] for result in self.results[-2:])
        return abs(after - before) / max(after, 1e-12)

    @property
    def neck_too_narrow(self) -> bool:
        """A narrow neck that carries load, but is not wide enough for the smallest elements."""
        return self.results[-1].rough_neck * ROUGH_ERROR * self.required > 1

    def calculate_buckling(self) -> None:
        """Uses the equations of the last calculation, and frees their memory."""
        solution = self.results[-1].solution
        ups = np.eye(3) if self.material.printed else (None,)
        # A value that is surely higher than the strength in every direction never decides.
        enough = 2 * max(self.required, *(self.strength_factor(up) for up in ups))
        try:
            self.buckling, self.buckling_spot = fem.buckling(solution, enough, self.deadline)
        finally:
            solution.system = None

    def calculate(self, most: int = MAX_ELEMENTS) -> bool:
        """Add the next finer calculation. False when the part is too large for a finer one."""
        number = len(self.results)
        if number >= len(MESH_STEPS):
            return False
        room = most / (3.0 if number == 0 else 1.0)
        least = MORE_ELEMENTS * self.elements[-1] if number else 0
        factor = MESH_STEPS[number]
        for _ in range(6):
            mesh = self.mesher.mesh(self.sizes.scaled(factor))
            if mesh.elements > room:
                factor *= 1.1 * (mesh.elements / room) ** (1 / 3)
            elif mesh.elements < least:
                factor *= 0.8
            else:
                break
        else:
            if number:
                return False
            raise CalculationError("The part has too many small details for this calculation.")
        if number == 0:
            self.sizes = self.sizes.scaled(factor)
        load = fem.Load(self.loaded, self.force, self.share)
        fem.check_time(self.deadline)
        elastic = self.material.stiffness, self.material.poisson
        solution = fem.solve(mesh, self.held, load, *elastic, self.deadline)
        if number:
            solution.system = None  # only the first one is needed again, for the buckling
        self.results.append(self._judge(solution))
        return True

    def _judge(self, solution: Solution) -> Calculated:
        outline = _outline(solution)
        points, stress = _surface_points(solution, outline)
        keep = ~in_zones(self.zones, points)
        inner = np.ones(len(solution.nodes), dtype=bool)
        inner[outline.ravel()] = False
        left_out = in_zones(self.zones, solution.nodes)
        inner &= ~left_out
        line_points, line_stress, rough = section_stress(solution, self.zones)
        return Calculated(
            solution,
            np.concatenate([points[keep], solution.nodes[inner], line_points]),
            np.concatenate([stress[keep], solution.node_stress[inner], line_stress]),
            outline,
            left_out,
            float(self.used(line_stress[rough], None).max()) if rough.any() else 0.0,
        )


def _outline(solution: Solution) -> Ints:
    """The surface as triangles between nodes: every outer element side becomes four triangles."""
    mesh = solution.solid_mesh.mesh
    facets = solution.solid_mesh.facets
    a, b, c = np.asarray(mesh.facets)[:, facets]
    offset = mesh.p.shape[1]
    edges = np.sort(np.asarray(mesh.edges), axis=0)
    big = np.int64(offset + 1)
    keys = edges[0].astype(np.int64) * big + edges[1]
    order = np.argsort(keys)

    def middle(p: Ints, q: Ints) -> Ints:
        wanted = np.minimum(p, q).astype(np.int64) * big + np.maximum(p, q)
        return offset + order[np.searchsorted(keys[order], wanted)]

    ab, bc, ca = middle(a, b), middle(b, c), middle(c, a)
    parts = [(a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca)]
    triangles = np.stack([np.stack(part, axis=1) for part in parts], axis=1).reshape(-1, 3)
    # Turn every triangle so that it faces outward, away from the element behind it.
    behind = np.asarray(mesh.p.T[mesh.t.T].mean(axis=1))[np.asarray(mesh.f2t)[0, facets]]
    corner = solution.nodes[triangles]
    normal = np.cross(corner[:, 1] - corner[:, 0], corner[:, 2] - corner[:, 0])
    inward = ((corner.mean(axis=1) - np.repeat(behind, 4, axis=0)) * normal).sum(-1) < 0
    triangles[inward] = triangles[inward][:, ::-1]
    return triangles.astype(np.int64)


def _surface_points(solution: Solution, outline: Ints) -> tuple[Array, Array]:
    """Points on the surface, closer together than the nodes, with the averaged stress there."""
    weights = (
        np.array([[6, 0, 0], [0, 6, 0], [0, 0, 6], [3, 3, 0], [0, 3, 3], [3, 0, 3], [2, 2, 2]]) / 6
    )
    points = np.einsum("wk,tkc->twc", weights, solution.nodes[outline]).reshape(-1, 3)
    stress = np.einsum("wk,tkc->twc", weights, solution.node_stress[outline]).reshape(-1, 6)
    return points, stress


def in_zones(zones: Sequence[Zone], points: Array) -> Any:
    """True for every point that lies in a left-out zone."""
    found = np.zeros(len(points), dtype=bool)
    groups: dict[float, list[Array]] = {}
    for zone in zones:
        for row in range(len(zone.points)):
            radius = float(zone.radius[row])
            ends = [zone.points[row]]
            for other in (row - 1, row + 1):
                if 0 <= other < len(zone.points):
                    ends.append((zone.points[row] + zone.points[other]) / 2)
                else:
                    inner = zone.points[row - 1 if other > row else row + 1]
                    ends.append(zone.points[row] + (zone.points[row] - inner) / 2)
            groups.setdefault(round(radius, 2), []).append(_fill(ends, radius / 4))
    for radius, pieces in groups.items():
        tree = KDTree(np.concatenate(pieces))
        distance, _ = tree.query(points, distance_upper_bound=radius)
        found |= distance < radius
    return found


def _fill(ends: list[Array], spacing: float) -> Array:
    middle, *others = ends
    rows = [middle[None]]
    for other in others:
        count = max(2, int(np.ceil(np.linalg.norm(other - middle) / spacing)) + 1)
        rows.append(middle + np.linspace(0, 1, count)[1:, None] * (other - middle))
    return np.concatenate(rows)


def section_stress(solution: Solution, zones: Sequence[Zone]) -> tuple[Array, Array, Any]:
    """The stress that force and bending moment cause in the wall at every sharp edge.

    The calculated stress along a line through the wall is replaced by the straight line with the
    same force and the same moment ("stress linearization"). It has no artificial peak, and it
    shows a wall that is really too thin even when its surface lies in a left-out zone.

    Returns places, stress, and which of them lie in a neck that the elements are too large for.
    """
    rows = [section for zone in zones for section in zone.sections]
    if not rows:
        return np.empty((0, 3)), np.empty((0, 6)), np.empty(0, dtype=bool)
    starts = np.concatenate([row.starts for row in rows])
    directions = np.concatenate([row.directions for row in rows])
    lengths = np.concatenate([row.lengths for row in rows])
    place, share = (np.concatenate(item) for item in zip(*map(_line_points, rows), strict=True))
    points = starts[:, None] + directions[:, None] * (place * lengths[:, None])[..., None]
    stress, size = solution.stress_at(points.reshape(-1, 3))
    stress = stress.reshape(len(starts), LINE_POINTS, 6)
    rough = np.median(size.reshape(len(starts), LINE_POINTS), axis=1) > ROUGH_SHARE * lengths
    rough &= np.concatenate([np.full(len(row.starts), row.neck is not None) for row in rows])
    mean = (stress * share[..., None]).sum(axis=1)
    lever = 1 - 2 * place
    lever /= (share * lever**2).sum(axis=1, keepdims=True)
    bending = (stress * (share * lever)[..., None]).sum(axis=1)
    # Only the components inside the plane of the wall take part in bending.
    full = np.empty((len(starts), 3, 3))
    for k, (i, j) in enumerate(fem.VOIGT):
        full[:, i, j] = full[:, j, i] = bending[:, k]
    flat = np.eye(3)[None] - directions[:, :, None] * directions[:, None, :]
    full = flat @ full @ flat
    bending = np.stack([full[:, i, j] for i, j in fem.VOIGT], axis=1)

    corners: list[_Corner] = []
    begin = 0
    for row in rows:
        part = slice(begin, begin + len(row.starts))
        weights = _neighbours(row)
        if row.neck is not None:
            mean[part] = NECK_ALLOWANCE * _carried(mean[part], row.neck)
            bending[part] = NECK_ALLOWANCE * _carried(bending[part], row.neck)
            corners += _corners(row, row.neck, weights, begin)
        mean[part], bending[part] = weights @ mean[part], weights @ bending[part]
        begin = part.stop
    found = [(starts, mean + bending, rough)]
    found += [(starts + directions * lengths[:, None], mean - bending, rough)]
    for corner, missing in _second_moment(solution, corners):
        both = np.stack([mean[corner.line] + bending[corner.line]] * 2)
        both[1] -= 2 * bending[corner.line]
        found.append((corner.ends, both + missing, rough[[corner.line] * 2]))
    places, stress, rough = (np.concatenate(item) for item in zip(*found, strict=True))
    return places, stress, rough


@dataclass(slots=True)
class _Corner:
    """One side of a neck, where the edge at its outermost line ends."""

    line: int
    """Number of the outermost line"""
    ends: Array
    """The two corners at this side"""
    plane: Array
    """Normal of the cross-section"""
    grid: Array
    """Places all over the cross-section, along the edge x across"""
    left: float
    """Share of the second bending stress that the outermost line does not show"""


def _corners(row: Sections, plane: Array, weights: Array, begin: int) -> list[_Corner]:
    """Both sides of every neck that these lines belong to. `begin` is the number of the first."""
    count = len(row.starts)
    breaks = [i + 1 for i in range(count - 1) if not _belong_together(row, i)]
    place, _ = _closer_at_the_ends()
    ends = row.starts + row.directions * row.lengths[:, None]
    found = []
    for first, last in itertools.pairwise([0, *breaks, count]):
        if last - first < 2:
            continue
        # The lines stand in the middle of equal shares of the edge, so it goes on at both ends.
        lines = np.hstack([row.starts, ends])[first:last]
        before, after = 1.5 * lines[0] - 0.5 * lines[1], 1.5 * lines[-1] - 0.5 * lines[-2]
        outline = np.vstack([before, lines, after])
        steps = np.linalg.norm(np.diff(outline[:, :3], axis=0), axis=1)
        along = np.concatenate([[0.0], np.cumsum(steps)])
        reach = min(CORNER_REACH * float(np.median(row.lengths[first:last])), float(along[-1]))
        averaged = weights[first:last, first:last] @ along[1:-1]
        for line, corner, side, way in (
            (first, before, 0.0, reach),
            (last - 1, after, float(along[-1]), -reach),
        ):
            at = side + way * place
            edges = np.stack([np.interp(at, along, outline[:, k]) for k in range(6)], axis=1)
            near, far = edges[:, None, :3], edges[:, None, 3:]
            grid = near + (far - near) * place[:, None]
            left = 2 * abs(float(averaged[line - first]) - side) / reach
            found.append(_Corner(begin + line, corner.reshape(2, 3), plane[line], grid, left))
    return found


def _second_moment(
    solution: Solution, corners: Sequence[_Corner]
) -> Iterator[tuple[_Corner, Array]]:
    """What a second bending moment adds to the outermost lines of a neck, out to its corners.

    A neck that is bent in two directions at once has its highest stress in a corner, and no line
    lies there. As in a calculation by hand, both bending moments of the cross-section count. They
    come from all of its area, because a single line depends on a few elements.
    """
    if not corners:
        return
    stress, _ = solution.stress_at(np.concatenate([item.grid.reshape(-1, 3) for item in corners]))
    place, share = _closer_at_the_ends()
    lever = 1 - 2 * place
    size = share @ lever**2
    for item, state in zip(corners, np.split(stress, len(corners)), strict=True):
        plane = np.broadcast_to(item.plane, (len(state), 3))
        pull = _on_plane(state, plane)[0].reshape(len(place), len(place))
        first, second = share @ pull @ (share * lever) / size, (share * lever) @ pull @ share / size
        low, high = sorted((abs(first), abs(second)))
        counts = float(np.clip(low / max(ONE_WAY_BELOW * high, 1e-12) - 1, 0, 1))
        if counts:
            more = NECK_ALLOWANCE * counts * item.left * second
            yield item, _as_stress(np.array([more]), np.zeros((1, 3)), item.plane[None])


def _carried(stress: Array, plane: Array) -> Array:
    """Only the stress that acts on a cross-section, which is the part that carries the load there.

    The same as in a calculation by hand. The rest belongs to the peaks at the two edges.
    """
    return _as_stress(*_on_plane(stress, plane), plane)


def _on_plane(stress: Array, plane: Array) -> tuple[Array, Array]:
    """Pull across a plane, and the shear along it as a vector."""
    full = np.empty((len(stress), 3, 3))
    for k, (i, j) in enumerate(fem.VOIGT):
        full[:, i, j] = full[:, j, i] = stress[:, k]
    pull = np.einsum("nij,nj->ni", full, plane)
    straight = (pull * plane).sum(-1)
    return straight, pull - straight[:, None] * plane


def _as_stress(straight: Array, along: Array, plane: Array) -> Array:
    """The stress state with only this pull and this shear on the plane."""
    both = plane[:, :, None] * (straight[:, None] * plane + 2 * along)[:, None, :]
    both = (both + both.swapaxes(1, 2)) / 2
    return np.stack([both[:, i, j] for i, j in fem.VOIGT], axis=1)


def _line_points(row: Sections) -> tuple[Array, Array]:
    """Where a line is read, from 0 to 1, and how much each point counts.

    The points of a line that starts at a sharp edge are closer together at its ends, because the
    stress rises steeply there.
    """
    place = (np.arange(LINE_POINTS) + 0.5) / LINE_POINTS
    share = np.full(LINE_POINTS, 1 / LINE_POINTS)
    if not row.shifted:
        place, share = _closer_at_the_ends()
    shape = (len(row.starts), LINE_POINTS)
    return np.broadcast_to(place, shape), np.broadcast_to(share, shape)


def _closer_at_the_ends() -> tuple[Array, Array]:
    place = (np.arange(LINE_POINTS) + 0.5) / LINE_POINTS
    share = place * (1 - place)
    return place**2 * (3 - 2 * place), share / share.sum()


def _neighbours(row: Sections) -> Array:
    """Each section is averaged with the ones beside it, which evens out the single elements."""
    count = len(row.starts)
    weights = np.eye(count)
    for i in range(count - 1):
        if _belong_together(row, i):
            weights[i, i + 1] = weights[i + 1, i] = 0.5
    return weights / weights.sum(axis=1, keepdims=True)


def _belong_together(row: Sections, i: int) -> bool:
    """Is the next line along the edge close by, and does it run in the same direction?"""
    apart = np.linalg.norm(row.starts[i + 1] - row.starts[i])
    alike = row.directions[i] @ row.directions[i + 1] > 0.98
    return bool(alike and apart <= max(row.lengths[i], row.lengths[i + 1]))


def prepare(
    solid: Any,
    surface: Surface,
    held: list[int],
    loaded: list[int],
    load: Any,
    material_name: Any,
    required: float,
) -> StressCase:
    """Collect what the calculation needs. Nothing here depends on a calculated stress."""
    material = MATERIALS[material_name]
    size = np.ptp(surface.points, axis=0)
    zones = find_zones(solid, surface, held)
    places, thickness = wall_thickness(surface)
    if not len(thickness):
        places, thickness = surface.centres, np.full(len(surface.centres), size.min())
    thinnest = float(np.percentile(thickness, 1))
    return StressCase(
        surface=surface,
        material=material,
        strength=material.strength_for(float(size.min())),
        required=required,
        force=load_force(load),
        held=held,
        loaded=loaded,
        share=load_share(surface, loaded, held, load.area),
        zones=zones,
        thinnest=thinnest,
        mesher=fem.Mesher(solid, surface),
        sizes=_size_rule(size, places, thickness, zones),
    )


def _size_rule(size: Array, places: Array, thickness: Array, zones: Sequence[Zone]) -> fem.SizeRule:
    """Elements a little smaller than the wall is thick, and as small as the zone at sharp edges."""
    largest = float(size.max()) / 8
    smallest = float(size.max()) / 200
    chosen = np.unique(np.linspace(0, len(places) - 1, min(len(places), 1500)).astype(int))
    points = [places[chosen]]
    sizes = [np.clip(0.7 * thickness[chosen], smallest, largest)]
    for zone in zones:
        points.append(zone.points)
        sizes.append(np.clip(zone.radius, smallest, largest))
        if zone.tight:
            # The moment in a neck is right only with small elements along the whole edge.
            length = float(np.linalg.norm(zone.points[-1] - zone.points[0]))
            small = min(max(float(zone.radius.min()), length / MOST_ALONG_NECK), largest)
            row = along_edge(zone, small)
            points.append(row)
            sizes.append(np.full(len(row), small))
    return fem.SizeRule(largest, np.concatenate(points), np.concatenate(sizes))
