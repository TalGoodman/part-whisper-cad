"""Works out with plain arithmetic where the faces, holes and bodies of a recipe are.

No CAD is used here. The layout is good enough to tell an AI what is wrong in words it can act on
("the hole lies outside body.top, which reaches from -20 to 20"), to find the measurement that
belongs to a slider, and to choose slider ranges. The real part is always built and measured later.
"""

from __future__ import annotations

import math
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from functools import partial
from itertools import combinations
from typing import Any

from part_whisper.recipe.formula import FormulaError, evaluate
from part_whisper.recipe.schema import (
    Block,
    Boss,
    Chamfer,
    CircularPattern,
    Cylinder,
    EdgesAlong,
    EdgesAround,
    EdgesBetween,
    Extrude,
    Fillet,
    Hole,
    Hollow,
    LinearPattern,
    Mirror,
    Pocket,
    Profile,
    Recipe,
    Revolve,
    Rib,
    Slot,
)

X, Y, Z = 0, 1, 2
AXES = {"x": X, "y": Y, "z": Z}
PLANES = {"xy": (X, Y, Z), "xz": (X, Z, Y), "yz": (Y, Z, X)}
SIDES = {
    "left": (X, 0),
    "right": (X, 1),
    "front": (Y, 0),
    "back": (Y, 1),
    "bottom": (Z, 0),
    "top": (Z, 1),
}
ENDS = {"x": ("left", "right"), "y": ("front", "back"), "z": ("bottom", "top")}
TOUCH = 1e-6
MOST_COPIES = 200
"""Most copies of one feature. The CAD core has the same limit."""
MOST_IN_ALL = 3000
"""Most copies of all features together. Far more than a part that anyone would print."""

Vec = tuple[float, float, float]
Box = tuple[Vec, Vec]


@dataclass(frozen=True, slots=True)
class Face:
    """A flat face: a rectangle, or a disc when `radius` is set. Other shapes are not `exact`."""

    center: Vec
    axis: int
    """The axis that the face looks along"""
    sizes: Vec
    """Extent along each axis, 0 along `axis`"""
    radius: float | None = None
    exact: bool = True
    body: str = ""

    @property
    def uv(self) -> tuple[int, int]:
        """The axes of a position on this face."""
        return (Y, Z) if self.axis == X else (X, Z) if self.axis == Y else (X, Y)

    def meets(self, other: Face) -> bool:
        """True when both can share a straight edge."""
        if self.axis == other.axis:
            return False
        if not (self.exact and other.exact):
            return True
        along = 3 - self.axis - other.axis
        room = (self.sizes[along] + other.sizes[along]) / 2
        return (
            self._reaches(other.axis, other.center[other.axis])
            and other._reaches(self.axis, self.center[self.axis])
            and abs(self.center[along] - other.center[along]) < room - TOUCH
        )

    def _reaches(self, axis: int, place: float) -> bool:
        return abs(self.center[axis] - place) <= self.sizes[axis] / 2 + TOUCH

    def point(self, u: float, v: float) -> Vec:
        point = list(self.center)
        point[self.uv[0]] += u
        point[self.uv[1]] += v
        return point[0], point[1], point[2]


@dataclass(slots=True)
class Layout:
    boxes: dict[str, list[Box]] = field(default_factory=dict)
    """Outer boxes of everything that adds material, copies included"""
    faces: dict[str, Face | None] = field(default_factory=dict)
    """Every face name of the recipe. None when its place is not known here."""
    positions: dict[str, list[Vec]] = field(default_factory=dict)
    """Centres of holes, slots, pockets and bosses, copies included"""
    copies: dict[str, int] = field(default_factory=dict)
    """How many times each feature exists"""
    problems: list[str] = field(default_factory=list)
    misplaced: dict[str, list[str]] = field(default_factory=dict)
    """Problems that only the positions of a hole cause, by the id of the hole"""

    @property
    def outer(self) -> Box:
        boxes = [box for group in self.boxes.values() for box in group]
        low = tuple(min(box[0][i] for box in boxes) for i in range(3))
        high = tuple(max(box[1][i] for box in boxes) for i in range(3))
        return low, high  # type: ignore[return-value]

    @property
    def size(self) -> Vec:
        low, high = self.outer
        return high[0] - low[0], high[1] - low[1], high[2] - low[2]


def _middle_in(box: Box, room: Box) -> bool:
    """A wall in a hollow box stands where material was taken away before."""
    return all(room[0][i] < (box[0][i] + box[1][i]) / 2 < room[1][i] for i in range(3))


