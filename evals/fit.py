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


# --------------------------------------------------------------------------- free shapes


def extent_at(built: BuildResult, share: float) -> tuple[float, float] | None:
    """How wide and how deep the part is at this share of its height."""
    if built.mesh is None:
        return None
    scan = Scan.of(built.mesh)
    z = scan.low[2] + share * (scan.high[2] - scan.low[2])
    found: list[float] = []
    for axis in (0, 1):
        across = np.linspace(scan.low[1 - axis], scan.high[1 - axis], 61)[1:-1]
        lines = np.array([[p, z] for p in across])
        runs = [run for line in scan.material(axis, lines) for run in line]
        if not runs:
            return None
        found.append(max(run[1] for run in runs) - min(run[0] for run in runs))
    return found[0], found[1]


def places(
    built: BuildResult,
    side: Literal["top", "bottom", "front", "back", "left", "right"],
    deep: float,
    width: tuple[float, float],
    out: bool = False,
) -> int:
    """How many gaps of this width lie side by side, this deep below a side of the part.

    Each gap is open toward the side, so that a thing can be put in from there. With `out`, it is
    open at an end, too, so that a long thing such as a cable can lie in it.
    """
    if built.mesh is None:
        return 0
    scan = Scan.of(built.mesh)
    normal = {"left": 0, "right": 0, "front": 1, "back": 1, "top": 2, "bottom": 2}[side]
    up = side in {"right", "back", "top"}
    level = scan.high[normal] - deep if up else scan.low[normal] + deep
    best = 0
    for axis in (i for i in range(3) if i != normal):
        other = 3 - normal - axis
        for share in (0.5, 0.25, 0.75, 0.1, 0.9):
            place = scan.low[other] + share * (scan.high[other] - scan.low[other])
            spot = {normal: level, other: place}
            line = np.array([[spot[i] for i in range(3) if i != axis]])
            (material,) = scan.material(axis, line)
            count = 0
            for low, high in _between(material):
                if not width[0] - 0.05 <= high - low <= width[1] + 0.05:
                    continue
                middle = {axis: (low + high) / 2, other: place}
                column = np.array([[middle[i] for i in range(3) if i != normal]])
                (above,) = scan.material(normal, column)
                free = all(run[1] <= level if up else run[0] >= level for run in above)
                if out and free:
                    spot = {normal: level, axis: middle[axis]}
                    along = np.array([[spot[i] for i in range(3) if i != other]])
                    (runs,) = scan.material(other, along)
                    before = any(run[0] < place for run in runs)
                    free = not (before and any(run[1] > place for run in runs))
                count += free
            best = max(best, count)
    return best


def outline(built: BuildResult) -> tuple[int, int, float] | None:
    """A flat part seen from its large side: how many corners are filled, how many middles of its
    edges are, and the filled share."""
    if built.mesh is None:
        return None
    scan = Scan.of(built.mesh)
    thin = int(np.argmin(scan.high - scan.low))
    across = [i for i in range(3) if i != thin]
    middle = ((scan.low + scan.high) / 2)[across]
    half = ((scan.high - scan.low) / 2)[across]

    def filled(spots: list[tuple[float, float]]) -> list[bool]:
        return [bool(line) for line in scan.material(thin, middle + np.array(spots) * half)]

    corners = filled([(i, j) for i in (-0.95, 0.95) for j in (-0.95, 0.95)])
    edges = filled([(0, -0.97), (0, 0.97), (-0.97, 0), (0.97, 0)])
    steps = np.linspace(-0.95, 0.95, 21)
    share = filled([(u, v) for u in steps for v in steps])
    return sum(corners), sum(edges), sum(share) / len(share)


def levels(built: BuildResult) -> list[tuple[float, float]]:
    """The heights of the top side from front to back (or left to right), each with its length."""
    if built.mesh is None:
        return []
    scan = Scan.of(built.mesh)
    best: list[tuple[float, float]] = []
    for axis in (0, 1):
        middle = (scan.low[1 - axis] + scan.high[1 - axis]) / 2
        steps = np.linspace(scan.low[axis], scan.high[axis], 241)[1:-1]
        lines = np.array([[s, middle] if axis == 0 else [middle, s] for s in steps])
        tops = [line[-1][1] - scan.low[2] if line else 0.0 for line in scan.material(2, lines)]
        found: list[tuple[float, float]] = []
        for top in tops:
            step = float(steps[1] - steps[0])
            if found and abs(found[-1][0] - top) < 0.2:
                found[-1] = (found[-1][0], found[-1][1] + step)
            else:
                found.append((top, step))
        best = max(best, found, key=len)
    return best


