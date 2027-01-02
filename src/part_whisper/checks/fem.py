"""The stress calculation: mesh with Netgen, equations with scikit-fem and pyamg.

Linear static calculation with second-order tetrahedra. All lengths in mm, forces in N, so that
stresses come out in MPa.

Owner: engineering-checks.
"""

from __future__ import annotations

import contextlib
import tempfile
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pyamg
import scipy.sparse as sparse
from netgen import meshing as _meshing
from netgen import occ as _occ
from numpy.typing import NDArray
from pyamg.multilevel import MultilevelSolver
from pyamg.relaxation.smoothing import change_smoothers
from scipy.linalg import cho_factor, cho_solve
from scipy.sparse.linalg import ArpackError, LinearOperator, eigsh, splu
from scipy.spatial import KDTree
from skfem import Basis, ElementTetP2, FacetBasis, MeshTet

from part_whisper.checks.solid import Surface

Array = NDArray[np.float64]
Ints = NDArray[np.int64]

# Netgen brings no type information on Linux, so the type checker knows none of its names there.
netgen: Any = _meshing
occ: Any = _occ

netgen.SetMessageImportance(0)

SOLVER_TOLERANCE = 1e-5
MAX_STEPS = 400
USUAL_STEPS = 80
"""Compact parts need 10 to 45 steps. Above this, the direct solution is faster."""
EARLY_STEPS = 20
EARLY_REST = 0.5
"""When more than this share of the rest is left after the early steps, the direct solution is tried
at once. Compact parts are below 0.1 then, and thin webs above 0.8."""
DIRECT_LIMIT = 150_000
"""Largest number of unknowns for the direct solution, because of its memory. A larger part, and one
that needs more memory than there is, goes on with the iteration."""
DIRECT_SECONDS = 45.0
"""The direct solution can't be stopped, so it is not started with less time than this left"""
DIRECT_BYTES = 720
"""SuperLU first asks for this much memory per entry of the matrix, and halves it until it fits"""
DIRECT_LEAST = 1 / 4
"""The direct solution needs at least this share of it. Measured: 1/6 to 1/4."""
DIRECT_ROOM = 300 * 1024**2
"""Memory that has to stay free beside it, for the work of the direct solution"""
BUCKLING_SHAPES = 3
BUCKLING_STEPS = 40
PATIENCE = 10
"""This many times more steps are allowed when the direct solution is not possible"""
BUCKLING_RESIDUAL = 0.005
"""The buckling value counts only when the rest of its equation is smaller than this share"""
CYCLE_QUALITY = 13.0
"""The multigrid cycle may make the rest look smaller than it is, by at most this factor. It follows
from `USUAL_STEPS`: conjugate gradients reach 1e-5 in n steps when sqrt(condition) is about n / 6.
Parts that needed more steps get a larger factor."""
NO_PRESSURE = 1e-6
"""Nothing in the part is pressed together when the load takes away less stiffness than this"""
VOIGT = ((0, 0), (1, 1), (2, 2), (1, 2), (0, 2), (0, 1))


class CalculationError(RuntimeError):
    """The stress can't be calculated. The message is written for the user."""


# --------------------------------------------------------------------------------- mesh


@dataclass(slots=True)
class SolidMesh:
    mesh: MeshTet
    facets: Ints
    """Numbers of the outer facets in `mesh`"""
    facet_face: Ints
    """Number of the face of the solid for each outer facet"""

    @property
    def elements(self) -> int:
        return int(self.mesh.t.shape[1])


@dataclass(slots=True)
class SizeRule:
    """Wanted element size at points of the part, and the size everywhere else."""

    largest: float
    points: Array
    sizes: Array

    def scaled(self, factor: float) -> SizeRule:
        return SizeRule(self.largest * factor, self.points, self.sizes * factor)