def face_names(feature: Any, first: Any) -> list[str]:
    """Every face name that a feature has. The list is fixed in docs/RECIPE.md."""
    match feature:
        case Block():
            return list(SIDES)
        case Cylinder():
            return ["side", *ENDS[feature.axis]]
        case Profile(shape="l"):
            return ["back", "bottom", "left", "right", "top", "front", "inner_floor", "inner_wall"]
        case Profile(shape="u"):
            outer = ["bottom", "left", "right", "front", "back", "top_left", "top_right"]
            return [*outer, "inner_floor", "inner_left", "inner_right"]
        case Profile():
            outer = ["bottom", "left", "right", "front", "back", "top"]
            return [*outer, "floor_front", "floor_back", "wall_front", "wall_back"]
        case Extrude():
            return ["start", "end", *_edge_names(feature)]
        case Revolve():
            whole = feature.angle == 360
            return [*_edge_names(feature), *([] if whole else ["start", "end"])]
        case Hole():
            return ["wall", "bottom", "head"]
        case Slot() | Pocket():
            return ["wall", "bottom"]
        case Boss():
            return ["side", "top", "hole"]
        case Rib():
            return ["slope", "side_low", "side_high"]
        case Fillet() | Chamfer():
            return ["surface"]
        case Hollow():
            return [f"inner_{name}" for name in face_names(first, first)]
    return []


def _edge_names(feature: Extrude | Revolve) -> list[str]:
    return [f"edge_{i + 1}" for i in range(len(feature.outline.segments) + 1)]


