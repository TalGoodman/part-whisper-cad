"""From a plan to a draft with sliders and formulas. See plan.py.

The AI has said which pieces there are and where each one sits. Here every piece gets its place
inside or on the piece it belongs to, every row and circle of holes its positions, and every size
its slider. When something does not fit, sizes that nobody named become larger (`room.py`).
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from part_whisper.ai import said
from part_whisper.ai.draft import DraftProblem
from part_whisper.ai.finish import CLEARANCE
from part_whisper.ai.guard import well_formed
from part_whisper.ai.linear import Lin, Sliders, lin
from part_whisper.ai.plan import Cut, Piece, Plan
from part_whisper.ai.room import (
    AXIS_OF,
    HEAD,
    PLAY,
    Free,
    along_of,
    is_flat,
    make_room,
    pitch_of,
    ring_spots,
    row_axis,
    screw_for,
    sign_of,
    slot_axis,
    two_sides_axis,
)
from part_whisper.ai.wording import plain_name

NAMES = ("width", "depth", "height")
MOST_BODIES = 12
"""More open slots than this become one slot and a pattern"""
ENDS = {0: ("left", "right"), 1: ("front", "back"), 2: ("bottom", "top")}
_TAKEN = re.compile(r"(?:^|_)(?:holes?|bore|cutout|recess|opening|notch|slot)(?=_|$|\d)")
"""Names that only something cut out may have, see `_solid_holes` in draft.py"""


@dataclass(slots=True)
class Solid:
    """A piece with its place, as sums of sliders."""

    piece: Piece
    size: list[Lin]
    middle: list[Lin]
    wall: Lin | None = None
    room: list[Lin | None] = field(default_factory=lambda: [None, None, None])
    """Clear width inside, along each axis across the hollow"""
    ids: list[str] = field(default_factory=list)
    """Everything that belongs to it and is repeated with it"""
    step: dict[str, Any] | None = None
    """The pattern that repeats it"""

    def edge(self, axis: int, sign: float) -> Lin:
        return self.middle[axis] + self.size[axis] * (0.5 * sign)

    @property
    def bottom(self) -> list[float | str]:
        """The place of the piece as a recipe names it: the centre of the bottom."""
        x, y, _ = self.middle
        return [x.formula(), y.formula(), self.edge(2, -1).formula()]


@dataclass(slots=True)
class Compiled:
    """The draft of a part, and what the plan promises about it."""

    draft: dict[str, Any]
    plan: Plan
    """The plan with the sizes that were made larger"""
    solids: dict[str, Solid]
    values: dict[str, float]


def compile_plan(plan: Plan, text: str, *, load: bool = False) -> Compiled:
    """Raises DraftProblem when the pieces do not go together. The messages are for the AI."""
    plan = plan.model_copy(deep=True)
    _rename(plan)
    if not well_formed(plan):
        # Every walk from a piece down to the first one would be endless.
        raise DraftProblem(["each name may be used once, and a piece sits on an earlier piece"])
    make_room(plan, text)
    made = _Maker(plan, text).run(load)
    for what, number in (("sizes", "parameters"), ("pieces and cuts", "features")):
        if len(made.draft[number]) > MOST_LINES:
            raise DraftProblem(
                [f"the part has {len(made.draft[number])} {what}, and {MOST_LINES} is the "
                 "limit. Use one cut with a count for holes and slots that are alike"]
            )  # fmt: skip
    return made


MOST_LINES = 40
"""As many parameters and features as a recipe may have"""


def _rename(plan: Plan) -> None:
    """A solid piece can't be called a hole."""
    new: dict[str, str] = {}
    taken = {piece.id for piece in plan.pieces} | {cut.id for cut in plan.cuts}
    for piece in plan.pieces:
        if not _TAKEN.search(piece.id):
            continue
        name = _TAKEN.sub("", piece.id).strip("_") or "piece"
        name = name if name[0].isalpha() else f"piece_{name}"
        name = next(
            n for n in (name, *(f"{name[:21]}_{i}" for i in range(2, 99))) if n not in taken
        )
        taken.add(name)
        new[piece.id] = name
    for piece in plan.pieces:
        piece.id, piece.on = new.get(piece.id, piece.id), new.get(piece.on or "", piece.on)
    for cut in plan.cuts:
        cut.into = new.get(cut.into, cut.into)


def words_of(name: str) -> str:
    return plain_name(name, "piece").capitalize()