class Mesher:
    """Keeps the geometry for Netgen, so that it is handed over only once."""

    def __init__(self, solid: Any, surface: Surface) -> None:
        # CadQuery and Netgen bring their own copy of Open CASCADE, so the shape goes by file.
        with tempfile.TemporaryDirectory(prefix="part-whisper-") as folder:
            path = Path(folder) / "part.brep"
            # A copy has no triangles of the 3D view. They would change the mesh and the result.
            solid.copy().exportBrep(str(path))
            self._geometry = occ.OCCGeometry(str(path))
        self._face_numbers = self._match(surface)

    def _match(self, surface: Surface) -> Ints:
        """Netgen face number to our face number, by position and area."""
        ours = np.array([(*face.Center().toTuple(), face.Area()) for face in surface.faces])
        numbers = []
        for face in self._geometry.shape.faces:
            centre = face.center
            theirs = np.array([centre.x, centre.y, centre.z, face.mass])
            away = np.abs(ours - theirs).max(axis=1)
            best = int(np.argmin(away))
            if away[best] > 1e-2 + 1e-4 * abs(theirs[3]):
                raise CalculationError("The part could not be handed to the mesh generator.")
            numbers.append(best)
        return np.array(numbers, dtype=np.int64)

    def mesh(self, rule: SizeRule) -> SolidMesh:
        parameters = netgen.MeshingParameters(maxh=rule.largest, grading=0.35)
        for point, size in zip(rule.points, rule.sizes, strict=True):
            parameters.RestrictH(float(point[0]), float(point[1]), float(point[2]), float(size))
        try:
            raw = self._geometry.GenerateMesh(mp=parameters)
        except Exception as error:
            raise CalculationError("The part could not be divided into small elements.") from error
        points = raw.Coordinates().astype(np.float64)
        volume = raw.Elements3D().NumPy()
        outside = raw.Elements2D().NumPy()
        if not len(volume):
            raise CalculationError("The part could not be divided into small elements.")
        tets = volume["nodes"][:, :4].astype(np.int64) - 1
        corners = np.sort(outside["nodes"][:, :3].astype(np.int64) - 1, axis=1)
        faces = self._face_numbers[
            np.array([face.surfnr - 1 for face in raw.FaceDescriptors()], dtype=np.int64)[
                outside["index"].astype(np.int64) - 1
            ]
        ]
        mesh = MeshTet(np.ascontiguousarray(points.T), np.ascontiguousarray(tets.T))
        order = np.sort(np.asarray(mesh.facets), axis=0).T
        big = np.int64(len(points) + 1)
        keys = (order[:, 0] * big + order[:, 1]) * big + order[:, 2]
        wanted = (corners[:, 0] * big + corners[:, 1]) * big + corners[:, 2]
        sorting = np.argsort(keys)
        place = np.searchsorted(keys[sorting], wanted)
        facets = sorting[np.minimum(place, len(keys) - 1)]
        if not np.array_equal(keys[facets], wanted):
            raise CalculationError("The mesh of the part has gaps.")
        return SolidMesh(mesh, facets, faces)


# -------------------------------------------------------------------------- calculation


@dataclass(slots=True)
class Load:
    """A force in newtons, spread over the faces in proportion to `share` (0 to 1 per point)."""

    faces: Sequence[int]
    force: Array
    share: Callable[[Array], Array]


@dataclass(slots=True)
class _System:
    """The equations of a solution, kept until the buckling calculation is done."""

    stiffness: Any
    solver: MultilevelSolver
    free: Ints
    factor: Any = None
    """The equations solved directly (SuperLU), when the iteration was too slow"""
    steps: int = 0
    """Steps of the iteration"""