class _Builder:
    def __init__(self, recipe: Recipe, values: Mapping[str, float]) -> None:
        self.recipe = recipe
        self.values = values
        self.layout = Layout()
        self.first = recipe.features[0]
        self.by_id: dict[str, Any] = {}
        self.taken_away: list[Box] = []
        self.numbers: dict[float | str, float] = {}
        self.made = 0
        """Copies that patterns have made so far"""

    # ------------------------------------------------------------------ helpers

    def say(self, feature: Any, text: str) -> None:
        self.layout.problems.append(f"{feature.id}: {text}")

    def misplace(self, feature: Any, before: int) -> None:
        """Note that the problems since then come from the positions of this feature."""
        new = self.layout.problems[before:]
        if new and isinstance(feature, Hole):
            self.layout.misplaced.setdefault(feature.id, []).extend(new)

    def number(self, expression: float | str) -> float:
        known = self.numbers.get(expression)
        if known is None:
            known = self.numbers[expression] = evaluate(expression, self.values)
        return known

    def positive(self, feature: Any, **sizes: float) -> bool:
        wrong = [f"{name} is {value:g}" for name, value in sizes.items() if value <= 0]
        for text in wrong:
            self.say(feature, f"{text}, it must be larger than 0")
        return not wrong

    def add_face(
        self,
        owner: str,
        name: str,
        box: Box,
        side: str,
        *,
        exact: bool = True,
        radius: float | None = None,
    ) -> None:
        axis, end = SIDES[side]
        middle = [(low + high) / 2 for low, high in zip(*box, strict=True)]
        sizes = [high - low for low, high in zip(*box, strict=True)]
        middle[axis] = box[end][axis]
        sizes[axis] = 0.0
        self.layout.faces[f"{owner}.{name}"] = Face(
            (middle[0], middle[1], middle[2]),
            axis,
            (sizes[0], sizes[1], sizes[2]),
            radius,
            exact,
            owner,
        )

    def face(self, feature: Any, name: str) -> Face | None:
        """The face, or None after a problem was noted or when its place is not known."""
        if name not in self.layout.faces:
            owner = name.split(".", 1)[0]
            known = [n for n in self.layout.faces if n.startswith(f"{owner}.")]
            self.say(feature, f"there is no face {name}. {owner} has: {', '.join(known)}")
            return None
        return self.layout.faces[name]

    # ------------------------------------------------------------------ bodies

    def block(self, f: Block) -> None:
        size = [self.number(s) for s in f.size]
        if self.positive(f, width=size[0], depth=size[1], height=size[2]):
            box = self.body(f, size)
            for side in SIDES:
                self.add_face(f.id, side, box, side)

    def cylinder(self, f: Cylinder) -> None:
        diameter, length = self.number(f.diameter), self.number(f.length)
        if not self.positive(f, diameter=diameter, length=length):
            return
        size = [diameter] * 3
        size[AXES[f.axis]] = length
        box = self.body(f, size)
        for side in ENDS[f.axis]:
            self.add_face(f.id, side, box, side, radius=diameter / 2)

    def body(self, f: Any, size: list[float]) -> Box:
        x, y, z = (self.number(a) for a in f.at)
        box = (
            (x - size[0] / 2, y - size[1] / 2, z),
            (x + size[0] / 2, y + size[1] / 2, z + size[2]),
        )
        return self.solid(f, box)

    def solid(self, f: Any, box: Box) -> Box:
        if getattr(f, "operation", "add") == "add":
            boxes = [b for group in self.layout.boxes.values() for b in group]
            if boxes and not any(_touch(box, other) for other in boxes):
                self.say(
                    f,
                    f"it does not touch the rest of the part. It reaches {_reach(box)}, "
                    f"the rest {_reach(self.layout.outer)}. Move it with `at`",
                )
            around = next((n for n in self.layout.boxes if self._contains(n, box)), None)
            if around and not any(_middle_in(box, room) for room in self.taken_away):
                self.say(f, f"it lies completely inside {around}, so it adds nothing. Move it")
            self.layout.boxes[f.id] = [box]
        elif not any(_touch(box, b) for group in self.layout.boxes.values() for b in group):
            self.say(f, "it cuts nothing, because it lies outside the part")
        else:
            self.taken_away.append(box)
        return box

    def _contains(self, name: str, box: Box) -> bool:
        """True when a plain block encloses the box."""
        return isinstance(self.by_id[name], Block) and any(
            all(low[i] <= box[0][i] + TOUCH and box[1][i] <= high[i] + TOUCH for i in range(3))
            for low, high in self.layout.boxes[name]
        )

    def profile(self, f: Profile) -> None:
        w, d, h, t = (self.number(v) for v in (f.width, f.depth, f.height, f.thickness))
        if not self.positive(f, width=w, depth=d, height=h, thickness=t):
            return
        if t >= h or (f.shape == "u" and 2 * t >= w) or (f.shape != "u" and t >= d):
            walls = {"width": w if f.shape == "u" else None, "depth": d, "height": h}
            if f.shape == "u":
                del walls["depth"]
            small = next(
                name for name, v in walls.items() if v and v <= t * (1 + (name == "width"))
            )
            self.say(
                f,
                f"{small} {walls[small]:g} must be much larger than thickness {t:g}. Give {small} "
                "a parameter of its own with a larger value",
            )
            return
        (x0, y0, z0), (x1, y1, z1) = box = self.body(f, [w, d, h])
        floor = z0 + t
        odd = {"l": ("left", "right"), "u": ("front", "back"), "t": ("left", "right")}[f.shape]
        for side in ("bottom", *odd):
            self.add_face(f.id, side, box, side, exact=side not in odd)
        if f.shape == "l":
            self.add_face(f.id, "back", box, "back")
            self.add_face(f.id, "top", ((x0, y1 - t, z0), (x1, y1, z1)), "top")
            self.add_face(f.id, "front", ((x0, y0, z0), (x1, y1, floor)), "front")
            self.add_face(f.id, "inner_floor", ((x0, y0, z0), (x1, y1 - t, floor)), "top")
            self.add_face(f.id, "inner_wall", ((x0, y1 - t, floor), (x1, y1, z1)), "front")
        elif f.shape == "u":
            self.add_face(f.id, "left", box, "left")
            self.add_face(f.id, "right", box, "right")
            self.add_face(f.id, "top_left", ((x0, y0, z0), (x0 + t, y1, z1)), "top")
            self.add_face(f.id, "top_right", ((x1 - t, y0, z0), (x1, y1, z1)), "top")
            self.add_face(f.id, "inner_floor", ((x0 + t, y0, z0), (x1 - t, y1, floor)), "top")
            self.add_face(f.id, "inner_left", ((x0, y0, floor), (x0 + t, y1, z1)), "right")
            self.add_face(f.id, "inner_right", ((x1 - t, y0, floor), (x1, y1, z1)), "left")
        else:
            front, back = (y0 + y1 - t) / 2, (y0 + y1 + t) / 2
            self.add_face(f.id, "front", ((x0, y0, z0), (x1, y1, floor)), "front")
            self.add_face(f.id, "back", ((x0, y0, z0), (x1, y1, floor)), "back")
            self.add_face(f.id, "top", ((x0, front, z0), (x1, back, z1)), "top")
            self.add_face(f.id, "floor_front", ((x0, y0, z0), (x1, front, floor)), "top")
            self.add_face(f.id, "floor_back", ((x0, back, z0), (x1, y1, floor)), "top")
            self.add_face(f.id, "wall_front", ((x0, front, floor), (x1, back, z1)), "front")
            self.add_face(f.id, "wall_back", ((x0, front, floor), (x1, back, z1)), "back")

    def outline(self, f: Extrude | Revolve) -> list[tuple[float, float]]:
        points = [f.outline.start, *(segment.to for segment in f.outline.segments)]
        return [(self.number(p[0]), self.number(p[1])) for p in points]

    def traced(self, f: Extrude | Revolve) -> list[tuple[float, float]]:
        """The corners in order, with one more point in the middle of each arc."""
        points = [f.outline.start]
        for segment in f.outline.segments:
            points += [segment.via, segment.to] if segment.kind == "arc" else [segment.to]
        return [(self.number(p[0]), self.number(p[1])) for p in points]

    def extrude(self, f: Extrude) -> None:
        length = self.number(f.length)
        if not self.positive(f, length=length):
            return
        u, v, w = PLANES[f.plane]
        corners = self.outline(f)
        around = self.traced(f)
        offset = self.number(f.offset)
        low, high = [0.0] * 3, [0.0] * 3
        low[u], high[u] = min(p[0] for p in around), max(p[0] for p in around)
        low[v], high[v] = min(p[1] for p in around), max(p[1] for p in around)
        low[w], high[w] = offset, offset + length
        if not self.positive(f, outline_width=high[u] - low[u], outline_height=high[v] - low[v]):
            return
        if _crosses_itself(self.traced(f)):
            self.say(f, "the outline crosses itself. Go around the shape once, corner by corner")
        box = self.solid(f, ((low[0], low[1], low[2]), (high[0], high[1], high[2])))
        start, end = ENDS["xyz"[w]]
        is_rectangle = len(corners) == 4 and all(s.kind == "line" for s in f.outline.segments)
        self.add_face(f.id, "start", box, start, exact=is_rectangle)
        self.add_face(f.id, "end", box, end, exact=is_rectangle)
        self.outline_faces(f, corners, (u, v, w), (offset, offset + length))

    def outline_faces(
        self,
        f: Extrude | Revolve,
        corners: list[tuple[float, float]],
        axes: tuple[int, int, int],
        depth: tuple[float, float],
    ) -> None:
        u, v, w = axes
        kinds = [*(segment.kind for segment in f.outline.segments), "line"]
        for index, kind in enumerate(kinds):
            name = f"{f.id}.edge_{index + 1}"
            self.layout.faces[name] = None
            (u0, v0), (u1, v1) = corners[index], corners[(index + 1) % len(corners)]
            flat = u if abs(u0 - u1) < TOUCH else v if abs(v0 - v1) < TOUCH else None
            if kind != "line" or flat is None:
                continue
            center, sizes = [0.0] * 3, [0.0] * 3
            center[u], center[v] = (u0 + u1) / 2, (v0 + v1) / 2
            sizes[u], sizes[v] = abs(u0 - u1), abs(v0 - v1)
            center[w], sizes[w] = sum(depth) / 2, depth[1] - depth[0]
            self.layout.faces[name] = Face(
                (center[0], center[1], center[2]), flat, (sizes[0], sizes[1], sizes[2]), body=f.id
            )

    def revolve(self, f: Revolve) -> None:
        corners = self.traced(f)
        if min(p[0] for p in corners) < -TOUCH:
            self.say(
                f, "outline points are [radius, position on the axis]. A radius is never negative"
            )
            return
        angle, axis = self.number(f.angle), AXES[f.axis]
        radius = max(p[0] for p in corners)
        low, high = [-radius] * 3, [radius] * 3
        low[axis], high[axis] = min(p[1] for p in corners), max(p[1] for p in corners)
        if not self.positive(f, angle=angle, radius=radius, length=high[axis] - low[axis]):
            return
        self.solid(f, ((low[0], low[1], low[2]), (high[0], high[1], high[2])))
        corners = self.outline(f)
        for index in range(len(corners)):
            name = f"{f.id}.edge_{index + 1}"
            self.layout.faces[name] = None
            (r0, p0), (r1, p1) = corners[index], corners[(index + 1) % len(corners)]
            segments = f.outline.segments
            is_line = index >= len(segments) or segments[index].kind == "line"
            if is_line and abs(p0 - p1) < TOUCH and angle == 360:
                center, sizes = [0.0] * 3, [2 * max(r0, r1)] * 3
                center[axis], sizes[axis] = p0, 0.0
                self.layout.faces[name] = Face(
                    (center[0], center[1], center[2]),
                    axis,
                    (sizes[0], sizes[1], sizes[2]),
                    max(r0, r1),
                    body=f.id,
                )
        if angle != 360:
            self.layout.faces[f"{f.id}.start"] = self.layout.faces[f"{f.id}.end"] = None

    # ------------------------------------------------------------------ features on a face

    def on_face(self, f: Hole | Slot | Pocket | Boss, half_u: float, half_v: float) -> None:
        for name in face_names(f, self.first):
            self.layout.faces[f"{f.id}.{name}"] = None
        face = self.face(f, f.on)
        spots = [(self.number(u), self.number(v)) for u, v in f.at]
        self.layout.copies[f.id] = len(spots)
        if face is None:
            return
        self.layout.positions[f.id] = [face.point(u, v) for u, v in spots]
        before = len(self.layout.problems)
        for spot in self.layout.positions[f.id]:
            self.inside(f, face, spot, half_u, half_v)
        if pair := _too_close(spots, 2 * half_u if isinstance(f, Hole | Boss) else TOUCH):
            i, j, apart = pair
            self.say(f, f"positions {i} and {j} overlap, they are only {apart:g} apart")
        self.misplace(f, before)

    def inside(self, f: Any, face: Face, spot: Vec, half_u: float, half_v: float) -> None:
        u_axis, v_axis = face.uv
        u, v = spot[u_axis] - face.center[u_axis], spot[v_axis] - face.center[v_axis]
        width, height = face.sizes[u_axis], face.sizes[v_axis]
        if face.radius is not None:
            room = face.radius
            outside = math.hypot(u, v) + max(half_u, half_v) > room + TOUCH
            text = f"which is round with a radius of {room:g}"
        else:
            outside = abs(u) + half_u > width / 2 + TOUCH or abs(v) + half_v > height / 2 + TOUCH
            text = (
                f"which reaches from {-width / 2:g} to {width / 2:g} along {'xyz'[u_axis]} "
                f"and from {-height / 2:g} to {height / 2:g} along {'xyz'[v_axis]}"
            )
        if outside:
            self.say(
                f,
                f"position [{u:g}, {v:g}] with its size of {2 * half_u:g} x {2 * half_v:g} does "
                f"not fit on {f.on}, {text}. Positions count from the centre of the face",
            )

    def hole(self, f: Hole) -> None:
        diameter = self.number(f.diameter)
        head = self.number(f.head_diameter) if f.head_diameter is not None else 0.0
        if not self.positive(f, diameter=diameter):
            diameter = 1.0
        if f.style != "plain" and head <= diameter:
            self.say(f, f"head_diameter {head:g} must be larger than the hole, {diameter:g}")
        depth = None if f.depth == "through" else self.number(f.depth)
        if depth is not None:
            self.positive(f, depth=depth)
        self.on_face(f, max(diameter, head) / 2, max(diameter, head) / 2)
        face = self.layout.faces.get(f.on)
        if face and depth and len(f.at) == 1:
            sizes = [diameter] * 3
            sizes[face.axis] = 0.0
            self.layout.faces[f"{f.id}.bottom"] = self.raised(f, face, -depth, sizes, diameter / 2)

    def slot(self, f: Slot) -> None:
        length, width = self.number(f.length), self.number(f.width)
        if not self.positive(f, length=length, width=width):
            length = width = 1.0
        if length < width:
            self.say(f, f"length {length:g} must not be smaller than width {width:g}")
        angle = math.radians(self.number(f.angle))
        straight = max(length - width, 0) / 2
        half_u = straight * abs(math.cos(angle)) + width / 2
        half_v = straight * abs(math.sin(angle)) + width / 2
        self.on_face(f, half_u, half_v)

    def pocket(self, f: Pocket) -> None:
        width, height = (self.number(s) for s in f.size)
        if not self.positive(f, size_u=width, size_v=height):
            width = height = 1.0
        depth = None if f.depth == "through" else self.number(f.depth)
        if depth is not None:
            self.positive(f, depth=depth)
        self.on_face(f, width / 2, height / 2)
        face = self.layout.faces.get(f.on)
        if face and depth and len(f.at) == 1:
            sizes = [0.0] * 3
            sizes[face.uv[0]], sizes[face.uv[1]] = width, height
            self.layout.faces[f"{f.id}.bottom"] = self.raised(f, face, -depth, sizes, None)

    def boss(self, f: Boss) -> None:
        diameter, height = self.number(f.diameter), self.number(f.height)
        if not self.positive(f, diameter=diameter, height=height):
            diameter = height = 1.0
        if f.hole_diameter is not None and not 0 < self.number(f.hole_diameter) < diameter:
            self.say(f, "hole_diameter must be larger than 0 and smaller than diameter")
        self.on_face(f, diameter / 2, diameter / 2)
        face = self.layout.faces.get(f.on)
        if not face:
            return
        outward = self.direction(face, f.on)
        sizes = [diameter] * 3
        sizes[face.axis] = 0.0
        boxes: list[Box] = []
        for spot in self.layout.positions[f.id]:
            low = [spot[i] - sizes[i] / 2 for i in range(3)]
            high = [spot[i] + sizes[i] / 2 for i in range(3)]
            (high if outward > 0 else low)[face.axis] += outward * height
            boxes.append(((low[0], low[1], low[2]), (high[0], high[1], high[2])))
        self.layout.boxes[f.id] = boxes
        self.layout.faces[f"{f.id}.top"] = self.raised(f, face, height, sizes, diameter / 2)

    def raised(
        self,
        f: Boss | Hole | Pocket,
        face: Face,
        by: float,
        sizes: list[float],
        radius: float | None,
    ) -> Face:
        center = list(self.layout.positions[f.id][0])
        center[face.axis] += self.direction(face, f.on) * by
        return Face(
            (center[0], center[1], center[2]),
            face.axis,
            (sizes[0], sizes[1], sizes[2]),
            radius,
            exact=len(f.at) == 1,
            body=f.id,
        )

    def direction(self, face: Face, name: str) -> float:
        """+1 when the face looks toward the positive end of its axis."""
        short = name.split(".", 1)[1]
        side = short.removeprefix("inner_")
        if side in SIDES and not short.startswith("inner_"):
            return 1.0 if SIDES[side][1] else -1.0
        if short in {"inner_floor", "inner_bottom", "inner_left", "inner_front", "wall_back"}:
            return 1.0
        if short.startswith("inner_") or short == "wall_front":
            return -1.0
        if short in {"start", "end"}:
            return 1.0 if short == "end" else -1.0
        if short in {"floor_front", "floor_back", "top_left", "top_right"}:
            return 1.0
        low, high = self.layout.boxes.get(face.body, [self.layout.outer])[0]
        return 1.0 if face.center[face.axis] >= (low[face.axis] + high[face.axis]) / 2 else -1.0

    # ------------------------------------------------------------------ other features

    def rib(self, f: Rib) -> None:
        for name in face_names(f, self.first):
            self.layout.faces[f"{f.id}.{name}"] = None
        legs = [self.number(leg) for leg in f.legs]
        thickness = self.number(f.thickness)
        if not self.positive(f, first_leg=legs[0], second_leg=legs[1], thickness=thickness):
            return
        one, two = (self.face(f, name) for name in f.between)
        if one is None or two is None:
            return
        if one.axis == two.axis:
            self.say(f, f"{f.between[0]} and {f.between[1]} do not meet in a corner")
            return
        for name, face, other, leg in (
            (f.between[0], one, two, legs[0]),
            (f.between[1], two, one, legs[1]),
        ):
            room = face.sizes[other.axis]
            if leg > room + TOUCH:
                self.say(f, f"its leg on {name} is {leg:g}, but there is only room for {room:g}")
        along = 3 - one.axis - two.axis
        room = min(one.sizes[along], two.sizes[along])
        offset = self.number(f.offset)
        if abs(offset) + thickness / 2 > room / 2 + TOUCH:
            self.say(
                f,
                f"offset {offset:g} with thickness {thickness:g} leaves the corner, which is "
                f"{room:g} long. The offset counts from its middle",
            )

    def edges(self, f: Fillet | Chamfer) -> None:
        self.layout.faces[f"{f.id}.surface"] = None
        size = self.number(f.radius if isinstance(f, Fillet) else f.size)
        self.positive(f, **{"radius" if isinstance(f, Fillet) else "size": size})
        for choice in f.edges:
            if isinstance(choice, EdgesAround):
                self.face(f, choice.face)
            elif isinstance(choice, EdgesAlong):
                self.along(f, choice, size)
            elif isinstance(choice, EdgesBetween):
                one, two = (self.face(f, name) for name in choice.faces)
                if one and two and not one.meets(two):
                    names = " and ".join(choice.faces)
                    others = [name for name, face in self.layout.faces.items() if face]
                    near = [
                        f"{name} meets {', '.join(self.neighbours(face, others)) or 'nothing'}"
                        for name, face in zip(choice.faces, (one, two), strict=True)
                    ]
                    self.say(f, f"{names} share no edge. {'. '.join(near)}")

    def neighbours(self, face: Face, names: list[str]) -> list[str]:
        found = ((name, self.layout.faces[name]) for name in names)
        return [name for name, other in found if other and face.meets(other)]

    def along(self, f: Fillet | Chamfer, choice: EdgesAlong, size: float) -> None:
        boxes = self.layout.boxes.get(choice.feature)
        target = self.by_id[choice.feature]
        if isinstance(target, Cylinder) or boxes is None:
            self.say(
                f, f"{choice.feature} has no straight edges, use 'around' with one of its faces"
            )
            return
        across = [boxes[0][1][i] - boxes[0][0][i] for i in range(3) if i != AXES[choice.axis]]
        if isinstance(target, Block) and 2 * size > min(across) + TOUCH:
            self.say(
                f, f"{size:g} is too large, {choice.feature} is only {min(across):g} wide there"
            )

    def hollow(self, f: Hollow) -> None:
        names = face_names(f, self.first)
        for name in names:
            self.layout.faces[f"{f.id}.{name}"] = None
        wall = self.number(f.wall)
        for name in f.open:
            self.face(f, name)
        if not self.positive(f, wall=wall):
            return
        if 2 * wall >= min(self.layout.size):
            self.say(f, f"wall {wall:g} leaves no hollow in a part of {_by(self.layout.size)}")
            return
        boxes = self.layout.boxes.get(self.first.id)
        if not boxes or not isinstance(self.first, Block | Cylinder):
            return
        low, high = list(boxes[0][0]), list(boxes[0][1])
        opened = {name.split(".", 1)[1] for name in f.open if name.startswith(f"{self.first.id}.")}
        for side, (axis, end) in SIDES.items():
            if side not in opened:
                if end:
                    high[axis] -= wall
                else:
                    low[axis] += wall
        box = ((low[0], low[1], low[2]), (high[0], high[1], high[2]))
        self.taken_away.append(box)
        radius = None
        if isinstance(self.first, Cylinder):
            radius = self.number(self.first.diameter) / 2 - wall
        for side in set(face_names(self.first, self.first)) & set(SIDES) - opened:
            self.add_face(f.id, f"inner_{side}", box, side, radius=radius)

    # ------------------------------------------------------------------ copies

    def count(self, f: Any, expression: float | str) -> int:
        count = self.number(expression)
        if count != int(count) or not 1 <= count <= MOST_COPIES:
            self.say(
                f, f"the count is {count:g}, it must be a whole number from 1 to {MOST_COPIES}"
            )
            return 1
        return int(count)

    def too_many(self, f: LinearPattern | CircularPattern | Mirror) -> bool:
        """Known before anything is calculated, because a few small patterns can multiply."""
        times = 2 if isinstance(f, Mirror) else self.count(f, f.count)
        if isinstance(f, LinearPattern) and f.second_axis:
            times *= self.count(f, f.second_count)
        before = {
            name: max(self.layout.copies.get(name, 1), len(self.layout.positions.get(name, ())))
            for name in f.of
        }
        most = max(before.values()) * times
        if most > MOST_COPIES:
            self.say(f, f"it would make {most} copies, the most is {MOST_COPIES}")
            return True
        self.made += sum(before.values()) * (times - 1)
        if self.made > MOST_IN_ALL:
            self.say(f, f"all patterns together make more than {MOST_IN_ALL} copies")
            return True
        return False

    def pattern(self, f: LinearPattern | CircularPattern | Mirror) -> None:
        if self.too_many(f):
            return
        moves = list(self.moves(f))
        for name in f.of:
            target = self.by_id[name]
            spots = self.layout.positions.get(name, [])
            copies = [move(spot) for move in moves for spot in spots]
            if spots and not getattr(target, "angle", 0):
                copies = _new_spots(spots, copies)
                self.layout.copies[name] = len(spots) + len(copies)
            else:
                self.layout.copies[name] = self.layout.copies.get(name, 1) * (len(moves) + 1)
            face = self.layout.faces.get(getattr(target, "on", ""))
            # A face that is copied together with its hole moves along, so every copy fits again.
            along = str(getattr(target, "on", "")).split(".", 1)[0] in f.of
            if face and not along and not isinstance(f, Mirror) and not getattr(target, "angle", 0):
                half = self.half_size(target)
                for spot in copies:
                    if abs(spot[face.axis] - face.center[face.axis]) < TOUCH:
                        before = len(self.layout.problems)
                        self.inside(target, face, spot, *half)
                        if len(self.layout.problems) > before:
                            self.layout.problems[-1] = (
                                f"{f.id}: a copy of {self.layout.problems[-1]}"
                            )
                            self.misplace(target, before)
                            break
            if (
                face
                and not along
                and isinstance(f, LinearPattern)
                and any(abs(spot[face.axis] - face.center[face.axis]) > TOUCH for spot in copies)
            ):
                flat = " or ".join("xyz"[axis] for axis in face.uv)
                self.say(f, f"{name} sits on a face that runs along {flat}, so use that axis")
            if spots:
                self.layout.positions[name] = spots + copies
            if name in self.layout.boxes:
                originals = self.layout.boxes[name]
                self.layout.boxes[name] = originals + [
                    _moved(box, move) for move in moves for box in originals
                ]

    def half_size(self, f: Any) -> tuple[float, float]:
        if isinstance(f, Pocket):
            return self.number(f.size[0]) / 2, self.number(f.size[1]) / 2
        if isinstance(f, Slot):
            return self.number(f.length) / 2, self.number(f.width) / 2
        half = self.number(f.diameter) / 2
        return half, half

    def moves(self, f: LinearPattern | CircularPattern | Mirror) -> Iterator[Any]:
        if isinstance(f, LinearPattern):
            count, spacing = self.count(f, f.count), self.number(f.spacing)
            second = self.count(f, f.second_count) if f.second_axis else 1
            second_spacing = self.number(f.second_spacing)
            if (count > 1 and not spacing) or (second > 1 and not second_spacing):
                self.say(f, "the spacing must not be 0")
            for j in range(second):
                for i in range(count):
                    if i or j:
                        shift = [0.0] * 3
                        shift[AXES[f.axis]] += i * spacing
                        if f.second_axis:
                            shift[AXES[f.second_axis]] += j * second_spacing
                        yield lambda p, s=tuple(shift): (p[0] + s[0], p[1] + s[1], p[2] + s[2])
        elif isinstance(f, CircularPattern):
            count, angle = self.count(f, f.count), self.number(f.angle)
            center = [self.number(c) for c in f.center]
            full = abs(angle) >= 360
            turn = math.radians(angle / (count if full else max(count - 1, 1)))
            for i in range(1, count):
                yield partial(_turned, center=center, axis=AXES[f.axis], angle=turn * i)
        else:
            axis, offset = PLANES[f.plane][2], self.number(f.offset)

            def mirrored(p: Vec) -> Vec:
                q = list(p)
                q[axis] = 2 * offset - q[axis]
                return q[0], q[1], q[2]

            yield mirrored

    # ------------------------------------------------------------------ all together

    def run(self) -> Layout:
        steps = {
            Block: self.block,
            Cylinder: self.cylinder,
            Profile: self.profile,
            Extrude: self.extrude,
            Revolve: self.revolve,
            Hole: self.hole,
            Slot: self.slot,
            Pocket: self.pocket,
            Boss: self.boss,
            Rib: self.rib,
            Fillet: self.edges,
            Chamfer: self.edges,
            Hollow: self.hollow,
            LinearPattern: self.pattern,
            CircularPattern: self.pattern,
            Mirror: self.pattern,
        }
        for feature in self.recipe.features:
            self.by_id[feature.id] = feature
            for name in face_names(feature, self.first):
                self.layout.faces.setdefault(f"{feature.id}.{name}", None)
            try:
                steps[type(feature)](feature)
            except FormulaError as error:
                self.say(feature, str(error))
            self.layout.copies.setdefault(feature.id, 1)
            if not self.layout.boxes:
                break
        roles = self.recipe.faces
        for name in (*roles.fixed, *roles.load):
            if name not in self.layout.faces and self.layout.boxes:
                owner = name.split(".", 1)[0]
                known = [n for n in self.layout.faces if n.startswith(f"{owner}.")]
                self.layout.problems.append(
                    f"there is no face {name}. {owner} has: {', '.join(known)}"
                )
        return self.layout