def free_through(built: BuildResult, axis: int) -> bool:
    """A line through the middle of the part along this axis meets no material."""
    if built.mesh is None:
        return False
    scan = Scan.of(built.mesh)
    middle = (scan.low + scan.high) / 2
    spot = np.array([[middle[i] for i in range(3) if i != axis]])
    return not scan.material(axis, spot)[0]


def separate(built: BuildResult, share: float) -> int:
    """How many separate pieces a level cut through the part shows, such as the legs of a table."""
    if built.mesh is None:
        return 0
    scan = Scan.of(built.mesh)
    z = scan.low[2] + share * (scan.high[2] - scan.low[2])
    rows = np.arange(scan.low[1] + 0.25, scan.high[1], 0.5)
    groups: list[set[int]] = []
    before: list[tuple[float, float, int]] = []
    for runs in scan.material(0, np.array([[y, z] for y in rows])):
        now: list[tuple[float, float, int]] = []
        for low, high in runs:
            touching = {g for a, b, g in before if a < high and low < b}
            if not touching:
                groups.append({len(groups)})
                touching = {len(groups) - 1}
            joined = set.union(*(groups[g] for g in touching))
            for g in joined:
                groups[g] = joined
            now.append((low, high, min(joined)))
        before = now
    return len({min(group) for group in groups})


def pegs(built: BuildResult) -> int:
    """How many separate things stick out at the front or the back, cut 3 mm behind their ends."""
    if built.mesh is None:
        return 0
    scan = Scan.of(built.mesh)
    best = 0
    for axis, tip in ((1, scan.low[1] + 3), (1, scan.high[1] - 3)):
        for z in np.linspace(scan.low[2] + 1, scan.high[2] - 1, 30):
            (material,) = scan.material(1 - axis, np.array([[tip, z]]))
            best = max(best, len(material))
    return best


def place_length(built: BuildResult, width: tuple[float, float]) -> float:
    """How long the places are that are this wide, 2 mm below the top."""
    if built.mesh is None:
        return 0.0
    scan = Scan.of(built.mesh)
    level = scan.high[2] - 2
    best = 0.0
    for axis in (0, 1):
        for share in (0.5, 0.3, 0.7):
            place = scan.low[1 - axis] + share * (scan.high[1 - axis] - scan.low[1 - axis])
            (material,) = scan.material(axis, np.array([[place, level]]))
            for low, high in _between(material):
                if width[0] - 0.05 <= high - low <= width[1] + 0.05:
                    line = np.array([[(low + high) / 2, level]])
                    (long,) = scan.material(1 - axis, line)
                    gaps = [b - a for a, b in _between(long) if a < place < b]
                    best = max([best, *gaps])
    return best


def corner_walls(built: BuildResult) -> tuple[list[float], int, float]:
    """The size, how many of the six outer sides are closed, and the thickest place of the walls
    that are met in the middle of each side."""
    if built.mesh is None:
        return [], 0, 0.0
    scan = Scan.of(built.mesh)
    middle = (scan.low + scan.high) / 2
    closed, thick = 0, 0.0
    for axis in range(3):
        spot = np.array([[middle[i] for i in range(3) if i != axis]])
        (material,) = scan.material(axis, spot)
        for low, high in material:
            thick = max(thick, high - low)
            closed += abs(low - scan.low[axis]) < 0.1 or abs(high - scan.high[axis]) < 0.1
    return [float(v) for v in scan.high - scan.low], closed, thick


def long_openings(built: BuildResult) -> int:
    """Openings through a flat part that are at least 1.8 times as long as wide, seen from its large
    side and closed all around or open at an edge."""
    if built.mesh is None:
        return 0
    scan = Scan.of(built.mesh)
    thin = int(np.argmin(scan.high - scan.low))
    across = [i for i in range(3) if i != thin]
    low, size = scan.low[across], (scan.high - scan.low)[across]
    count = 101
    steps = (np.arange(count) + 0.5) / count
    spots = np.array([[u, v] for u in steps for v in steps]) * size + low
    empty = np.array([not line for line in scan.material(thin, spots)]).reshape(count, count)
    found, seen = 0, np.zeros_like(empty)
    for start in np.argwhere(empty):
        if seen[tuple(start)]:
            continue
        stack, cells = [tuple(start)], []
        seen[tuple(start)] = True
        while stack:
            i, j = stack.pop()
            cells.append((i, j))
            for a, b in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)):
                if 0 <= a < count and 0 <= b < count and empty[a, b] and not seen[a, b]:
                    seen[a, b] = True
                    stack.append((a, b))
        box = np.ptp(np.array(cells), axis=0) + 1
        sides = sorted(box * size / count)
        found += sides[1] >= 1.8 * sides[0] and sides[0] > 1
    return found