class _Maker:
    def __init__(self, plan: Plan, text: str) -> None:
        self.plan = plan
        self.text = text
        self.pieces = {piece.id: piece for piece in plan.pieces}
        self.sliders = Sliders()
        self.solids: dict[str, Solid] = {}
        self.features: list[dict[str, Any]] = []
        self.shared: dict[tuple[str, float], Lin] = {}
        self.free = Free(plan)

    # ------------------------------------------------------------------ helpers

    def value(self, size: Lin) -> float:
        return size.value(self.sliders.values)

    def slider(self, name: str, label: str, value: float, *, unit: str = "mm") -> Lin:
        true = said.said_length(value, self.text) if unit == "mm" else False
        return self.sliders.add(name, label, value, said=true, unit=unit)

    def add(self, feature: dict[str, Any], *owners: Solid) -> None:
        self.features.append(feature)
        for solid in owners:
            solid.ids.append(feature["id"])

    def family(self, solid: Solid) -> list[Solid]:
        """The piece and everything it sits on, because a pattern repeats them together."""
        found = [solid]
        while (on := found[-1].piece.on) and len(found) <= len(self.solids):
            found.append(self.solids[on])
        return found

    def children(self, piece: Piece) -> list[Piece]:
        return [other for other in self.plan.pieces if other.on == piece.id]

    # ------------------------------------------------------------------ the whole part

    def run(self, load: bool) -> Compiled:
        for piece in self.plan.pieces:
            self.solid(piece)
        later = [p for p in self.plan.pieces if p.inside != "solid" and not self.simple(p)]
        waiting = [p for p in self.plan.pieces if self.stands_inside(p)]
        for piece in self.plan.pieces:
            if piece not in waiting:
                self.body(piece)
                if piece.inside != "solid" and piece not in later:
                    self.hollow(piece)
        for piece in later:
            self.bore(piece)
        for piece in waiting:
            self.body(piece)
            if piece.inside != "solid":
                self.bore(piece)
        for cut in self.plan.cuts:
            self.cut(cut)
        for solid in reversed(self.solids.values()):
            if solid.step:
                solid.step["of"] = [i for i in solid.ids if i not in self.hollows()][:20]
                self.add(solid.step, *self.family(solid)[1:])
        fixed, loaded = self.faces()
        draft = {
            "name": "Part",
            "summary": "A part.",
            "parameters": self.sliders.data,
            "features": self.features,
            "fixed_faces": fixed if load else [],
            "load_faces": loaded if load else [],
            "assumptions": [],
        }
        return Compiled(draft, self.plan, self.solids, self.sliders.values)

    def hollows(self) -> set[str]:
        return {f["id"] for f in self.features if f["type"] == "hollow"}

    def stands_inside(self, piece: Piece) -> bool:
        """Inside a hollow piece, or on something that stands there."""
        for _ in self.pieces:
            if not piece.on:
                return False
            if piece.side == "inside":
                return True
            piece = self.pieces[piece.on]
        return False

    def simple(self, piece: Piece) -> bool:
        """The first piece can be hollowed out at once, when nothing else touches its inside."""
        if piece is not self.plan.pieces[0] or piece.shape not in {"block", "round"}:
            return False
        if piece.shape == "round" and (piece.thing_inside or along_of(piece) != 2):
            return False
        if piece.inside == "open_both" and piece.height < 3 * (piece.wall or 2.5):
            return False  # a flat ring
        return not any(
            p.side == "center"
            or (not is_flat(piece, p.side) and p.side != "inside")
            or self.covers(piece, p)
            or self.narrows(piece, p)
            for p in self.children(piece)
        )

    def narrows(self, piece: Piece, child: Piece) -> bool:
        """A hollow piece goes on at the open end of this one. Between them stays a ring."""
        ends = {"top", "bottom"} if piece.inside == "open_both" else set[str]()
        return child.side in ends and child.count == 1 and child.inside == "open_both"

    def covers(self, piece: Piece, child: Piece) -> bool:
        """The child lies over an open end, so the hollow has to go on through it."""
        opened = {"open_top": {"top"}, "open_bottom": {"bottom"}, "open_both": {"top", "bottom"}}
        if child.side not in opened.get(piece.inside, set()) or child.count > 1:
            return False
        if child.inside != "solid" or child.place != "middle":
            return child.inside == "open_both"
        wall = piece.wall or 2.0
        return min(child.width, child.depth) >= min(piece.width, piece.depth) - 2 * wall + 2

    # ------------------------------------------------------------------ sizes and places

    def sizes(self, piece: Piece) -> tuple[list[Lin], Lin | None, list[Lin | None]]:
        """The outer size with sliders, the wall and the clear width inside."""
        alone = len(self.plan.pieces) == 1
        prefix = "" if alone else f"{piece.id}_"
        front = "" if alone else f"{words_of(piece.id)} "
        numbers = [piece.width, piece.depth, piece.height]
        parent = self.solids.get(piece.on or "")
        normal = AXIS_OF.get(piece.side, 2) if parent else None
        along = along_of(piece)
        round_ = piece.shape in {"round", "cone", "hexagon"}
        found: list[Lin | None] = [None, None, None]
        room: list[Lin | None] = [None, None, None]

        def name_it(text: str) -> str:
            name = f"{front}{text}"
            return name[:1].upper() + name[1:]

        wall = None
        if piece.inside != "solid":
            value = piece.wall or 2.5
            key = ("wall", round(value, 3))
            if key not in self.shared:
                self.shared[key] = self.slider("wall", "Wall thickness", value)
            wall = self.shared[key]
        across = [i for i in range(3) if i != along]
        if piece.inside != "solid" and piece.thing_inside:
            thing = self.slider(f"{prefix}thing", name_it("fits around"), piece.thing_inside)
            gap = self.slider(f"{prefix}gap", name_it("play around it"), PLAY)
            clear = thing + gap
            square = abs(numbers[across[0]] - numbers[across[1]]) < 0.01 * numbers[across[0]]
            wide = min(across, key=lambda i: numbers[i])
            for axis in across:
                if round_ or square or axis == wide:
                    room[axis] = clear
                    found[axis] = clear + (wall or Lin()) * 2
        elif piece.goes_into and (round_ or piece.width == piece.depth):
            hole = self.slider(f"{prefix}opening", name_it("goes into"), piece.goes_into)
            play = round(piece.goes_into - numbers[across[0]], 2)
            gap = self.slider(f"{prefix}gap", name_it("play in it"), play if play > 0 else PLAY)
            for axis in across:
                found[axis] = hole - gap
        for axis, inner in enumerate(piece.room):
            if inner is None or found[axis] is not None:
                continue
            word = "diameter" if round_ else NAMES[axis]
            clear = self.slider(f"{prefix}inner_{word}", name_it(f"{word} inside"), inner)
            around = wall or self.thickness(piece.height, prefix, name_it("thickness"))
            found[axis] = clear + around * piece.walls_around
            room[axis] = clear if wall else None
            if round_:
                found[1], room[1] = found[0], room[0]
        if piece.inner_height and wall and found[2] is None:
            clear = self.slider(
                f"{prefix}inner_height", name_it("height inside"), piece.inner_height
            )
            found[2] = clear + wall
        if round_ and found[across[0]] is None:
            value = numbers[across[0]]
            size = self.like(parent, piece, across, value) if parent else None
            if size is None:
                size = self.slider(f"{prefix}diameter", name_it("diameter"), value)
            for axis in across:
                found[axis] = size
        if piece.shape == "hexagon" and (flats := found[across[0]]):
            found[across[1]] = flats * (2 / math.sqrt(3))
        if parent and piece.side == "inside" and piece.shape == "block":
            self.fill_inside(piece, parent, found, prefix, name_it)
        thin = min(range(3), key=lambda i: numbers[i])
        others = [numbers[i] for i in range(3) if i != thin]
        solid = piece.inside == "solid"
        is_plate = (
            solid and piece.shape in {"block", "point"} and numbers[thin] <= 0.4 * min(others)
        )
        for axis in range(3):
            if found[axis] is not None:
                continue
            value = numbers[axis]
            size = None
            if parent and axis != normal and parent.piece.count == 1:
                size = self.same_as(parent, axis, value)
            if size is None and is_plate and axis == thin:
                size = self.thickness(value, prefix, name_it("thickness"))
            if size is None:
                word = "length" if round_ and axis == along and along != 2 else NAMES[axis]
                size = self.slider(f"{prefix}{word}", name_it(word), value)
            found[axis] = size
        if wall is not None:
            for axis in across:
                outer = found[axis]
                if room[axis] is None and outer is not None:
                    room[axis] = outer - wall * 2
        return [lin(size or 0.0) for size in found], wall, room

    def fill_inside(
        self, piece: Piece, parent: Solid, found: list[Lin | None], prefix: str,
        name_it: Callable[[str], str],
    ) -> None:  # fmt: skip
        """A wall in a box reaches from wall to wall and up to the rim, also when a slider of the
        box moves. A lower one stays lower by the same size, unless the user names its height."""
        sizes = [piece.width, piece.depth]
        across = 0 if sizes[0] > sizes[1] else 1
        clear = parent.room[across]
        if clear is not None and parent.piece.shape == "block":
            outer = self.value(parent.size[across])
            if self.value(clear) - 1.5 <= sizes[across] <= outer + 0.01:
                found[across] = clear
        floor = parent.wall if parent.wall and parent.piece.inside == "open_top" else Lin()
        high = parent.size[2] - floor
        lower = round(self.value(high) - piece.height, 2)
        if parent.piece.inside == "solid" or lower > 0.8 * self.value(high):
            return
        if lower <= 0.5:
            found[2] = high
        elif not said.said_length(piece.height, self.text):
            less = self.slider(f"{prefix}lower", name_it("lower than the rim by"), lower)
            found[2] = high - less

    def thickness(self, value: float, prefix: str, label: str) -> Lin:
        """Plates of the same thickness share one slider."""
        key = ("thickness", round(value, 3))
        if key not in self.shared:
            used = sum(
                value in (p.width, p.depth, p.height) and p.shape in {"block", "point"}
                for p in self.plan.pieces
            )
            name = "thickness" if used > 1 else f"{prefix}thickness"
            self.shared[key] = self.slider(name, "Thickness" if used > 1 else label, value)
        return self.shared[key]

    def same_as(self, parent: Solid, axis: int, value: float) -> Lin | None:
        """A piece that is as wide as the one below it stays so when the slider moves."""
        same = abs(self.value(parent.size[axis]) - value) < 1e-3
        return parent.size[axis] if same and parent.piece.shape != "hexagon" else None

    def like(self, parent: Solid, piece: Piece, across: list[int], value: float) -> Lin | None:
        """The same diameter as the round piece below it, or as the end of a cone."""
        if parent.piece.shape != "round" or along_of(parent.piece) != along_of(piece):
            return None
        return self.same_as(parent, across[0], value)

    def solid(self, piece: Piece) -> None:
        size, wall, room = self.sizes(piece)
        middle = [Lin(), Lin(), size[2] * 0.5]
        solid = Solid(piece, size, middle, wall, room)
        self.solids[piece.id] = solid
        if piece.shape == "cone":
            self.cone_top(solid)
        if not piece.on:
            return
        parent = self.solids[piece.on]
        if piece.shape == "rib":
            return
        solid.middle = [lin(m) for m in parent.middle]
        normal, sign = AXIS_OF.get(piece.side, 2), sign_of(piece.side)
        if piece.side == "inside":
            floor = parent.wall if parent.wall and parent.piece.inside == "open_top" else Lin()
            solid.middle[2] = parent.edge(2, -1) + floor + size[2] * 0.5
        elif piece.side != "center":
            if piece.shape == "round" and along_of(piece) != normal:
                # A bar across the end of a post: it would touch only along a line.
                solid.middle[normal] = parent.edge(normal, sign)
            elif is_flat(parent.piece, piece.side):
                solid.middle[normal] = parent.edge(normal, sign) + size[normal] * (0.5 * sign)
            else:
                # A round side has no flat face, so the piece starts in the middle of it.
                inner = self.start_in(parent, solid, normal)
                size[normal] = size[normal] + inner
                solid.middle[normal] = (
                    parent.middle[normal]
                    + (parent.size[normal] * 0.5 - inner + size[normal] * 0.5) * sign
                )
        self.flush(solid, parent, normal)
        if piece.count > 1:
            self.repeat(solid, parent, normal)

    def start_in(self, parent: Solid, child: Solid, normal: int) -> Lin:
        """How deep a piece reaches into a round side. Hollow pieces are cut free afterwards, but
        not from the copies of a pattern. So these reach in only as deep as they have to."""
        piece = child.piece
        if piece.count == 1 or piece.arrange != "circle":
            return parent.size[normal] * 0.5
        radius = 0.5 * self.value(parent.size[normal])
        half = 0.5 * self.value(child.size[3 - normal - along_of(parent.piece)])
        gap = radius - math.sqrt(max(radius**2 - half**2, 0.0))
        least = min(1.0, gap / radius + 0.1)
        if parent.wall is not None and self.value(parent.wall) >= gap:
            return parent.wall
        return parent.size[normal] * (0.5 * max(least, 0.35))

    def flush(self, solid: Solid, parent: Solid, normal: int) -> None:
        """Move the piece to the edge that the plan names."""
        place = solid.piece.place
        if place == "middle":
            return
        axis, sign = AXIS_OF[place.removesuffix("_edge")], sign_of(place.removesuffix("_edge"))
        if axis == normal and solid.piece.side not in {"inside", "center"}:
            return
        outer = parent.size[axis]
        if solid.piece.side == "inside" and (clear := parent.room[axis]) is not None:
            outer = clear
        solid.middle[axis] = parent.middle[axis] + (outer - solid.size[axis]) * (0.5 * sign)

    def cone_top(self, solid: Solid) -> None:
        piece = solid.piece
        alone = len(self.plan.pieces) == 1
        label = "Width at the top" if alone else f"{words_of(piece.id)} width at the top"
        name = "top_diameter" if alone else f"{piece.id}_top_diameter"
        top = self.slider(name, label, piece.top_width or piece.width / 2)
        solid.room[2] = top  # kept here, because a cone has no other use for it

    # ------------------------------------------------------------------ several equal pieces

    def repeat(self, solid: Solid, parent: Solid, normal: int) -> None:
        """Put the first of several equal pieces in its place, and prepare the pattern."""
        piece = solid.piece
        a, b = [i for i in range(3) if i != normal]
        count, name = piece.count, f"{piece.id}_row"
        arrange = piece.arrange
        round_ = parent.piece.shape in {"round", "cone"} and is_flat(parent.piece, piece.side)
        if arrange == "circle" or (arrange == "corners" and round_):
            self.around(solid, parent, normal)
            return
        step: dict[str, Any] = {"type": "linear_pattern", "id": name, "of": []}
        if arrange in {"corners", "grid"} and count >= 4:
            columns, rows = (2, 2) if arrange == "corners" else _grid(count, parent, a, b, self)
            for key, axis, number in (("", a, columns), ("second_", b, rows)):
                apart = self.apart(solid, parent, axis, number, spread=arrange == "corners")
                solid.middle[axis] = parent.middle[axis] - apart * ((number - 1) / 2)
                step |= {f"{key}axis": "xyz"[axis], f"{key}count": number}
                step[f"{key}spacing"] = apart.formula()
            solid.step = step
            return
        if arrange == "two_sides":
            axis = two_sides_axis(self.plan, parent.piece, piece)
        else:
            axis = row_axis(parent.piece, piece.side, piece)
        apart = self.apart(solid, parent, axis, count, spread=arrange == "two_sides")
        solid.middle[axis] = parent.middle[axis] - apart * ((count - 1) / 2)
        step |= {"axis": "xyz"[axis], "count": count, "spacing": apart.formula()}
        solid.step = step

    def apart(self, solid: Solid, parent: Solid, axis: int, count: int, *, spread: bool) -> Lin:
        """The distance from one piece to the next one."""
        piece = solid.piece
        outer = parent.size[axis]
        if piece.side == "inside" and (clear := parent.room[axis]) is not None:
            outer = clear
        if count < 2:
            return Lin(1.0)
        if piece.spacing:
            label = f"Distance between the {words_of(piece.id).lower()}"
            return self.slider(f"{piece.id}_spacing", label, piece.spacing)
        if spread:
            return (outer - solid.size[axis]) * (1 / (count - 1))
        if piece.side == "inside" and piece.shape == "block":
            # Walls in a box: every compartment is as wide as the others.
            return (outer + solid.size[axis]) * (1 / (count + 1))
        margin = self.free.margin(parent.piece, piece)
        return (outer - margin * 2) * (1 / count) if margin else outer * (1 / count)

    def around(self, solid: Solid, parent: Solid, normal: int) -> None:
        piece = solid.piece
        if not is_flat(parent.piece, piece.side) and parent.piece.shape != "wedge":
            # On the side of a round hub: each one is in its place already, and the copies turn
            # around the axis of the hub.
            solid.step = self.turned(f"{piece.id}_circle", parent, piece.count)
            return
        a, b = [i for i in range(3) if i != normal]
        if piece.spacing:
            across = self.slider(
                f"{piece.id}_circle", f"Circle of the {words_of(piece.id).lower()}", piece.spacing
            )
        else:
            outer = (
                parent.size[a]
                if self.value(parent.size[a]) <= self.value(parent.size[b])
                else (parent.size[b])
            )
            across = outer - solid.size[a]
        solid.middle[a] = parent.middle[a] + across * 0.5
        solid.middle[b] = lin(parent.middle[b])
        solid.step = self.turned(f"{piece.id}_circle", parent, piece.count, normal)

    def turned(
        self, name: str, around: Solid, count: int, axis: int | None = None
    ) -> dict[str, Any]:
        """A pattern that turns around a piece, around its own long axis if no other is given."""
        axis = along_of(around.piece) if axis is None else axis
        return {
            "type": "circular_pattern",
            "id": name,
            "of": [],
            "axis": "xyz"[axis],
            "center": [lin(m).formula() for m in around.middle],
            "count": count,
        }

    # ------------------------------------------------------------------ bodies

    def body(self, piece: Piece) -> None:
        solid = self.solids[piece.id]
        owners = self.family(solid)
        if piece.shape == "rib":
            self.rib(piece)
            return
        axis = along_of(piece)
        name = piece.id
        if piece.shape == "block" and piece.has_round_ends:
            self.round_ended(name, solid, owners)
        elif piece.shape == "block":
            size = [s.formula() for s in solid.size]
            self.add({"type": "block", "id": name, "size": size, "at": solid.bottom}, *owners)
        elif piece.shape == "round":
            across = next(i for i in range(3) if i != axis)
            self.add(
                {
                    "type": "cylinder",
                    "id": name,
                    "diameter": solid.size[across].formula(),
                    "length": solid.size[axis].formula(),
                    "axis": "xyz"[axis],
                    "at": solid.bottom,
                },
                *owners,
            )
        elif piece.shape == "cone":
            bottom, top = solid.size[0] * 0.5, lin(solid.room[2] or 0.0) * 0.5
            self.cone(name, solid, bottom, top, solid.edge(2, -1), solid.edge(2, 1), owners)
        elif piece.shape == "hexagon":
            self.drawn(name, solid, axis, _hexagon(solid, axis), owners)
        elif piece.shape == "wedge":
            y, z = solid.middle[1], solid.edge(2, -1)
            half = solid.size[1] * 0.5
            self.drawn(
                name,
                solid,
                0,
                [(y - half, z), (y + half, z), (y + half, z + solid.size[2])],
                owners,
            )
        else:
            self.point(piece, solid, owners)

    def round_ended(self, name: str, solid: Solid, owners: list[Solid]) -> None:
        """A strip whose short sides are half circles."""
        sizes = [self.value(size) for size in solid.size]
        thin = min(range(3), key=lambda i: sizes[i])
        u, v = (i for i in range(3) if i != thin)
        long, short = (u, v) if sizes[u] >= sizes[v] else (v, u)
        half, radius = solid.size[long] * 0.5, solid.size[short] * 0.5

        def at(along: Lin, across: Lin) -> list[float | str]:
            spot = {long: solid.middle[long] + along, short: solid.middle[short] + across}
            return [spot[u].formula(), spot[v].formula()]

        none = Lin()
        segments = [
            {"kind": "line", "to": at(half - radius, radius * -1)},
            {"kind": "arc", "via": at(half, none), "to": at(half - radius, radius)},
            {"kind": "line", "to": at(radius - half, radius)},
            {"kind": "arc", "via": at(half * -1, none), "to": at(radius - half, radius * -1)},
        ]
        self.add(
            {
                "type": "extrude",
                "id": name,
                "plane": {0: "yz", 1: "xz", 2: "xy"}[thin],
                "outline": {"start": at(radius - half, radius * -1), "segments": segments},
                "length": solid.size[thin].formula(),
                "offset": solid.edge(thin, -1).formula(),
                "operation": "add",
            },
            *owners,
        )

    def drawn(
        self,
        name: str,
        solid: Solid,
        axis: int,
        corners: list[tuple[Lin, Lin]],
        owners: list[Solid],
        operation: str = "add",
    ) -> None:
        start, *rest = [[u.formula(), v.formula()] for u, v in corners]
        self.add(
            {
                "type": "extrude",
                "id": name,
                "plane": {0: "yz", 1: "xz", 2: "xy"}[axis],
                "outline": {"start": start, "segments": [{"kind": "line", "to": c} for c in rest]},
                "length": solid.size[axis].formula(),
                "offset": solid.edge(axis, -1).formula(),
                "operation": operation,
            },
            *owners,
        )

    def cone(
        self,
        name: str,
        solid: Solid,
        bottom: Lin,
        top: Lin,
        low: Lin,
        high: Lin,
        owners: list[Solid],
        operation: str = "add",
    ) -> None:
        if any(solid.middle[i].terms or abs(solid.middle[i].const) > 1e-6 for i in (0, 1)):
            raise DraftProblem(
                [f"{solid.piece.id}: a cone must stand in the middle. Use place middle"]
            )
        corners = [[bottom, low], [top, high], [Lin(), high]]
        self.add(
            {
                "type": "revolve",
                "id": name,
                "axis": "z",
                "outline": {
                    "start": [0, low.formula()],
                    "segments": [
                        {"kind": "line", "to": [r.formula(), z.formula()]} for r, z in corners
                    ],
                },
                "operation": operation,
            },
            *owners,
        )

    def point(self, piece: Piece, solid: Solid, owners: list[Solid]) -> None:
        """A flat piece that narrows to a tip, away from the piece that it sits on."""
        side = piece.side if piece.side in AXIS_OF and piece.on else "top"
        normal, sign = AXIS_OF[side], sign_of(side)
        sizes = [self.value(s) for s in solid.size]
        flat = min((i for i in range(3) if i != normal), key=lambda i: sizes[i])
        wide = 3 - normal - flat
        base, tip = solid.edge(normal, -sign), solid.edge(normal, sign)
        half = solid.size[wide] * 0.5
        middle = solid.middle[wide]
        spots = [{normal: base, wide: middle - half}, {normal: base, wide: middle + half}]
        spots.append({normal: tip, wide: middle})
        u, v = (i for i in range(3) if i != flat)
        self.drawn(piece.id, solid, flat, [(s[u], s[v]) for s in spots], owners)

    def rib(self, piece: Piece) -> None:
        """A triangle in the corner between the piece below it and the piece before it."""
        solid = self.solids[piece.id]
        if not piece.on:
            raise DraftProblem([f"{piece.id}: a rib needs two other pieces before it"])
        one = self.solids[piece.on]
        names = list(self.solids)
        others = [
            self.solids[n]
            for n in reversed(names[: names.index(piece.id)])
            if n != one.piece.id
            and self.solids[n].piece.shape == "block"
            and n in {one.piece.on, *(p.id for p in self.children(one.piece))}
        ]
        normal, sign = AXIS_OF.get(piece.side, 2), sign_of(piece.side)
        if not others or one.piece.shape != "block":
            raise DraftProblem([f"{piece.id}: a rib needs two blocks that meet in a corner"])
        other = others[0]
        # The free side of the other piece with the most room for the rib on the first one.
        best: tuple[float, int, float] | None = None
        for axis in (i for i in range(3) if i != normal):
            for way in (1.0, -1.0):
                free = self.value(one.edge(axis, way) - other.edge(axis, way)) * way
                if free > (best[0] if best else 2.0):
                    best = (free, axis, way)
        if best is None:
            raise DraftProblem([f"{piece.id}: there is no free corner for a rib"])
        room, axis, way = best
        reach = self.value(other.size[normal])
        low = self.slider(f"{piece.id}_height", f"{words_of(piece.id)} height", round(room * 0.7))
        out = self.slider(f"{piece.id}_length", f"{words_of(piece.id)} length", round(reach * 0.7))
        thick = max(3.0, min(piece.width, piece.depth, piece.height, 8.0))
        thickness = self.slider(f"{piece.id}_thickness", f"{words_of(piece.id)} thickness", thick)
        along = 3 - normal - axis
        offset = Lin()
        if piece.place.removesuffix("_edge") in ENDS[along]:
            way_out = sign_of(piece.place.removesuffix("_edge"))
            offset = (other.size[along] - thickness) * (0.5 * way_out)
        offsets = [offset]
        if piece.count == 2:
            edge = (other.size[along] - thickness) * 0.5
            offsets = [edge * -1.0, edge]
        solid.step = None
        for index, place in enumerate(offsets):
            self.add(
                {
                    "type": "rib",
                    "id": piece.id if not index else f"{piece.id}_{index + 1}",
                    "between": [
                        f"{one.piece.id}.{ENDS[normal][sign > 0]}",
                        f"{other.piece.id}.{ENDS[axis][way > 0]}",
                    ],
                    "legs": [low.formula(), out.formula()],
                    "thickness": thickness.formula(),
                    "offset": place.formula(),
                },
                *self.family(solid),
            )

    # ------------------------------------------------------------------ hollow pieces

    def hollow(self, piece: Piece) -> None:
        solid = self.solids[piece.id]
        sides = {"open_top": ["top"], "open_bottom": ["bottom"], "open_both": ["top", "bottom"]}
        self.add(
            {
                "type": "hollow",
                "id": "inside" if "inside" not in self.pieces else "hollow_inside",
                "wall": lin(solid.wall or 2.5).formula(),
                "open": [f"{piece.id}.{side}" for side in sides[piece.inside]],
            },
            solid,
        )

    def bore(self, piece: Piece) -> None:
        """Cut the inside of a piece free, also where other pieces reach into it or cover it."""
        solid = self.solids[piece.id]
        axis = along_of(piece)
        wall = lin(solid.wall or 2.5)
        low, high = solid.edge(axis, -1), solid.edge(axis, 1)
        if piece.inside == "open_bottom":
            high = high - wall
        if piece.inside == "open_top":
            low = low + wall
        for child in self.children(piece):
            if self.narrows(piece, child):
                # The narrow end keeps a ring as thick as the wall, which carries the next piece.
                if child.side == "top":
                    high = high - wall
                else:
                    low = low + wall
            elif self.covers(piece, child) and child.inside == "solid":
                other = self.solids[child.id]
                if child.side == "top":
                    high = other.edge(axis, 1)
                else:
                    low = other.edge(axis, -1)
        through = piece.inside == "open_both" and not piece.keeps_floor
        if through and piece.on and piece.side in {"top", "bottom"}:
            # A tube that is open at both ends goes on through what it stands on.
            parent = self.solids[piece.on]
            if self.narrows(parent.piece, piece):
                ring = lin(parent.wall or 2.5)
                low = low - ring if piece.side == "top" else low
                high = high if piece.side == "top" else high + ring
            if parent.piece.inside == "solid" and parent.piece.shape != "cone":
                if piece.side == "top":
                    low = parent.edge(axis, -1)
                else:
                    high = parent.edge(axis, 1)
        owners = self.family(solid)
        name = f"{piece.id[:18]}_inside"
        if piece.shape == "cone":
            bottom, top = solid.size[0] * 0.5 - wall, lin(solid.room[2] or 0.0) * 0.5 - wall
            self.cone(name, solid, bottom, top, low, high, owners, "cut")
            return
        across = [i for i in range(3) if i != axis]
        room = [lin(solid.room[i] or 0.0) for i in across]
        middle = list(solid.middle)
        middle[axis] = (low + high) * 0.5
        size = [Lin(), Lin(), Lin()]
        size[axis] = high - low
        size[across[0]], size[across[1]] = room
        if piece.shape in {"round", "hexagon"}:
            size[across[1]] = room[0]
        self.cutter(name, piece.shape != "block", size, middle, axis, owners)

    def cutter(
        self, name: str, round_: bool, size: list[Lin], middle: list[Lin], axis: int,
        owners: list[Solid],
    ) -> None:  # fmt: skip
        """A body that takes material away."""
        at = [middle[0].formula(), middle[1].formula(), (middle[2] - size[2] * 0.5).formula()]
        shape: dict[str, Any] = {"type": "block", "id": name, "size": [s.formula() for s in size]}
        if round_:
            across = next(i for i in range(3) if i != axis)
            shape = {
                "type": "cylinder",
                "id": name,
                "diameter": size[across].formula(),
                "length": size[axis].formula(),
                "axis": "xyz"[axis],
            }
        self.add(shape | {"at": at, "operation": "cut"}, *owners)

    # ------------------------------------------------------------------ cuts

    def cut(self, cut: Cut) -> None:
        solid = self.solids[cut.into]
        widths = list(dict.fromkeys(cut.widths))
        label = words_of(cut.id)
        if cut.kind == "screw_hole":
            size = screw_for(cut.widths[0])
            width = self.sliders.add(f"{cut.id}_diameter", f"{label} diameter", CLEARANCE[size][1])
            self.openings(cut, solid, [width] * self.count(cut), size)
            return
        sizes: list[Lin] = []
        by_value: dict[float, Lin] = {}
        for value in widths:
            more = f"_{_digits(value)}" if len(widths) > 1 else ""
            word = "diameter" if cut.kind == "round_hole" else "width"
            title = f"{label} {word}" + (f" {value:g}" if more else "")
            size = self.slider(f"{cut.id[:20]}{more}_{word}", title, value)
            by_value[value] = size
        if cut.for_thing:
            play = self.sliders.add(f"{cut.id[:30]}_play", f"{label}: play", PLAY)
            by_value = {value: size + play for value, size in by_value.items()}
        number = self.count(cut)
        each = cut.widths if len(cut.widths) == number else [cut.widths[0]] * number
        sizes = [by_value[value] for value in each]
        self.openings(cut, solid, sizes, None)

    @staticmethod
    def count(cut: Cut) -> int:
        return max(cut.count, len(cut.widths))

    def depth(self, cut: Cut, solid: Solid, normal: int) -> Lin | None:
        """None for all the way through."""
        thick = solid.size[normal]
        if cut.kind == "groove":
            usual = min(cut.widths[0] * 0.5, self.value(thick) * 0.4)
            value = cut.depth or round(usual, 1)
            if value >= 0.95 * self.value(thick):
                value = round(0.5 * self.value(thick), 1)
            return self.slider(f"{cut.id}_depth", f"{words_of(cut.id)} depth", value)
        if solid.wall is not None and normal != along_of(solid.piece):
            deep = solid.wall + 1.0
            return deep if cut.depth is None or cut.depth <= self.value(deep) + 2 else None
        if cut.depth is None or cut.depth >= 0.98 * self.value(thick):
            return None
        return self.slider(f"{cut.id}_depth", f"{words_of(cut.id)} depth", cut.depth)

    def openings(self, cut: Cut, solid: Solid, sizes: list[Lin], screw: str | None) -> None:
        normal, sign = AXIS_OF[cut.side], sign_of(cut.side)
        a, b = [i for i in range(3) if i != normal]
        piece = solid.piece
        flat = is_flat(piece, cut.side)
        depth = self.depth(cut, solid, normal)
        long_hole = cut.kind in {"slot", "rectangle", "groove"}
        to_edge = cut.kind == "groove" or cut.open_at != "none"
        long_axis = slot_axis(piece, cut) if long_hole else a
        length = self.length(cut, solid, long_axis, sizes[0]) if long_hole else None
        if cut.arrange == "circle" and self.count(cut) > 2 and not flat and piece.shape != "wedge":
            self.around_the_side(cut, solid, sizes[0], depth, long_axis, length)
            return
        spots = self.spots(cut, solid, sizes, a, b, long_axis, length)
        owners = self.family(solid)
        if (to_edge and long_hole) or not flat or cut.kind == "groove":
            # A body that is taken away, because the opening reaches over the edge of its face.
            row: dict[str, Any] | None = None
            if len(spots) > MOST_BODIES and cut.arrange == "row" and len(set(sizes)) == 1:
                # One slot and a pattern, because a recipe has no room for so many features.
                moves = [spots[1][i] - spots[0][i] for i in (0, 1)]
                axis, step = (a, moves[0]) if abs(self.value(moves[0])) > 1e-6 else (b, moves[1])
                row = {"type": "linear_pattern", "id": f"{cut.id[:28]}_row", "of": [cut.id],
                       "axis": "xyz"[axis], "count": len(spots),
                       "spacing": step.formula()}  # fmt: skip
                spots, sizes = spots[:1], sizes[:1]
            for index, ((u, v), width) in enumerate(zip(spots, sizes, strict=True)):
                size = [Lin(), Lin(), Lin()]
                size[normal] = depth or solid.size[normal]
                middle = list(solid.middle)
                start = solid.edge(normal, sign)
                middle[normal] = start - size[normal] * (0.5 * sign)
                middle[a], middle[b] = middle[a] + u, middle[b] + v
                size[long_axis] = length or width
                size[3 - normal - long_axis] = width
                name = cut.id if len(spots) == 1 else f"{cut.id[:28]}_{index + 1}"
                self.cutter(name, not long_hole, size, middle, normal, owners)
            if row:
                self.add(row, *owners)
            return
        if cut.hexagonal:
            for index, ((u, v), width) in enumerate(zip(spots, sizes, strict=True)):
                size, middle = [width, width, width], list(solid.middle)
                size[b] = width * HEX_CORNERS
                size[normal] = depth or solid.size[normal]
                middle[normal] = solid.edge(normal, sign) - size[normal] * (0.5 * sign)
                middle[a], middle[b] = middle[a] + u, middle[b] + v
                body = Solid(piece, size, middle)
                name = cut.id if len(spots) == 1 else f"{cut.id[:28]}_{index + 1}"
                self.drawn(name, body, normal, _hexagon(body, normal), owners, "cut")
            return
        on = f"{piece.id}.{self.face_name(piece, cut.side)}"
        if depth is None and self.ends_here(cut, solid, normal, sign):
            depth = solid.size[normal]
        deep = "through" if depth is None else depth.formula()
        groups: dict[str, tuple[Lin, list[list[float | str]]]] = {}
        for (u, v), width in zip(spots, sizes, strict=True):
            key = str(width.formula())
            groups.setdefault(key, (width, []))[1].append([u.formula(), v.formula()])
        for index, (width, at) in enumerate(groups.values()):
            name = cut.id if len(groups) == 1 else f"{cut.id[:28]}_{index + 1}"
            feature: dict[str, Any] = {"id": name, "on": on, "at": at, "depth": deep}
            if cut.kind == "slot" and length is not None:
                turned = 90 if long_axis == b else 0
                feature |= {"type": "slot", "length": length.formula(), "width": width.formula()}
                feature["angle"] = turned
            elif cut.kind == "rectangle" and length is not None:
                sides = [length, width] if long_axis == a else [width, length]
                feature |= {"type": "pocket", "size": [s.formula() for s in sides]}
            else:
                feature |= {"type": "hole", "diameter": width.formula()}
                if screw:
                    feature["for_screw"] = screw
            self.add(feature, *owners)

    def around_the_side(
        self, cut: Cut, solid: Solid, width: Lin, depth: Lin | None, long_axis: int,
        length: Lin | None,
    ) -> None:  # fmt: skip
        """Holes all around a tube or a disc: one in its side, and copies around its axis."""
        normal, sign = AXIS_OF[cut.side], sign_of(cut.side)
        size = [width, width, width]
        if length is not None:
            size[long_axis] = length
        size[normal] = depth or solid.size[normal] * 0.5
        middle = list(solid.middle)
        middle[normal] = solid.edge(normal, sign) - size[normal] * (0.5 * sign)
        owners = self.family(solid)
        self.cutter(cut.id, length is None, size, middle, normal, owners)
        step = self.turned(f"{cut.id[:28]}_circle", solid, self.count(cut))
        self.add(step | {"of": [cut.id]}, *owners)

    def ends_here(self, cut: Cut, solid: Solid, normal: int, sign: float) -> bool:
        """Whether a hole ends with its own piece, because another one lies behind it. The holes of
        an upper shelf don't go through the floor. A single hole in the middle goes on through what
        touches its piece, and so does a screw."""
        if cut.goes_on == "all":
            return False
        behind = [
            other for other in self.solids.values()
            if other is not solid and other.piece.shape != "rib" and self.is_behind(solid, other,
                                                                                   normal, sign)
        ]  # fmt: skip
        if not behind or (cut.goes_on == "pair" and any(self.twins(solid, o) for o in behind)):
            return False
        end = self.value(solid.edge(normal, -sign)) * sign
        touching = any(self.value(one.edge(normal, sign)) * sign > end - 0.5 for one in behind)
        alone = self.count(cut) == 1 and cut.from_edge is None
        return not (touching and (cut.goes_on or alone or cut.kind == "screw_hole"))

    def twins(self, solid: Solid, other: Solid) -> bool:
        """Two pieces of the same size, such as the arms of a fork."""
        pairs = zip(solid.size, other.size, strict=True)
        return all(abs(self.value(one) - self.value(two)) < 0.6 for one, two in pairs)

    def is_behind(self, solid: Solid, other: Solid, normal: int, sign: float) -> bool:
        far = self.value(other.edge(normal, -sign)) * sign
        if far > self.value(solid.edge(normal, -sign)) * sign - 0.01:
            return False
        for axis in (i for i in range(3) if i != normal):
            one = other
            if other.step is not None and other.piece.on:
                one = self.solids[other.piece.on]  # its copies can be anywhere on the piece below
            low = max(self.value(s.edge(axis, -1)) for s in (solid, one))
            high = min(self.value(s.edge(axis, 1)) for s in (solid, one))
            if high - low < 0.5:
                return False
        return True

    def length(self, cut: Cut, solid: Solid, axis: int, width: Lin) -> Lin:
        """How long a slot is, along the given axis."""
        full = solid.size[axis]
        room, wide = self.value(full), self.value(width)
        if cut.kind == "groove" or (cut.length or 0) >= 0.98 * room:
            return full
        if cut.length:
            value = cut.length
        elif cut.kind == "rectangle":
            value = wide if cut.open_at == "none" else min(0.6 * room, max(wide, 10))
        elif cut.open_at != "none":
            value = min(0.6 * room, max(1.5 * wide, 8))
            across = {"left": "right", "right": "left", "front": "back", "back": "front"}
            others = [c for c in self.plan.cuts if c is not cut and c.into == cut.into]
            if any(c.open_at == across.get(cut.open_at) for c in others):
                value = min(value, 0.35 * room)  # two notches do not meet in the middle
        else:
            value = max(min(0.6 * room, 6 * wide), 1.5 * wide)
        if cut.kind == "rectangle" and abs(value - cut.widths[0]) < 1e-6:
            return width  # a square stays a square
        if cut.kind == "slot" and cut.open_at == "none" and value < wide + 0.5:
            value = wide + 0.5
        return self.slider(f"{cut.id}_length", f"{words_of(cut.id)} length", round(value, 2))

    def face_name(self, piece: Piece, side: str) -> str:
        if piece.shape in {"hexagon", "point"} or piece.has_round_ends:
            return "end" if sign_of(side) > 0 else "start"
        if piece.shape == "cone":
            return "edge_3" if side == "top" else "edge_1"
        if piece.shape == "wedge":
            return {"bottom": "edge_1", "back": "edge_2", "left": "start", "right": "end"}[side]
        return side

    # ------------------------------------------------------------------ places of cuts

    def spots(
        self, cut: Cut, solid: Solid, sizes: list[Lin], a: int, b: int, long_axis: int,
        length: Lin | None,
    ) -> list[tuple[Lin, Lin]]:  # fmt: skip
        """Places from the middle of the side, along its two directions."""
        number = len(sizes)
        piece = solid.piece
        where: list[dict[int, Lin]] = [{a: Lin(), b: Lin()} for _ in range(number)]
        if cut.open_at != "none" and length is not None and cut.kind != "groove":
            sign = sign_of(cut.open_at)
            for spot in where:
                spot[long_axis] = (solid.size[long_axis] - length) * (0.5 * sign)
        arrange = cut.arrange
        face_round = piece.shape in {"round", "cone", "hexagon"} and is_flat(piece, cut.side)
        if number == 1:
            if cut.at_end and cut.from_edge:
                axis, sign = AXIS_OF[cut.at_end], sign_of(cut.at_end)
                name = f"{words_of(cut.id)}: distance to the end"
                edge = self.slider(f"{cut.id}_edge", name, cut.from_edge)
                where[0][axis] = (solid.size[axis] * 0.5 - edge) * sign
                return [(where[0][a], where[0][b])]
            shift = self.free.single(self, cut, solid, sizes[0], a, b)
            if shift:
                axis, place = shift
                where[0][axis] = place
            return [(where[0][a], where[0][b])]
        if arrange == "corners" and face_round:
            arrange = "circle"
        if arrange == "grid" or (arrange == "circle" and number > 12 and not cut.spacing):
            return self.grid(cut, solid, sizes, a, b, face_round)
        if arrange == "corners" and number >= 4:
            across = [self.edge_pair(cut, solid, sizes[0], axis) for axis in (a, b)]
            found = [(across[0] * i, across[1] * j) for j in (-1, 1) for i in (-1, 1)]
            if number > 4:
                # Six holes: the rest sits in the middle of the longer sides.
                flat = self.value(across[0]) >= self.value(across[1])
                rest = [(Lin(), across[1] * j) if flat else (across[0] * j, Lin()) for j in (-1, 1)]
                found += rest
            if number > 6:
                return self.grid(cut, solid, sizes, a, b, face_round)
            return found[:number]
        if arrange == "circle":
            return self.circle(cut, solid, sizes, a, b, square=cut.arrange == "corners")
        if arrange == "two_sides" and number == 2:
            axis = two_sides_axis(self.plan, piece, cut)
            if cut.kind in {"slot", "rectangle"} and axis == long_axis and cut.open_at == "none":
                half = self.edge_pair(cut, solid, length or sizes[0], axis)
            else:
                half = self.edge_pair(cut, solid, sizes[0], axis)
            other = b if axis == a else a
            shift = self.free.sideways(self, cut, solid, sizes[0], axis, half)
            for spot, sign in zip(where, (-1, 1), strict=True):
                spot[axis] = half * sign
                if shift is not None:
                    spot[other] = shift
            return [(spot[a], spot[b]) for spot in where]
        axis = row_axis(piece, cut.side, cut)
        pitch = self.pitch(cut, solid, sizes, axis)
        for index, spot in enumerate(where):
            spot[axis] = pitch * (index - (number - 1) / 2)
        return [(spot[a], spot[b]) for spot in where]

    def pitch(self, cut: Cut, solid: Solid, sizes: list[Lin], axis: int) -> Lin:
        room = self.value(solid.size[axis])
        least = pitch_of(cut, [self.value(size) for size in sizes])
        number = len(sizes)
        if cut.spacing:
            return self.slider(
                f"{cut.id}_spacing",
                f"Distance between the centers of the {words_of(cut.id).lower()}",
                max(cut.spacing, 0.01),
            )
        if cut.arrange == "two_sides" or cut.kind == "screw_hole":
            edge = self.edge(cut, solid, sizes[0], axis)
            return (solid.size[axis] - edge * 2) * (1 / (number - 1))
        if room / number >= least:
            return solid.size[axis] * (1 / number)
        return self.slider(
            f"{cut.id}_spacing", f"Distance between the centers of the {words_of(cut.id).lower()}",
            round(least, 2),
        )  # fmt: skip

    def edge(self, cut: Cut, solid: Solid, width: Lin, axis: int) -> Lin:
        """Distance from the centre of a hole to the edge of its piece."""
        value = cut.from_edge or self.free.edge(self, cut, solid, self.value(width), axis)
        name = f"{cut.id}_edge"
        known = ("edge " + cut.id, round(value, 2))
        if known not in self.shared:
            self.shared[known] = self.slider(
                name, f"{words_of(cut.id)}: distance to the edge", round(value, 2)
            )
        return self.shared[known]

    def edge_pair(self, cut: Cut, solid: Solid, width: Lin, axis: int) -> Lin:
        """Half the distance between two holes that sit at opposite edges."""
        if cut.spacing:
            key = ("spacing " + cut.id, cut.spacing)
            if key not in self.shared:
                label = f"Distance between the {words_of(cut.id).lower()}"
                self.shared[key] = self.slider(f"{cut.id}_spacing", label, cut.spacing)
            return self.shared[key] * 0.5
        return solid.size[axis] * 0.5 - self.edge(cut, solid, width, axis)

    def circle(
        self, cut: Cut, solid: Solid, sizes: list[Lin], a: int, b: int, *, square: bool = False
    ) -> list[tuple[Lin, Lin]]:
        """`square`: the spacing is the side of a square, and its corners lie on the circle."""
        number = len(sizes)
        if square and cut.spacing and number == 4:
            label = f"Distance between the {words_of(cut.id).lower()}"
            side = self.slider(f"{cut.id}_spacing", label, cut.spacing)
            return [(side * (0.5 * i), side * (0.5 * j)) for j in (-1, 1) for i in (-1, 1)]
        label = f"Circle of the {words_of(cut.id).lower()}"
        value = cut.spacing or self.free.circle(self, cut, solid, self.value(sizes[0]), a, b)
        across = self.slider(f"{cut.id}_circle", label, round(value, 2))
        turn = math.pi / 4 if number == 4 else math.pi / 2
        found = []
        for index in range(number):
            angle = turn + 2 * math.pi * index / number
            u, v = round(0.5 * math.cos(angle), 6), round(0.5 * math.sin(angle), 6)
            found.append((across * u, across * v))
        return found

    def grid(
        self, cut: Cut, solid: Solid, sizes: list[Lin], a: int, b: int, round_: bool
    ) -> list[tuple[Lin, Lin]]:
        """Many holes: rows and columns, or rings on a round face."""
        number = len(sizes)
        width = self.value(sizes[0])
        label = f"Distance between the {words_of(cut.id).lower()}"
        rooms = (self.value(solid.size[a]), self.value(solid.size[b]))
        if round_:
            shares = ring_spots(number)
            far = max(math.hypot(*share) for share in shares) or 1
            value = cut.spacing or (min(rooms) / 2 - width / 2 - max(2.0, 0.06 * rooms[0])) / far
            value = min(value, (min(rooms) / 2 - width / 2 - 1.5) / far)
            pitch = self.slider(f"{cut.id}_spacing", label, math.floor(value * 10) / 10)
            return [(pitch * round(u, 6), pitch * round(v, 6)) for u, v in shares[:number]]
        columns, rows = _shape(number, rooms[0], rooms[1])
        found: list[tuple[Lin, Lin]] = []
        if cut.spacing:
            pitch = self.slider(f"{cut.id}_spacing", label, cut.spacing)
            across = (pitch, pitch)
        else:
            across = (solid.size[a] * (1 / columns), solid.size[b] * (1 / rows))
        for j in range(rows):
            for i in range(columns):
                place = across[0] * (i - (columns - 1) / 2), across[1] * (j - (rows - 1) / 2)
                found.append(place)
        return found[:number]

    # ------------------------------------------------------------------ faces

    def faces(self) -> tuple[list[str], list[str]]:
        """Where the part is held, and where its load sits."""
        screws = [cut for cut in self.plan.cuts if cut.kind == "screw_hole"]
        fixing = re.compile(r"mount|screw|fix|wall")
        screws = screws or [
            cut for cut in self.plan.cuts if cut.kind == "round_hole" and fixing.search(cut.id)
        ]
        solids = list(self.solids.values())
        if screws:
            held = self.solids[screws[0].into]
            axis = AXIS_OF[screws[0].side]
            side = (
                "back"
                if axis == 1
                else "bottom"
                if axis == 2
                else ("right" if screws[0].side == "left" else "left")
            )
        else:
            held = min(solids, key=lambda s: self.value(s.edge(2, -1)) if s.ids else 1e9)
            side = "bottom"
        if not is_flat(held.piece, side):
            side = "bottom"
        fixed = [f"{held.piece.id}.{self.face_name(held.piece, side)}"]
        axis = AXIS_OF[side]
        others = [
            s for s in solids
            if s is not held and s.piece.shape in {"block", "round"} and not s.piece.count > 1
            and is_flat(s.piece, "top")
        ]  # fmt: skip
        if not others:
            if side == "bottom" and is_flat(held.piece, "top"):
                return fixed, [f"{held.piece.id}.{self.face_name(held.piece, 'top')}"]
            return fixed, [f"{held.piece.id}.{'front' if axis == 1 else 'top'}"]
        start = self.value(held.middle[axis])
        flat = [s for s in others if self.value(s.size[2]) < 2 * self.value(s.size[axis])]
        far = max(flat or others, key=lambda s: abs(self.value(s.middle[axis]) - start))
        return fixed, [f"{far.piece.id}.top"]