def _touch(a: Box, b: Box) -> bool:
    return all(a[0][i] <= b[1][i] + TOUCH and b[0][i] <= a[1][i] + TOUCH for i in range(3))


def _reach(box: Box) -> str:
    return ", ".join(f"{n} {box[0][i]:g} to {box[1][i]:g}" for i, n in enumerate("xyz"))


def _by(size: Vec) -> str:
    return " x ".join(f"{s:g}" for s in size)


def _turned(p: Vec, center: list[float], axis: int, angle: float) -> Vec:
    one, two = ((Y, Z), (Z, X), (X, Y))[axis]
    q = list(p)
    a, b = p[one] - center[one], p[two] - center[two]
    q[one] = center[one] + a * math.cos(angle) - b * math.sin(angle)
    q[two] = center[two] + a * math.sin(angle) + b * math.cos(angle)
    return q[0], q[1], q[2]


def _too_close(spots: list[tuple[float, float]], room: float) -> tuple[int, int, float] | None:
    """Two positions, counted from 1, that are less than `room` apart, and their distance."""
    order = sorted(enumerate(spots, 1), key=lambda item: item[1])
    for index, (i, a) in enumerate(order):
        for j, b in order[index + 1 :]:
            if b[0] - a[0] >= room:
                break
            apart = math.hypot(a[0] - b[0], a[1] - b[1])
            if apart < room:
                return min(i, j), max(i, j), apart
    return None


