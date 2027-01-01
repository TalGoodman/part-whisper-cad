"""Finds good places for holes, instead of asking an AI to do arithmetic.

The part is built without the holes and looked through. A place is good when the face is there, the
material behind it is in one piece, and the head of the screw and a straight screwdriver have room.
Of all even layouts with good places, the one with the holes farthest apart wins.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from itertools import pairwise
from typing import Any

import numpy as np
from numpy.typing import NDArray
from scipy import ndimage

from part_whisper.ai.layout import Face
from part_whisper.ai.scan import Scan
from part_whisper.recipe.schema import Block, Cylinder, Hole, Profile

HEAD: dict[str, float] = {
    "M2": 4.0, "M2.5": 5.0, "M3": 6.0, "M4": 8.4, "M5": 10.0, "M6": 12.0, "M8": 16.0, "M10": 20.0,
}  # fmt: skip
"""Widest head of a pan head or countersunk screw, as in geometry/screws.py"""
DRIVER: dict[str, float] = {
    "M2": 3.0, "M2.5": 4.5, "M3": 4.5, "M4": 6.0, "M5": 6.0, "M6": 8.0, "M8": 10.0, "M10": 10.0,
}  # fmt: skip
"""Width of the screwdriver blade, as in geometry/screws.py"""
LINES = 44
"""Most lines per direction over one face"""

Good = NDArray[np.bool_]
Pair = tuple[float, float]


@dataclass(frozen=True, slots=True)
class Layout:
    """Even rows and columns. `across` is half the width, `rows` are the heights on the face."""

    columns: int
    across: float
    rows: tuple[float, ...]

    def spots(self) -> list[Pair]:
        return [(u, v) for v in self.rows for u in self.shares(self.across)]

    def shares(self, by: float) -> list[float]:
        n = self.columns
        return [0.0] if n == 1 else [by * (2 * i / (n - 1) - 1) for i in range(n)]

    @property
    def nearest(self) -> float:
        """The smallest distance between two holes."""
        gaps = [2 * self.across / (self.columns - 1)] if self.columns > 1 else []
        gaps += [abs(b - a) for a, b in pairwise(self.rows)]
        return min(gaps, default=1000.0)


@dataclass(slots=True)
class Map:
    """The good places on a face: one value per whole step from its centre."""

    good: Good
    step: float
    room: NDArray[np.float64]
    """Distance from each place to the nearest bad one"""

    def spread(self, count: int) -> int:
        return (self.good.shape[count] - 1) // 2

    def clear(self, spots: list[Pair], radius: float) -> bool:
        return self.least(spots) >= radius

    def least(self, spots: list[Pair]) -> float:
        """Room at the tightest of these places."""
        found = 1e9
        for u, v in spots:
            i = round(u / self.step) + self.spread(0)
            j = round(v / self.step) + self.spread(1)
            if not (0 <= i < self.good.shape[0] and 0 <= j < self.good.shape[1]):
                return 0.0
            found = min(found, float(self.room[i, j]))
        return found


def look_at_face(scan: Scan, face: Face, outward: float, *, screw: bool, from_face: bool) -> Map:
    """Where the face is there, and where a screw could go straight through the part."""
    u_axis, v_axis = face.uv
    width, height = face.sizes[u_axis], face.sizes[v_axis]
    step = max(0.5, float(np.ceil(max(width, height) / LINES * 2) / 2))
    half = (int(width / 2 / step) + 1, int(height / 2 / step) + 1)
    us = np.arange(-half[0], half[0] + 1) * step
    vs = np.arange(-half[1], half[1] + 1) * step
    lines = np.array([(face.center[u_axis] + u, face.center[v_axis] + v) for u in us for v in vs])
    place = face.center[face.axis]

    def is_good(material: list[Pair]) -> bool:
        touching = [m for m in material if abs(m[1 if outward > 0 else 0] - place) < 0.05]
        if not touching:
            return False
        if not screw:
            return True
        # The side from which the screw comes must be empty, all the way.
        others = [m for m in material if m is not touching[0]]
        ahead = [m for m in others if (m[0] - place) * outward > -0.05]
        behind = [m for m in others if m not in ahead]
        return not (ahead if from_face else behind)

    flags = [is_good(m) for m in scan.material(face.axis, lines)]
    good = np.array(flags, dtype=bool).reshape(len(us), len(vs))
    room = ndimage.distance_transform_edt(np.pad(good, 1))[1:-1, 1:-1] * step  # type: ignore[index]
    return Map(good, step, np.asarray(room, dtype=np.float64))


def layouts(count: int, around: Map, symmetric: bool) -> Iterator[Layout]:
    """Every even way to arrange so many holes on the face."""
    step = around.step
    most_u, most_v = around.spread(0), around.spread(1)
    for rows in range(1, count + 1):
        if count % rows:
            continue
        columns = count // rows
        for i in range(1, most_u + 1) if columns > 1 else [0]:
            across = i * step
            if columns > 2 and (2 * i) % (columns - 1):
                continue
            if rows == 1:
                heights = [0] if symmetric else range(-most_v, most_v + 1)
                for j in heights:
                    yield Layout(columns, across, (j * step,))
                continue
            for top in range(most_v, -most_v, -1):
                lows = [-top] if symmetric or rows > 2 else range(-most_v, top)
                for low in lows:
                    if low >= top or (top - low) % (rows - 1):
                        continue
                    gap = (top - low) // (rows - 1)
                    yield Layout(
                        columns, across, tuple((low + gap * k) * step for k in range(rows))
                    )


def best_layout(around: Map, count: int, radius: float, gap: float) -> Layout | None:
    """Evenly spread, with a safe distance to every edge, wall and rib. None without room."""
    for symmetric in (True, False):
        for border in (radius * 1.5, radius * 1.2, radius):
            found: tuple[float, Layout] | None = None
            for layout in layouts(count, around, symmetric):
                if layout.nearest < gap:
                    continue
                room = around.least(layout.spots())
                if room < border:
                    continue
                # Far apart, but a lone hole as far from all edges as possible.
                worth = min(layout.nearest, 60.0) + (room if count == 1 else 0.05 * room)
                if found is None or worth > found[0] + 1e-6:
                    found = worth, layout
            if found:
                return found[1]
    return None


def face_size(features: list[Any], name: str) -> tuple[str, str] | None:
    """The size of a face as formulas, so that holes keep their distance to its edges."""
    owner, _, side = name.partition(".")
    body = next((f for f in features if f.id == owner), None)
    sides = {
        "left": (1, 2), "right": (1, 2), "front": (0, 2), "back": (0, 2),
        "bottom": (0, 1), "top": (0, 1),
    }  # fmt: skip
    if isinstance(body, Block) and side in sides:
        u, v = sides[side]
        return str(body.size[u]), str(body.size[v])
    if isinstance(body, Cylinder) and body.axis == "z" and side in {"top", "bottom"}:
        return str(body.diameter), str(body.diameter)
    if isinstance(body, Profile):
        width, depth, height, thick = body.width, body.depth, body.height, body.thickness
        known = {"bottom": (f"{width}", f"{depth}")}
        if body.shape == "l":
            known |= {
                "back": (f"{width}", f"{height}"),
                "inner_wall": (f"{width}", f"({height} - {thick})"),
                "inner_floor": (f"{width}", f"({depth} - {thick})"),
            }
        if body.shape == "u":
            known |= {
                "left": (f"{depth}", f"{height}"),
                "right": (f"{depth}", f"{height}"),
                "inner_floor": (f"({width} - 2 * {thick})", f"{depth}"),
            }
        return known.get(side)
    return None


def other_side(features: list[Any], name: str) -> str | None:
    """The face on the other side of the same wall."""
    owner, _, side = name.partition(".")
    body = next((f for f in features if f.id == owner), None)
    pairs = [("left", "right"), ("front", "back"), ("top", "bottom")]
    if isinstance(body, Profile):
        pairs = {"l": [("back", "inner_wall"), ("bottom", "inner_floor")]}.get(
            body.shape, [("bottom", "inner_floor")]
        )
    elif not isinstance(body, Block):
        pairs = [("top", "bottom")]
    for one, two in pairs:
        if side in {one, two}:
            return f"{owner}.{two if side == one else one}"
    return None


def room_for(hole: Hole, diameter: float) -> float:
    """Free radius around the middle of a hole: for its head or its edge."""
    if hole.for_screw is None:
        return diameter / 2 + 2.0
    head = HEAD[hole.for_screw]
    return max(head / 2 + 1.0, DRIVER[hole.for_screw] / 2 + 0.5, diameter)
