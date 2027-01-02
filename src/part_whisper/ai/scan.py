"""Looks straight through a built part, to see what arithmetic on the recipe can't tell.

Lines run through the surface mesh of the finished solid. Where a line goes in and out shows if a
cap is closed, and where a screw and a screwdriver have room.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from part_whisper.contracts import BuildResult, SurfaceMesh

Floats = NDArray[np.float64]
GRID = 13
"""Lines per direction for a look through the whole part"""
_ASIDE = (0.0137, 0.0071)
"""Lines are moved by this much, so that none runs exactly along an edge of the mesh"""


@dataclass(slots=True)
class Scan:
    """The triangles of a part, and its outer box."""

    corners: Floats
    """Three points per triangle"""
    low: Floats
    high: Floats

    @classmethod
    def of(cls, mesh: SurfaceMesh) -> Scan:
        points = np.frombuffer(base64.b64decode(mesh.positions), "<f4").reshape(-1, 3)
        indices = np.frombuffer(base64.b64decode(mesh.indices), "<u4").reshape(-1, 3)
        corners = points.astype(np.float64)[indices]
        return cls(corners, corners.min(axis=(0, 1)), corners.max(axis=(0, 1)))

    def material(self, axis: int, lines: Floats) -> list[list[tuple[float, float]]]:
        """Where each line along the axis runs inside the material, from low to high.

        A line is given by its two other coordinates, in the order x, y, z.
        """
        across = [i for i in range(3) if i != axis]
        flat = self.corners[:, :, across]
        a, b, c = flat[:, 0], flat[:, 1], flat[:, 2]
        area = _cross(b - a, c - a)
        usable = np.abs(area) > 1e-12
        a, b, c, area = a[usable], b[usable], c[usable], area[usable]
        heights = self.corners[usable][:, :, axis]
        found: list[list[tuple[float, float]]] = []
        for point in lines + np.array(_ASIDE):
            first = _cross(b - point, c - point) / area
            second = _cross(c - point, a - point) / area
            third = 1.0 - first - second
            hit = (first >= 0) & (second >= 0) & (third >= 0)
            weights = np.stack([first[hit], second[hit], third[hit]], axis=1)
            places = np.sort((weights * heights[hit]).sum(axis=1)).tolist()
            pairs = zip(places[::2], places[1::2], strict=False)
            found.append([(low, high) for low, high in pairs if high - low > 1e-4])
        return found

    def middle(
        self, axis: int, share: float = 0.6, *, origin: bool = False
    ) -> list[list[tuple[float, float]]]:
        """Lines through the middle of the part, spread over this share of its width.

        With `origin`, the middle is the zero point, where the main body stands. A handle at one
        side moves the middle of the whole part, but not this one.
        """
        across = [i for i in range(3) if i != axis]
        low, high = self.low[across], self.high[across]
        centre = np.zeros(2) if origin else (low + high) / 2
        half = (np.minimum(-low, high) if origin else (high - low) / 2) * share
        steps = np.linspace(-1, 1, GRID)
        spots = [(u, v) for u in steps for v in steps if u * u + v * v <= 1]
        return self.material(axis, centre + np.array(spots) * half)


def _cross(one: Floats, two: Floats) -> Floats:
    return one[:, 0] * two[:, 1] - one[:, 1] * two[:, 0]


@dataclass(frozen=True, slots=True)
class Ends:
    """What a look along one axis shows in the middle of a part."""

    open: float
    """Share of the lines that meet no material at all"""
    hollow: bool
    """True when most of the height in the middle is empty"""


def look_along(built: BuildResult, axis: int) -> Ends | None:
    if built.mesh is None:
        return None
    scan = Scan.of(built.mesh)
    lines = scan.middle(axis)
    across = [i for i in range(3) if i != axis]
    if all(scan.low[across] < 0) and all(scan.high[across] > 0):
        body = scan.middle(axis, origin=True)
        lines = min(lines, body, key=lambda found: sum(not line for line in found))
    height = scan.high[axis] - scan.low[axis]
    filled = [sum(high - low for low, high in line) for line in lines]
    return Ends(
        open=sum(not line for line in lines) / len(lines),
        hollow=bool(np.median(filled) < 0.75 * height),
    )