def _new_spots(spots: list[Vec], copies: list[Vec]) -> list[Vec]:
    """The copies that do not lie on top of another one, because those are the same hole."""
    known = {_rounded(spot) for spot in spots}
    found: list[Vec] = []
    for spot in copies:
        place = _rounded(spot)
        if place not in known:
            known.add(place)
            found.append(spot)
    return found


def _rounded(spot: Vec) -> Vec:
    return round(spot[0], 5) + 0.0, round(spot[1], 5) + 0.0, round(spot[2], 5) + 0.0


def _moved(box: Box, move: Any) -> Box:
    corners = [
        move((box[i][0], box[j][1], box[k][2])) for i in (0, 1) for j in (0, 1) for k in (0, 1)
    ]
    low = [min(c[i] for c in corners) for i in range(3)]
    high = [max(c[i] for c in corners) for i in range(3)]
    return (low[0], low[1], low[2]), (high[0], high[1], high[2])


def _crosses_itself(points: list[tuple[float, float]]) -> bool:
    def side(a: tuple[float, float], b: tuple[float, float], c: tuple[float, float]) -> float:
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    lines = list(zip(points, points[1:] + points[:1], strict=True))
    return any(
        side(a, b, c) * side(a, b, d) < -TOUCH and side(c, d, a) * side(c, d, b) < -TOUCH
        for (a, b), (c, d) in combinations(lines, 2)
    )


def lay_out(recipe: Recipe, values: Mapping[str, float] | None = None) -> Layout:
    """Place everything in the recipe. Problems are noted, never raised."""
    return _Builder(recipe, recipe.values() if values is None else values).run()
