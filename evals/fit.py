"""Does the built part do what it is for? Lines through the finished solid tell.

A lid must go over its jar, a rack for three keys needs three hooks, and a stand must hold the
phone. The direction that the AI has chosen for the front does not matter.
"""

from __future__ import annotations

from itertools import pairwise
from typing import Literal

import numpy as np

from part_whisper.ai.scan import Scan
from part_whisper.contracts import BuildResult, MeasuredHole

Gaps = list[tuple[float, float]]


def opening(built: BuildResult, side: Literal["top", "bottom"]) -> tuple[float, float] | None:
    """Width and depth of the empty space just inside the open end, through the middle."""
    if built.mesh is None:
        return None
    scan = Scan.of(built.mesh)
    middle = (scan.low + scan.high) / 2
    height = scan.high[2] - scan.low[2]
    inside = min(2.0, height / 4)
    z = scan.low[2] + inside if side == "bottom" else scan.high[2] - inside
    found: list[float] = []
    for axis in (0, 1):
        line = np.array([[middle[1 - axis], z]])
        (material,) = scan.material(axis, line)
        gap = next((g for g in _between(material) if g[0] < middle[axis] < g[1]), None)
        if gap is None:
            return None
        found.append(gap[1] - gap[0])
    return found[0], found[1]


def has_corners(built: BuildResult) -> bool | None:
    """Whether there is material close to all four corners, seen from above."""
    if built.mesh is None:
        return None
    scan = Scan.of(built.mesh)
    middle, half = (scan.low + scan.high)[:2] / 2, (scan.high - scan.low)[:2] / 2
    spots = middle + np.array([(i, j) for i in (-1, 1) for j in (-1, 1)]) * (half * 0.93)
    return all(scan.material(2, spots))


def _between(material: Gaps) -> Gaps:
    return [(one[1], two[0]) for one, two in pairwise(material)]


def hooks(built: BuildResult) -> int:
    """How many separate arms with a raised tip stick out of the part on one side."""
    if built.mesh is None:
        return 0
    scan = Scan.of(built.mesh)
    return max(_hooks(scan, axis, side) for axis in (0, 1) for side in (-1, 1))


def _hooks(scan: Scan, axis: int, side: int) -> int:
    """`axis` points from the wall to the tips, on the given side."""
    across = 1 - axis
    low, high = scan.low, scan.high
    reach = high[axis] - low[axis]
    if reach < 12:
        return 0
    tip = high[axis] - 2 if side > 0 else low[axis] + 2
    found: list[float] = []
    for z in np.linspace(low[2] + 1, high[2] - 1, 24):
        line = np.array([[tip, z]])
        (material,) = scan.material(across, line)
        for start, end in material:
            middle = (start + end) / 2
            if all(abs(middle - other) > 3 for other in found) and _is_raised(
                scan, axis, side, middle
            ):
                found.append(middle)
    return len(found)


def _is_raised(scan: Scan, axis: int, side: int, middle: float) -> bool:
    """The tip is higher than what lies behind it, so that nothing slips off."""
    low, high = scan.low[axis], scan.high[axis]
    steps = np.linspace(high - 1, low + 1, 24) if side > 0 else np.linspace(low + 1, high - 1, 24)
    lines = np.array([[s, middle] if axis == 0 else [middle, s] for s in steps])
    tops = [line[-1][1] if line else scan.low[2] for line in scan.material(2, lines)]
    front = max(tops[:8])
    valley, wall = min(tops[2:20]), max(tops[16:])
    # Seen from behind, the wall plate would be the tip.
    return front - valley >= 3 and wall - valley >= 8 and wall > front


def leaning_place(built: BuildResult, thickness: float) -> tuple[float, float, float] | None:
    """Gap between the lip and the back where the thing stands, the width of the part there and
    the height of the back. None when nothing keeps the thing from slipping."""
    if built.mesh is None:
        return None
    scan = Scan.of(built.mesh)
    best: tuple[float, float, float] | None = None
    for axis in (0, 1):
        across = 1 - axis
        places = np.linspace(scan.low[across], scan.high[across], 9)[1:-1]
        for z in np.linspace(scan.low[2] + 1, scan.high[2] - 1, 40):
            lines = np.array([[p, z] for p in places])
            for material in scan.material(axis, lines):
                for start, end in _between(material):
                    if thickness <= end - start <= 4 * thickness + 15:
                        size = scan.high - scan.low
                        found = (end - start, float(size[across]), float(size[2]))
                        best = max(best, found, key=lambda f: f[2]) if best else found
    return best


def grip(built: BuildResult, hole: MeasuredHole) -> float:
    """The share of the circle around a hole where there is material."""
    if built.mesh is None:
        return 0.0
    scan = Scan.of(built.mesh)
    axis = int(np.argmax(np.abs(hole.axis)))
    across = [i for i in range(3) if i != axis]
    turns = np.linspace(0, 2 * np.pi, 36, endpoint=False)
    radius = hole.diameter / 2 + 0.8
    centre = np.array([hole.position[i] for i in across])
    spots = centre + radius * np.stack([np.cos(turns), np.sin(turns)], axis=1)
    return sum(bool(line) for line in scan.material(axis, spots)) / len(turns)