def _digits(value: float) -> str:
    return f"{value:g}".replace(".", "_")


def _grid(count: int, parent: Solid, a: int, b: int, maker: _Maker) -> tuple[int, int]:
    return _shape(count, maker.value(parent.size[a]), maker.value(parent.size[b]))


def _shape(count: int, wide: float, deep: float) -> tuple[int, int]:
    """Columns and rows for so many things on a rectangle."""
    best = (count, 1)
    score = math.inf
    for rows in range(1, count + 1):
        columns = -(-count // rows)
        empty = columns * rows - count
        off = abs(math.log((wide / columns) / (deep / rows))) + 0.7 * empty
        if off < score:
            best, score = (columns, rows), off
    return best


HEX_CORNERS = 1.1547
"""Across the corners of a hexagon, for 1 across its flats"""


def _hexagon(solid: Solid, axis: int) -> list[tuple[Lin, Lin]]:
    """Six corners. The flats look along the first of the two directions across the axis."""
    a, b = [i for i in range(3) if i != axis]
    half = solid.size[a] * 0.5
    side = solid.size[b] * 0.25
    u, v = solid.middle[a], solid.middle[b]
    return [
        (u + half, v - side), (u + half, v + side), (u, v + side * 2),
        (u - half, v + side), (u - half, v - side), (u, v - side * 2),
    ]  # fmt: skip


__all__ = ["HEAD", "Compiled", "Solid", "compile_plan"]