@dataclass(slots=True)
class Solution:
    solid_mesh: SolidMesh
    nodes: Array
    """Position of every node (corners first, then the middle of every element edge)"""
    element_nodes: Ints
    displacement: Array
    """mm, per node"""
    element_stress: Array
    """MPa, element x 4 corners x 6 (xx yy zz yz xz xy). Linear inside an element."""
    node_stress: Array
    """MPa, per node, averaged over the elements around it"""
    steps: int
    held: Ints
    system: _System | None = None

    def stress_at(self, points: Array) -> tuple[Array, Array]:
        """Stress at points inside the part, straight from the element each one lies in, and the
        size of that element."""
        mesh = self.solid_mesh.mesh
        corners = mesh.p.T[mesh.t.T]
        tree = KDTree(corners.mean(axis=1))
        count = min(40, len(corners))
        _, near = tree.query(points, k=count)
        near = near.reshape(len(points), count)
        origin = corners[:, 0]
        sides = np.swapaxes(corners[:, 1:] - origin[:, None], 1, 2)
        inverse = np.linalg.inv(sides)
        local = np.einsum("pkij,pkj->pki", inverse[near], points[:, None] - origin[near])
        weights = np.concatenate([1 - local.sum(-1, keepdims=True), local], axis=-1)
        best = np.argmax(weights.min(axis=-1), axis=1)
        rows = np.arange(len(points))
        share = np.clip(weights[rows, best], 0, None)
        share /= share.sum(axis=1, keepdims=True)
        element = near[rows, best]
        # The edge of a regular tetrahedron with the same volume.
        size = np.cbrt(np.sqrt(2) * np.abs(np.linalg.det(sides[element])))
        return np.einsum("pc,pcs->ps", share, self.element_stress[element]), size


def solve(
    solid_mesh: SolidMesh,
    held: Sequence[int],
    load: Load,
    e: float,
    nu: float,
    deadline: float = np.inf,
) -> Solution:
    """Hold the faces `held`, pull with `load`, and return bending and stress.

    `deadline` is the time of `time.perf_counter` at which the calculation gives up.
    """
    mesh = solid_mesh.mesh
    basis = Basis(mesh, ElementTetP2(), intorder=2)
    nodes = np.asarray(basis.doflocs.T)
    numbers = np.asarray(basis.element_dofs.T, dtype=np.int64)
    gradients = np.stack([np.asarray(field[0].grad) for field in basis.basis])
    lam, mu = e * nu / ((1 + nu) * (1 - 2 * nu)), e / (2 * (1 + nu))

    fixed_facets = solid_mesh.facets[np.isin(solid_mesh.facet_face, list(held))]
    if not len(fixed_facets):
        raise CalculationError("The face that holds the part was not found.")
    fixed = np.unique(np.asarray(basis.get_dofs(fixed_facets).all(), dtype=np.int64))
    free = np.setdiff1d(np.arange(len(nodes)), fixed)
    renumber = np.full(len(nodes), -1, dtype=np.int64)
    renumber[free] = np.arange(len(free))

    stiffness = _assemble(gradients, np.asarray(basis.dx), renumber[numbers], len(free), lam, mu)
    force = _force(solid_mesh, load, len(nodes))
    moved = np.zeros_like(nodes)
    solver = _multigrid(stiffness, nodes, free, np.asarray(mesh.edges))
    moved[free], steps, factor = _solve(stiffness, force[free], solver, deadline)
    element_stress = _stress(mesh, moved[numbers], lam, mu)
    node_stress = _average(element_stress, numbers, mesh, len(nodes))
    system = _System(stiffness, solver, free, factor, steps)
    return Solution(
        solid_mesh, nodes, numbers, moved, element_stress, node_stress, steps, fixed, system
    )


def _assemble(gradients: Array, dx: Array, rows: Ints, size: int, lam: float, mu: float) -> Any:
    """Stiffness matrix in blocks of 3 x 3, without the nodes that are held."""
    shapes, _, elements, _ = gradients.shape
    first: list[Ints] = []
    blocks: list[Array] = []
    step = 20_000
    for begin in range(0, elements, step):
        part = slice(begin, begin + step)
        grad = gradients[:, :, part].transpose(2, 0, 1, 3)
        count = len(grad)
        flat = grad.reshape(count, shapes * 3, -1)
        outer = np.matmul(flat * dx[part][:, None, :], flat.transpose(0, 2, 1))
        outer = outer.reshape(count, shapes, 3, shapes, 3).transpose(0, 1, 3, 2, 4)
        block = lam * outer + mu * outer.swapaxes(-1, -2)
        trace = mu * np.trace(outer, axis1=-2, axis2=-1)
        for axis in range(3):
            block[..., axis, axis] += trace
        number = rows[part]
        row = np.repeat(number, shapes, axis=1)
        column = np.tile(number, (1, shapes))
        keep = (row >= 0) & (column >= 0)
        first.append(row[keep] * size + column[keep])
        blocks.append(block.reshape(count, -1, 9)[keep])
    keys, place = np.unique(np.concatenate(first), return_inverse=True)
    values = np.concatenate(blocks)
    data = np.stack(
        [np.bincount(place, weights=values[:, k], minlength=len(keys)) for k in range(9)], axis=1
    )
    start = np.searchsorted(keys // size, np.arange(size + 1))
    return sparse.bsr_matrix(
        (data.reshape(-1, 3, 3), (keys % size).astype(np.int32), start.astype(np.int32)),
        shape=(3 * size, 3 * size),
    )


def _force(solid_mesh: SolidMesh, load: Load, count: int) -> Array:
    facets = solid_mesh.facets[np.isin(solid_mesh.facet_face, list(load.faces))]
    if not len(facets):
        raise CalculationError("The face that carries the load was not found.")
    basis = FacetBasis(solid_mesh.mesh, ElementTetP2(), facets=facets, quadrature=_fine_points(6))
    where = np.asarray(basis.global_coordinates())
    share = load.share(where.reshape(3, -1).T).reshape(where.shape[1:])
    weight = share * np.asarray(basis.dx)
    area = weight.sum()
    if area <= 0:
        raise CalculationError("The loaded part of the face is too small.")
    nodal = np.zeros(count)
    for number, field in zip(basis.element_dofs, basis.basis, strict=True):
        np.add.at(nodal, number, (np.asarray(field[0]) * weight).sum(axis=1))
    return nodal[:, None] * load.force[None, :] / area


def _fine_points(parts: int) -> tuple[Array, Array]:
    """Centres of parts x parts small triangles, because the load ends inside an element."""
    points = []
    for i in range(parts):
        for j in range(parts - i):
            points.append(((i + 1 / 3) / parts, (j + 1 / 3) / parts))
            if i + j < parts - 1:
                points.append(((i + 2 / 3) / parts, (j + 2 / 3) / parts))
    return np.array(points).T, np.full(len(points), 0.5 / len(points))


def _multigrid(matrix: Any, nodes: Array, free: Ints, edges: Ints) -> MultilevelSolver:
    """The equations on coarser and coarser levels: from ten to four nodes per element, then pyamg.

    The first step makes the calculation about three times faster than pyamg alone.
    """
    corners = len(nodes) - edges.shape[1]
    free_corners = free[free < corners]
    coarse = np.full(len(nodes), -1, dtype=np.int64)
    coarse[free_corners] = np.arange(len(free_corners))
    fine = np.full(len(nodes), -1, dtype=np.int64)
    fine[free] = np.arange(len(free))
    middles = corners + np.arange(edges.shape[1])
    rows, columns = [fine[free_corners]], [coarse[free_corners]]
    values = [np.ones(len(free_corners))]
    for end in edges:
        keep = (fine[middles] >= 0) & (coarse[end] >= 0)
        rows.append(fine[middles][keep])
        columns.append(coarse[end][keep])
        values.append(np.full(int(keep.sum()), 0.5))
    place = (np.concatenate(rows), np.concatenate(columns))
    spread = sparse.csr_matrix(
        (np.concatenate(values), place), shape=(len(free), len(free_corners))
    )
    up = sparse.bsr_matrix(sparse.kron(spread, np.eye(3), format="bsr"), blocksize=(3, 3))
    down = sparse.bsr_matrix(sparse.csr_matrix(up.T), blocksize=(3, 3))
    small = sparse.bsr_matrix(sparse.csr_matrix(down @ matrix @ up), blocksize=(3, 3))

    # pyamg accepts more than its type information says.
    build: Any = pyamg.smoothed_aggregation_solver
    levels = build(
        small,
        B=_rigid_movements(nodes[free_corners]),
        strength=("symmetric", {"theta": 0.0}),
        smooth=("jacobi", {"omega": 4.0 / 3.0}),
        max_coarse=500,
    ).levels
    first: Any = MultilevelSolver.Level()
    first.A, first.P, first.R = matrix, up, down
    coarsest: Any = _Coarsest()
    solver = MultilevelSolver([first, *levels], coarse_solver=coarsest)
    smoother = [("block_gauss_seidel", {"sweep": "symmetric"})]
    change_smoothers(solver, smoother, smoother)
    return solver


class _Solved(Exception):
    """The direct solution was faster than the rest of the iteration."""


def check_time(deadline: float) -> None:
    if time.perf_counter() > deadline:
        raise CalculationError("The calculation takes too long for this part.")


def _solve(
    matrix: Any, force: Array, solver: MultilevelSolver, deadline: float = np.inf
) -> tuple[Array, int, Any]:
    """Conjugate gradients, with one multigrid cycle per step.

    Long slender parts and thin webs need hundreds of steps, or never get there. The same parts are
    quick to solve directly, so that is tried as soon as the iteration turns out to be slow. When
    the part is too large for that, the iteration goes on from where it is.
    """
    history: list[float] = []
    direct: list[tuple[Array, Any]] = []
    tried = False

    def look(_: Array) -> None:
        nonlocal tried
        check_time(deadline)
        slow = len(history) > EARLY_STEPS and history[EARLY_STEPS] > EARLY_REST * history[0]
        if tried or not (slow or len(history) > USUAL_STEPS):
            return
        tried = True
        try:
            factor = _factorize(matrix, deadline)
            answer = factor.solve(force.ravel())
        except (RuntimeError, MemoryError):
            return
        if _rest(matrix, answer, force) <= 10 * SOLVER_TOLERANCE:
            direct.append((answer, factor))
            raise _Solved

    with contextlib.suppress(_Solved):
        answer: Any = solver.solve(
            force.ravel(),
            tol=SOLVER_TOLERANCE,
            accel="cg",
            maxiter=MAX_STEPS,
            residuals=history,
            callback=look,
        )
        if _rest(matrix, answer, force) > 10 * SOLVER_TOLERANCE:
            raise CalculationError("The part is too large and too thin for this calculation.")
        return answer.reshape(-1, 3), len(history) - 1, None
    answer, factor = direct[0]
    return answer.reshape(-1, 3), len(history) - 1, factor


def _rest(matrix: Any, answer: Array, force: Array) -> float:
    """How far the equations are from being solved. Infinite when the answer makes no sense."""
    left = float(np.linalg.norm(force.ravel() - matrix @ answer) / np.linalg.norm(force))
    return left if np.isfinite(left) else np.inf


def _factorize(matrix: Any, deadline: float) -> Any:
    """Direct solution of the equations. Takes much memory, so not for every size."""
    check_time(deadline - DIRECT_SECONDS)
    if matrix.shape[0] > DIRECT_LIMIT:
        raise CalculationError("The part is too large and too thin for this calculation.")
    matrix = sparse.csc_matrix(matrix)
    kept = _keep_room(DIRECT_BYTES * matrix.nnz)
    try:
        return splu(
            matrix,
            permc_spec="MMD_AT_PLUS_A",
            diag_pivot_thresh=0.0,
            options={"SymmetricMode": True},
        )
    finally:
        del kept


def _keep_room(wanted: float) -> Any:
    """Makes sure that SuperLU has enough memory. Raises MemoryError when it has not.

    When SuperLU runs out of memory, it never gives back what it has, up to several gigabytes. Then
    there is not enough left for anything else. So it must not start without enough memory. It also
    must not take all but the last few megabytes. When that would happen, this gives back a block
    of memory to hold meanwhile, so that SuperLU has to be content with half as much.
    """
    if not _is_free(DIRECT_LEAST * wanted + DIRECT_ROOM):
        raise MemoryError
    while not _is_free(wanted):
        wanted /= 2
    return None if _is_free(wanted + DIRECT_ROOM) else np.empty(DIRECT_ROOM, np.uint8)


def _is_free(size: float) -> bool:
    """Could this many bytes be reserved now? They are not used, so this takes no time."""
    try:
        np.empty(int(size), np.uint8)
    except MemoryError:
        return False
    return True


# ----------------------------------------------------------------------------- buckling


def buckling(solution: Solution, enough: float, deadline: float = np.inf) -> tuple[float, Array]:
    """How many times the load it takes until thin walls give way to the side, and where.

    Linear buckling: the smallest factor at which the stress of the load takes away all the
    stiffness against some movement. The answer is infinite when nothing is pressed together. When
    the factor is surely above `enough`, the answer may be lower than the real value, but never
    below `enough`.

    Every method here comes closer to the real value from above, which is the wrong side. So none of
    them may stop because the value changes slowly. Only the residual of the equation counts.
    """
    system = solution.system
    if system is None:
        raise ValueError("the equations of this solution are gone")
    softening = -_stress_stiffness(solution, system.free)
    found = None
    if system.factor is None:
        found = _buckling_steps(system, softening, enough, deadline, BUCKLING_STEPS)
    if found is None:
        found = _buckling_slowly(system, softening, enough, deadline)
    value, shape = found
    if not (np.isfinite(value) and np.isfinite(shape).all()):
        raise CalculationError("The buckling calculation did not reach a result.")
    moves = np.linalg.norm(shape.reshape(-1, 3), axis=1)
    place = solution.nodes[system.free][int(np.argmax(moves))]
    return (1 / value if value > NO_PRESSURE else np.inf), place


def _buckling_slowly(
    system: _System, softening: Any, enough: float, deadline: float
) -> tuple[float, Array]:
    """With the direct solution, or with many more steps when the part is too large for it."""
    try:
        if system.factor is None:
            system.factor = _factorize(system.stiffness, deadline)
        return _buckling_direct(system, softening, enough, deadline)
    except (RuntimeError, MemoryError) as error:
        system.factor = None
        found = _buckling_steps(system, softening, enough, deadline, PATIENCE * BUCKLING_STEPS)
        if found is None:
            raise CalculationError("The buckling calculation takes too long.") from error
        return found


def _buckling_direct(
    system: _System, softening: Any, enough: float, deadline: float
) -> tuple[float, Array]:
    """The largest share of the stiffness that the load takes away, with the direct solution."""
    size = softening.shape[0]

    def solved(force: Array) -> Array:
        check_time(deadline)
        return system.factor.solve(force)

    # SciPy accepts more than its type information says.
    largest: Any = eigsh
    operator: Any = LinearOperator
    try:
        values, shapes = largest(
            softening,
            k=1,
            M=system.stiffness,
            Minv=operator((size, size), matvec=solved, dtype=np.float64),
            which="LA",
            v0=np.random.default_rng(0).normal(size=size),
            tol=BUCKLING_RESIDUAL,
            maxiter=BUCKLING_STEPS,
        )
        return float(values[0]), shapes[:, 0]
    except ArpackError:
        pass
    # No single shape stands out. This is normal when almost nothing is pressed together.
    system.factor = None  # two of them at once could be too much for the memory
    if _stays_stiff(system.stiffness - enough * softening, deadline):
        return 1 / enough, np.zeros(size)
    raise CalculationError("The buckling calculation did not reach a result.")


def _stays_stiff(matrix: Any, deadline: float = np.inf) -> bool:
    """Does the part still resist every movement? Then no pivot of the equations is negative."""
    factor = _factorize(matrix, deadline)
    return bool(np.array_equal(factor.perm_r, factor.perm_c) and (factor.U.diagonal() > 0).all())


def _buckling_steps(
    system: _System, softening: Any, enough: float, deadline: float, most: int
) -> tuple[float, Array] | None:
    """The same with the multigrid cycle. None when it does not get close enough in time.

    The method is LOBPCG (Knyazev 2001). The version in SciPy does not give the value of its last
    step, which is needed here.
    """
    stiffness, cycle = system.stiffness, system.solver.aspreconditioner()
    # The more steps a part takes, the less the rest tells about the error.
    thin = max(1.0, system.steps / USUAL_STEPS)

    def smooth(shapes: Array) -> Array:
        return np.column_stack([cycle @ shape for shape in shapes.T])

    def best(shapes: Array, soft: Array, stiff: Array) -> tuple[Array, Array]:
        """The mixtures of `shapes` that buckle first, and how much of each shape they take."""
        scale = 1 / np.sqrt(np.maximum((shapes * stiff).sum(axis=0), 1e-300))
        inner = scale[:, None] * (shapes.T @ stiff) * scale
        size, turn = np.linalg.eigh((inner + inner.T) / 2)
        keep = size > 1e-10 * size.max()  # leaves out shapes that are mixtures of the others
        basis = scale[:, None] * turn[:, keep] / np.sqrt(size[keep])
        small = basis.T @ (shapes.T @ soft) @ basis
        values, mix = np.linalg.eigh((small + small.T) / 2)
        return values[::-1][:BUCKLING_SHAPES], (basis @ mix)[:, ::-1][:, :BUCKLING_SHAPES]

    start = np.random.default_rng(0).normal(size=(3 * len(system.free), BUCKLING_SHAPES))
    shapes = smooth(smooth(start))
    soft, stiff = softening @ shapes, stiffness @ shapes
    values, mix = best(shapes, soft, stiff)
    shapes, soft, stiff = shapes @ mix, soft @ mix, stiff @ mix
    ways: list[Array] = []
    for step in range(most):
        check_time(deadline)
        rest = soft - stiff * values
        change = smooth(rest)
        # An exact value lies this close to the one found so far, up to the quality of the cycle.
        away = thin * float(np.sqrt(max((rest[:, 0] * change[:, 0]).sum(), 0.0)))
        value = float(values[0])
        if step >= 5:
            if away <= BUCKLING_RESIDUAL * abs(value):
                return value, shapes[:, 0]
            highest = max(value, 0.0) + CYCLE_QUALITY * away
            if highest < 1 / enough:
                return highest, shapes[:, 0]
        parts = [
            np.hstack(group)
            for group in zip(
                (shapes, soft, stiff),
                (change, softening @ change, stiffness @ change),
                *([ways] if ways else []),
                strict=True,
            )
        ]
        values, mix = best(*parts)
        only_new = mix.copy()
        only_new[: shapes.shape[1]] = 0
        ways = [part @ only_new for part in parts]
        shapes, soft, stiff = (part @ mix for part in parts)
    return None


def _stress_stiffness(solution: Solution, free: Ints) -> Any:
    """What the stress adds to the stiffness: pulled walls get stiffer, pressed ones softer."""
    basis = Basis(solution.solid_mesh.mesh, ElementTetP2(), intorder=2)
    gradients = np.stack([np.asarray(field[0].grad) for field in basis.basis])
    places = np.asarray(basis.quadrature[0])
    weights = np.vstack([1 - places.sum(axis=0), places])
    at_points = np.einsum("ecs,cq->seq", solution.element_stress, weights)
    full = np.empty((3, 3, *at_points.shape[1:]))
    for k, (i, j) in enumerate(VOIGT):
        full[i, j] = full[j, i] = at_points[k]
    pulled = np.einsum("ijeq,bjeq->bieq", full, gradients) * np.asarray(basis.dx)
    blocks = np.einsum("aieq,bieq->eab", gradients, pulled)
    renumber = np.full(len(solution.nodes), -1, dtype=np.int64)
    renumber[free] = np.arange(len(free))
    numbers = renumber[solution.element_nodes]
    row, column = np.repeat(numbers, 10, axis=1).ravel(), np.tile(numbers, (1, 10)).ravel()
    keep = (row >= 0) & (column >= 0)
    small = sparse.csr_matrix(
        (blocks.ravel()[keep], (row[keep], column[keep])), shape=(len(free), len(free))
    )
    return sparse.csr_matrix(sparse.kron(small, sparse.eye(3)))


class _Coarsest:
    """Solves the smallest level directly. Much faster than the choices that pyamg offers."""

    def __init__(self) -> None:
        self._factor: Any = None

    def __call__(self, matrix: Any, force: Array) -> Array:
        if self._factor is None:
            full = matrix.toarray()
            # A tiny extra stiffness, because a group of few nodes can't turn on its own.
            full[np.diag_indices_from(full)] += 1e-10 * np.abs(full).max()
            self._factor = cho_factor(full)
        return cho_solve(self._factor, force.ravel()).reshape(force.shape)


def _rigid_movements(nodes: Array) -> Array:
    """Three shifts and three turns. They need no force, and multigrid has to know them."""
    x, y, z = (nodes - nodes.mean(axis=0)).T / np.ptp(nodes, axis=0).max()
    rigid = np.zeros((len(nodes), 3, 6))
    for axis in range(3):
        rigid[:, axis, axis] = 1
    rigid[:, 0, 3], rigid[:, 1, 3] = -y, x
    rigid[:, 1, 4], rigid[:, 2, 4] = -z, y
    rigid[:, 2, 5], rigid[:, 0, 5] = -x, z
    return rigid.reshape(-1, 6)


def _stress(mesh: MeshTet, moved: Array, lam: float, mu: float) -> Array:
    """Stress at the four corners of every element, from the movement of its ten nodes."""
    corners = mesh.p.T[mesh.t.T]
    inverse = np.linalg.inv(np.swapaxes(corners[:, 1:] - corners[:, :1], 1, 2))
    element = ElementTetP2()
    at = np.array([[0.0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]])
    local = np.stack([np.asarray(element.lbasis(at, i)[1]) for i in range(10)])
    stress = np.empty((len(corners), 4, 6))
    for corner in range(4):
        slope = np.einsum("nak,aj->nkj", moved, local[:, :, corner])
        slope = np.matmul(slope, inverse)
        strain = (slope + slope.swapaxes(1, 2)) / 2
        pressure = lam * np.trace(strain, axis1=1, axis2=2)
        for k, (i, j) in enumerate(VOIGT):
            stress[:, corner, k] = 2 * mu * strain[:, i, j] + (pressure if i == j else 0)
    return stress


def _average(stress: Array, numbers: Ints, mesh: MeshTet, count: int) -> Array:
    """Stress per node: mean of the elements around it, weighted by their volume."""
    corners = mesh.p.T[mesh.t.T]
    volume = np.abs(np.linalg.det(corners[:, 1:] - corners[:, :1])) / 6
    refdom = ElementTetP2().doflocs
    weights = np.column_stack([1 - refdom.sum(axis=1), refdom])
    at_nodes = np.einsum("ac,ecs->eas", weights, stress)
    total = np.bincount(numbers.ravel(), np.repeat(volume, 10), minlength=count)
    result = np.empty((count, 6))
    for k in range(6):
        weighted = (at_nodes[:, :, k] * volume[:, None]).ravel()
        result[:, k] = np.bincount(numbers.ravel(), weighted, minlength=count) / total
    return result


def von_mises(stress: Array) -> Array:
    """One comparison value for a stress state (xx yy zz yz xz xy)."""
    xx, yy, zz, yz, xz, xy = np.moveaxis(stress, -1, 0)
    return np.sqrt(
        0.5 * ((xx - yy) ** 2 + (yy - zz) ** 2 + (zz - xx) ** 2) + 3 * (yz**2 + xz**2 + xy**2)
    )
