"""Makes the pieces of a plan fit together before they get their sliders.

A row of holes that is longer than its plate, a hole that is wider than its block: the piece becomes
larger, when the user has not named its size. What the user has named is never changed.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterator
from itertools import pairwise
from typing import TYPE_CHECKING, Any

from part_whisper.ai import said
from part_whisper.ai.draft import DraftProblem
from part_whisper.ai.fastening import hole_for
from part_whisper.ai.finish import CLEARANCE
from part_whisper.ai.linear import Lin
from part_whisper.ai.place import HEAD
from part_whisper.ai.plan import Cut, Piece, Plan
from part_whisper.recipe.formula import evaluate

if TYPE_CHECKING:
    from part_whisper.ai.pieces import Solid, _Maker

PLAY = 0.4
"""Room between two things that go into each other, for both sides together"""
LEAST_EDGE = 2.0
"""Material between a hole and the edge of its piece"""
MOST = 2000.0
AXIS_OF = {"left": 0, "right": 0, "front": 1, "back": 1, "top": 2, "bottom": 2, "inside": 2}
FIELDS = ("width", "depth", "height")


def sign_of(side: str) -> float:
    return 1.0 if side in {"right", "back", "top", "inside"} else -1.0


def dims(piece: Piece) -> list[float]:
    return [piece.width, piece.depth, piece.height]


def set_dim(piece: Piece, axis: int, value: float) -> None:
    setattr(piece, FIELDS[axis], min(value, MOST))


def along_of(piece: Piece) -> int:
    """The axis along which a round piece or a hexagon is long. Hollow blocks open upward."""
    if piece.shape not in {"round", "hexagon"}:
        return 2
    w, d, h = dims(piece)
    even = [abs(d - h), abs(w - h), abs(w - d)]
    if max(even) < 1e-6 and piece.on:
        return AXIS_OF.get(piece.side, 2)
    return min((2, 1, 0), key=lambda axis: even[axis])


def is_flat(piece: Piece, side: str) -> bool:
    """Whether this side is one flat face, as the piece itself makes it."""
    axis = AXIS_OF.get(side, 2)
    if piece.shape == "block":
        return True
    if piece.shape in {"round", "hexagon"}:
        return axis == along_of(piece)
    if piece.shape == "cone":
        return axis == 2
    if piece.shape == "wedge":
        return side in {"bottom", "back", "left", "right"}
    if piece.shape == "point":
        return axis == thin_axis(piece)
    return False


def thin_axis(piece: Piece) -> int:
    normal = AXIS_OF.get(piece.side, 2) if piece.on else 2
    return min((i for i in range(3) if i != normal), key=lambda i: dims(piece)[i])


def screw_for(width: float) -> str:
    """ "4" and "4.5" both mean a hole for M4."""
    return min(
        CLEARANCE,
        key=lambda size: min(abs(width - float(size[1:])), abs(width - CLEARANCE[size][1])),
    )


def head_room(cut: Cut, width: float) -> float:
    """The circle around a hole that must stay free."""
    if cut.kind == "screw_hole":
        return HEAD[screw_for(width)] + 1.5
    return width + 2 * LEAST_EDGE


# --------------------------------------------------------------------------- directions


def face_axes(side: str) -> tuple[int, int]:
    normal = AXIS_OF.get(side, 2)
    a, b = (i for i in range(3) if i != normal)
    return a, b


def slot_axis(piece: Piece, cut: Cut) -> int:
    """The direction in which a slot is long."""
    a, b = face_axes(cut.side)
    if cut.open_at != "none" and AXIS_OF[cut.open_at] in (a, b) and cut.kind != "groove":
        return AXIS_OF[cut.open_at]
    sizes = dims(piece)
    width, length = cut.widths[0], cut.length or 0
    fitting = [i for i in (a, b) if sizes[3 - AXIS_OF[cut.side] - i] > width * 1.05]
    if cut.kind == "groove" or not length:
        if len(fitting) == 1:
            return fitting[0]
    else:
        fitting = [i for i in fitting if sizes[i] >= length * 0.98]
        if len(fitting) == 1:
            return fitting[0]
    if cut.open_at != "none" and AXIS_OF[cut.open_at] in (a, b):
        return AXIS_OF[cut.open_at]
    longer = a if sizes[a] >= sizes[b] else b
    several = max(cut.count, len(cut.widths)) > 1
    if several and cut.arrange == "two_sides":
        return b if sizes[b] >= (length or 2 * width) else a
    return (b if longer == a else a) if several else longer


def row_axis(piece: Piece, side: str, what: Piece | Cut) -> int:
    """The direction in which several equal things stand side by side."""
    a, b = face_axes(side)
    sizes = dims(piece)
    if isinstance(what, Cut):
        if what.kind in {"slot", "rectangle", "groove"} and (
            what.open_at != "none" or what.kind != "rectangle" or what.length
        ):
            return a + b - slot_axis(piece, what)
        number, each = max(what.count, len(what.widths)), [max(what.widths)] * 3
    else:
        number, each = what.count, dims(what)
        for axis, other in ((a, b), (b, a)):
            if each[axis] >= 0.8 * sizes[axis] and each[other] < 0.5 * sizes[other]:
                return other
    _ = number, each
    return a if sizes[a] >= 0.99 * sizes[b] else b


def two_sides_axis(plan: Plan, piece: Piece, what: Piece | Cut) -> int:
    """Left and right, or one above the other where a narrow piece has no room at the sides."""
    a, b = face_axes(what.side)
    sizes = dims(piece)
    if isinstance(what, Piece):
        each = dims(what)
        for axis, other in ((a, b), (b, a)):
            if each[axis] >= 0.8 * sizes[axis] and each[other] < 0.5 * sizes[other]:
                return other
        return a
    needed = {axis: room_for_two(plan, piece, what, axis) for axis in (a, b)}
    return b if sizes[a] < needed[a] and sizes[b] >= needed[b] else a


def room_for_two(plan: Plan, piece: Piece, cut: Cut, axis: int) -> float:
    """How long the piece must be for two holes at the sides of what stands between them."""
    blocks = [dims(p)[axis] for p in on_same_side(plan, piece, cut) if p.count == 1]
    between = max((size for size in blocks if size < 0.9 * dims(piece)[axis]), default=0.0)
    return between + 2 * head_room(cut, cut.widths[0]) + (2 if between else 4)


def on_same_side(plan: Plan, piece: Piece, cut: Cut) -> list[Piece]:
    return [p for p in plan.pieces if p.on == piece.id and p.side == cut.side]


def pitch_of(cut: Cut, widths: list[float]) -> float:
    """The smallest good distance from one opening to the next one."""
    wide = max(widths)
    pairs = [(one + two) / 2 for one, two in pairwise(widths)]
    if cut.kind == "screw_hole":
        return HEAD[screw_for(wide)] + 2
    return max(pairs, default=wide) + min(max(2.0, 0.4 * wide), 6.0)


def ring_spots(count: int) -> list[tuple[float, float]]:
    """A middle one and rings of 6, 12, 18 around it, as shares of the distance between two."""
    found = [(0.0, 0.0)]
    ring = 0
    while len(found) < count:
        ring += 1
        for index in range(6 * ring):
            angle = 2 * math.pi * index / (6 * ring)
            found.append((ring * math.cos(angle), ring * math.sin(angle)))
    return found


# --------------------------------------------------------------------------- making room


_ON_CIRCLE = re.compile(
    r"\bcircle\b|\bp\.?c\.?d\b|\w*lochkreis\w*|\bteilkreis\w*|מעגל", re.IGNORECASE
)
_OF_A_PIECE = re.compile(
    r"(?:high|tall|hohe[nrsm]?)\s+(?:[a-z]+\s+)?(?:lip|edge|rim|wall|border|ledge|post|rod|back|front|side"
    r"|arm|hook|kante|rand|wand)\b",
    re.IGNORECASE,
)
""" "A 10 mm high edge" is the height of the edge alone"""


_PIECE_BEFORE = re.compile(
    r"(?<!^)(?<!^a )(?<!^an )\b(?:posts?|rods?|poles?|wall|back|arms?|columns?|standoffs?|pegs?"
    r"|pins?|studs?|feet|legs|stangen?|wand|stiften?|stift|zapfen|füßen?|beinen?)\b[^.]{0,20}"
    r"\d ?(?:mm|cm) (?:high|tall|hoch)\b",
    re.IGNORECASE,
)
""" "On it a post, 80 mm high" is the height of the post"""


def is_height_of_a_piece(text: str) -> bool:
    return bool(_OF_A_PIECE.search(text) or _PIECE_BEFORE.search(text))


class _Room:
    def __init__(self, plan: Plan, text: str) -> None:
        self.plan = plan
        self.text = text
        self.pieces = {piece.id: piece for piece in plan.pieces}

    def named(self, value: float, needed_by: float | None = None) -> bool:
        """The user has named this size, and not only the size of the thing that needs room."""
        if not said.said_length(value, self.text):
            return False
        same = needed_by is not None and abs(value - needed_by) < 0.01
        return not (same and said.times_said(value, self.text) == 1)

    def family(self, piece: Piece, axis: int) -> Iterator[Piece]:
        """The piece and its neighbours that are just as wide, which stay so."""
        size = dims(piece)[axis]
        yield piece
        for other in self.plan.pieces:
            if other is piece or abs(dims(other)[axis] - size) > 1e-6:
                continue
            related = other.on == piece.id or piece.on == other.id
            upper = other if other.on == piece.id else piece
            if related and AXIS_OF.get(upper.side, 2) != axis and other.shape != "rib":
                yield other

    def grow(
        self, piece: Piece, axis: int, size: float, by: float | None, why: str, least: float = MOST
    ) -> None:
        """Make the piece so large along the axis, or say why it can't be. A size that the user has
        named is enough when it has `least`."""
        now = dims(piece)[axis]
        if now >= size - 1e-6:
            return
        inside = axis < 2 and piece.room[axis] is not None
        fixed = inside or piece.thing_inside or piece.goes_into
        if self.named(now, by) or (fixed and axis != along_of(piece)) or size > MOST:
            if now >= least - 1e-6:
                return
            needed = math.ceil(10 * min(size, least)) / 10
            raise DraftProblem(
                [f"{piece.id}: {why} need {needed:g} mm, but it is only {now:g} mm. "
                 "Use fewer or smaller ones, or put them on another piece"]
            )  # fmt: skip
        size = math.ceil(size)
        twin = self.square_twin(piece, axis)
        for other in list(self.family(piece, axis)):
            set_dim(other, axis, size)
            if other.shape in {"round", "hexagon", "cone"} and axis != along_of_before(other, axis):
                for across in range(3):
                    if across not in {axis, along_of_before(other, axis)}:
                        set_dim(other, across, size)
        if twin is not None and dims(piece)[twin] < size and not self.named(dims(piece)[twin]):
            self.grow(piece, twin, size, None, why)

    def shrink(self, piece: Piece, axis: int, needed: float) -> None:
        """A plate that is several times as long as its row of holes is a waste of material."""
        alone = len(self.plan.pieces) == 1 and len(self.plan.cuts) == 1
        # Slots in the bottom let water out, and have nothing to do with the size of the part.
        alone = alone and self.plan.cuts[0].side != "bottom" and piece.inside == "solid"
        now = dims(piece)[axis]
        if alone and piece.shape == "block" and now > 1.7 * needed and not self.named(now):
            set_dim(piece, axis, math.ceil(1.15 * needed))

    def square_twin(self, piece: Piece, axis: int) -> int | None:
        """The other side of a square plate, which grows with this one."""
        sizes = dims(piece)
        equal = [i for i in range(3) if i != axis and abs(sizes[i] - sizes[axis]) < 0.01]
        asked = re.search(r"\bsquared?\b|quadrat|מרובע|ריבוע", self.text, re.IGNORECASE)
        return equal[0] if asked and len(equal) == 1 and piece.shape == "block" else None

    # ------------------------------------------------------------------ one piece

    def settle(self, piece: Piece) -> None:
        """Round pieces are equally wide in two directions, and everything has its own numbers."""
        sizes = dims(piece)
        normal = AXIS_OF.get(piece.side, 2) if piece.on else 2
        if piece.shape in {"round", "hexagon"}:
            along = along_of(piece)
            if piece.on and normal != 2 and piece.side != "center" and along == 2:
                # "12 x 12 x 45 on the front": it sticks out, it does not stand in front.
                across, long = sizes[0], sizes[2]
                sizes = [across] * 3
                sizes[normal] = long
                along = normal
            others = [i for i in range(3) if i != along]
            wide = sizes[others[0]]
            if abs(sizes[others[1]] - wide) > 1e-6:
                wide = max(sizes[i] for i in others)
            for axis in others:
                sizes[axis] = wide
            for axis in range(3):
                set_dim(piece, axis, sizes[axis])
        if piece.shape == "cone":
            piece.depth = piece.width
            if piece.top_width is None or abs(piece.top_width - piece.width) < 0.1:
                raise DraftProblem(
                    [f"{piece.id}: a cone needs a top_width that is not its width. "
                     "For the same width everywhere use round"]
                )  # fmt: skip
        if piece.inside != "solid":
            self.walls(piece)
        elif piece.thing_inside:
            piece.thing_inside = None
        if piece.goes_into:
            across = [i for i in range(3) if i != along_of(piece)]
            even = abs(dims(piece)[across[0]] - dims(piece)[across[1]]) < 0.02 * piece.goes_into
            now = min(dims(piece)[i] for i in across)
            loose = 0.6 * piece.goes_into <= now < piece.goes_into - PLAY
            if even or piece.shape != "block":
                for axis in across:
                    set_dim(piece, axis, now if loose else max(piece.goes_into - PLAY, 0.5))
            else:
                piece.goes_into = None

    def end_of_cone(self, piece: Piece) -> None:
        """A tube at the end of a cone is as wide as this end, or the other way round."""
        parent = self.pieces.get(piece.on or "")
        if parent is None or parent.shape != "cone" or piece.shape != "round":
            return
        if piece.side not in {"top", "bottom"} or along_of(piece) != 2:
            return
        end = (parent.top_width or 0) if piece.side == "top" else parent.width
        if abs(end - piece.width) < 0.01 or not 0.5 < end / piece.width < 2:
            return
        if not self.named(end) or piece.thing_inside or self.named(piece.width):
            if piece.side == "top":
                parent.top_width = piece.width
            else:
                parent.width = parent.depth = piece.width
        else:
            piece.width = piece.depth = end

    def walls(self, piece: Piece) -> None:
        across = [i for i in range(3) if i != along_of(piece)]
        narrow = min(dims(piece)[i] for i in across)
        if piece.shape == "cone":
            narrow = min(narrow, piece.top_width or narrow)
        wall = piece.wall or 2.5
        if piece.thing_inside:
            thing = piece.thing_inside
            if not piece.wall and thing + 1 < narrow <= thing + 30:
                wall = round((narrow - thing - PLAY) / 2, 1)
            wall = min(max(wall, 1.0), 20.0)
            square = abs(dims(piece)[across[0]] - dims(piece)[across[1]]) < 0.01 * narrow
            wide = min(across, key=lambda i: dims(piece)[i])
            for axis in across:
                if piece.shape != "block" or square or axis == wide:
                    set_dim(piece, axis, thing + PLAY + 2 * wall)
        elif 2 * wall > 0.8 * narrow:
            wall = max(round(0.2 * narrow, 1), 0.4)
        piece.wall = wall
        if piece.inside != "open_both" and dims(piece)[along_of(piece)] < 2 * wall:
            self.grow(piece, along_of(piece), 2 * wall + 2, None, "its wall and its hollow")

    # ------------------------------------------------------------------ what stands on it

    def children(self, piece: Piece) -> None:
        parent = self.pieces.get(piece.on or "")
        if parent is None or piece.count == 1 or piece.shape == "rib" or piece.side == "center":
            return
        if piece.arrange == "middle":
            piece.arrange = "row"
        normal = AXIS_OF[piece.side]
        a = next(i for i in range(3) if i != normal)
        sizes = dims(piece)
        if (
            piece.arrange == "circle"
            and parent.inside == "open_both"
            and piece.side in {"top", "bottom"}
        ):
            # What stands on a ring needs a ring that is wider than itself.
            across = dims(piece)[0]
            if (parent.wall or 2.5) < across + 1 and not self.named(parent.wall or 2.5):
                parent.wall = across + 2
        if piece.spacing and piece.arrange == "circle":
            between = piece.spacing * math.sin(math.pi / piece.count)
            if between < dims(piece)[0] + 0.5 and not self.named(piece.spacing):
                piece.spacing = None
        if piece.arrange == "circle" or parent.shape in {"round", "cone"}:
            if piece.spacing and piece.spacing + sizes[a] > dims(parent)[a] + 0.01:
                piece.spacing = None
            return
        if piece.arrange in {"corners", "grid"} and piece.count < 4:
            piece.arrange = "row"
        if piece.arrange in {"corners", "grid"}:
            if piece.arrange == "corners":
                piece.count = 4
            return
        if piece.arrange == "two_sides":
            axis, number = two_sides_axis(self.plan, parent, piece), piece.count
        else:
            axis, number = row_axis(parent, piece.side, piece), piece.count
        if piece.spacing and piece.spacing < sizes[axis] + 0.5:
            piece.spacing = None
        gap = min(max(1.5, 0.15 * sizes[axis]), 8.0)
        needed = number * sizes[axis] + (number - 1) * gap
        if piece.spacing:
            needed = (number - 1) * piece.spacing + sizes[axis]
            if needed > dims(parent)[axis] and not self.named(piece.spacing):
                piece.spacing = None
                needed = number * sizes[axis] + (number - 1) * gap
        self.grow(parent, axis, needed, None, f"the {number} {piece.id}")

    # ------------------------------------------------------------------ what is cut out

    def cut(self, cut: Cut) -> None:
        piece = self.pieces[cut.into]
        normal = AXIS_OF[cut.side]
        a, b = face_axes(cut.side)
        if cut.count > len(cut.widths) > 1:
            cut.widths = (cut.widths * (cut.count // len(cut.widths) + 1))[: cut.count]
        if len(cut.widths) > max(cut.count, 1):
            if len(set(cut.widths)) == 1 or cut.kind == "screw_hole":
                cut.widths = cut.widths[: cut.count]
            elif cut.kind in {"rectangle", "slot"} and cut.count == 1 and len(cut.widths) == 2:
                # "40 x 20" as one rectangle
                cut.length = cut.length or max(cut.widths)
                cut.widths = [min(cut.widths)]
            else:
                cut.count = len(cut.widths)
        number = max(cut.count, len(cut.widths))
        if number > 1 and cut.arrange == "middle":
            cut.arrange = "row"
        if cut.arrange == "two_sides" and number != 2:
            cut.arrange = "row"
        on_circle = cut.spacing and number == 4 and _ON_CIRCLE.search(self.text)
        if cut.arrange == "corners" and piece.shape == "round" and on_circle:
            cut.arrange = "circle"
        if cut.arrange == "corners" and number < 4:
            cut.arrange = "two_sides" if number == 2 else "row"
        if cut.open_at != "none" and AXIS_OF[cut.open_at] == normal:
            # "Open at the top" of a slot that comes from the top: a channel over the whole side.
            if cut.kind in {"slot", "rectangle"} and cut.depth:
                cut.kind = "groove"
            cut.open_at = "none"
        if cut.kind in {"round_hole", "screw_hole"}:
            cut.open_at, cut.length = "none", None
        play = PLAY if cut.for_thing else 0.0
        widths = [w + play for w in cut.widths]
        each = widths if len(widths) == number else widths[:1] * number
        wide = max(each)
        why = f"the {number} {cut.id}" if number > 1 else cut.id
        if cut.kind == "groove":
            thick = dims(piece)[normal]
            if (
                cut.depth
                and cut.depth > thick - 2
                and self.named(cut.depth)
                and not self.named(thick)
            ):
                self.grow(piece, normal, cut.depth + 4, None, why)
            if piece.shape == "block" and min(dims(piece)[a], dims(piece)[b]) <= wide:
                axis = slot_axis(piece, cut)
                across = a + b - axis
                self.grow(piece, across, wide + 4, None, why)
            return
        if cut.spacing and number > 1 and cut.spacing < wide + 0.8:
            cut.spacing = None
        self.deep_enough(piece, cut, normal)
        edge = 2 * LEAST_EDGE if cut.kind != "screw_hole" else HEAD[screw_for(wide)] - wide + 2
        tight = wide + 2 * LEAST_EDGE
        long_hole = cut.kind in {"slot", "rectangle"}
        if number == 1:
            if long_hole and cut.length and not self.named(cut.length):
                longest = dims(piece)[slot_axis(piece, cut)]
                cut.length = min(cut.length, longest)
            for axis in (a, b):
                size = wide
                if long_hole and axis == slot_axis(piece, cut):
                    full = (cut.length or 0) >= dims(piece)[axis] - 1e-6
                    size = 0 if full or not cut.length else cut.length - edge
                if cut.kind == "screw_hole" and is_flat(piece, cut.side):
                    size = self.beside(piece, cut, axis, wide)
                self.grow(piece, axis, size + edge if size else 0, cut.widths[0], why)
            return
        if cut.arrange == "circle" and cut.spacing:
            for axis in (a, b):
                self.grow(piece, axis, cut.spacing + wide + edge, None, why, cut.spacing + tight)
            return
        if cut.arrange == "corners":
            apart = cut.spacing or 2 * wide + 2
            if piece.shape in {"round", "cone", "hexagon"} and cut.spacing:
                apart *= math.sqrt(2)  # the corners of a square on a round face
            needed = apart + wide + edge
            blocked = [room_for_two(self.plan, piece, cut, axis) for axis in (a, b)]
            around = not cut.spacing and max(blocked) > 0 and on_same_side(self.plan, piece, cut)
            # Around what stands in the middle, one direction with room is enough.
            if around and all(dims(piece)[i] < blocked[k] for k, i in enumerate((a, b))):
                self.grow(piece, a, blocked[0], None, why)
            for axis in (a, b):
                self.grow(piece, axis, needed, None, why, apart + tight if cut.spacing else MOST)
            return
        if cut.arrange in {"grid", "circle"}:
            return
        if cut.arrange == "two_sides":
            axis = two_sides_axis(self.plan, piece, cut)
            needed = room_for_two(self.plan, piece, cut, axis)
            if cut.spacing:
                needed = cut.spacing + wide + edge
        else:
            axis = row_axis(piece, cut.side, cut)
            pitch = cut.spacing or pitch_of(cut, each)
            needed = (number - 1) * pitch + (each[0] + each[-1]) / 2 + edge
            if cut.spacing and needed > dims(piece)[axis] and not self.named(cut.spacing):
                cut.spacing = None
                needed = (number - 1) * pitch_of(cut, each) + (each[0] + each[-1]) / 2 + edge
        across = a + b - axis
        if (
            cut.arrange == "row"
            and not long_hole
            and number > 3
            and needed > dims(piece)[axis]
            and self.named(dims(piece)[axis])
        ):
            # No room for one row on a piece of this width, so it becomes several rows.
            pitch = pitch_of(cut, each)
            columns = max(1, int((dims(piece)[axis] - edge) // pitch))
            self.grow(piece, across, -(-number // columns) * pitch + edge, None, why)
            cut.arrange, cut.spacing = "grid", None
            return
        self.shrink(piece, axis, needed)
        long = (cut.length or 0) + edge if long_hole else 0.0
        self.shrink(piece, across, max(wide + edge, long, 0.35 * needed, 15.0))
        least = (number - 1) * cut.spacing + tight if cut.spacing else MOST
        self.grow(piece, axis, needed, None, why, least)
        if not long_hole:
            self.grow(piece, across, wide + edge, cut.widths[0], why)
        elif cut.length and across == slot_axis(piece, cut) and cut.length > dims(piece)[across]:
            if self.named(cut.length):
                self.grow(piece, across, cut.length + edge, None, why)
            else:
                cut.length = 0.7 * dims(piece)[across]

    def beside(self, piece: Piece, cut: Cut, axis: int, wide: float) -> float:
        return wide

    def deep_enough(self, piece: Piece, cut: Cut, normal: int) -> None:
        """A hole that is 20 mm deep needs a piece that is thicker than that."""
        if cut.depth is None or piece.inside != "solid":
            return
        thick = dims(piece)[normal]
        opposite = [
            c for c in self.plan.cuts
            if c is not cut and c.into == cut.into and c.depth and c.side != cut.side
            and AXIS_OF[c.side] == normal
        ]  # fmt: skip
        floor = 3.0
        needed = cut.depth + sum(c.depth or 0 for c in opposite[:1]) + floor
        if needed <= thick + 1e-6:
            return
        # "Each rod goes 20 mm deep" is said about the hole, not about the arm with the hole.
        once = abs(thick - cut.depth) < 0.01 and said.times_said(thick, self.text) == 1
        own = self.named(thick) and not (once and piece.on and cut.for_thing)
        if cut.depth >= 0.98 * thick and not (self.named(cut.depth) and not own):
            cut.depth = None  # all the way through
            return
        if own:
            cut.depth = max(0.5, min(cut.depth, thick - 1.0))
            return
        if once and not own:
            set_dim(piece, normal, math.ceil(needed))
            return
        self.grow(piece, normal, needed, None, cut.id)

    # ------------------------------------------------------------------ the whole height

    def whole_height(self) -> None:
        """ "120 mm high" is the height of the part, not of the piece that stands on a foot."""
        heights = [mm for name, mm in said.named_sizes(self.text) if name == "height"]
        if len(set(heights)) != 1 or re.search(r"\b(?:each|je|every)\b", self.text, re.IGNORECASE):
            return
        high = heights[0]
        if is_height_of_a_piece(self.text):
            return
        for piece in self.plan.pieces:
            parent = self.pieces.get(piece.on or "")
            if (
                parent is not None
                and parent.on is None
                and piece.side == "top"
                and piece.count == 1
                and abs(piece.height - high) < 0.01
                and not self.named(parent.height)
                and piece.height > parent.height + 1
                and not any(p.on == piece.id and p.side == "top" for p in self.plan.pieces)
            ):
                piece.height = high - parent.height

    def run(self) -> None:
        for piece in self.plan.pieces:
            self.settle(piece)
            self.end_of_cone(piece)
        self.whole_height()
        for piece in self.plan.pieces:
            self.children(piece)
        for cut in self.plan.cuts:
            self.cut(cut)
        for piece in self.plan.pieces:
            self.children(piece)


def along_of_before(piece: Piece, changed: int) -> int:
    """The long axis of a round piece, also right after one of its two widths has grown."""
    if piece.shape == "cone":
        return 2
    sizes = dims(piece)
    others = [i for i in range(3) if i != changed]
    normal = AXIS_OF.get(piece.side, 2) if piece.on else 2
    if abs(sizes[others[0]] - sizes[others[1]]) < 1e-6:
        return changed if changed == normal else normal
    return normal if normal != changed else along_of(piece)


def make_room(plan: Plan, text: str) -> None:
    """Change the sizes of the plan in place until everything fits. Raises DraftProblem."""
    _Room(plan, text).run()


# --------------------------------------------------------------------------- free places

Rect = tuple[float, float, float, float]


class Free:
    """Where a hole has room beside the pieces that stand on the same side."""

    def __init__(self, plan: Plan) -> None:
        self.plan = plan

    def margin(self, parent: Piece, piece: Piece) -> float:
        """Room at both ends of a row of pegs for the screws beside them."""
        rooms = [
            head_room(cut, cut.widths[0]) + 1
            for cut in self.plan.cuts
            if cut.into == parent.id
            and cut.side == piece.side
            and cut.kind == "screw_hole"
            and cut.arrange in {"two_sides", "corners"}
        ]
        return math.ceil(max(rooms, default=0.0))

    def blocks(self, maker: _Maker, solid: Solid, side: str, a: int, b: int) -> list[Rect]:
        """What stands on this side, as boxes around the middle of the piece."""
        found: list[Rect] = []
        for other in maker.solids.values():
            piece = other.piece
            if piece.on != solid.piece.id or piece.side != side or piece.shape == "rib":
                continue
            u, v = (maker.value(other.middle[i] - solid.middle[i]) for i in (a, b))
            half = [maker.value(other.size[i]) / 2 for i in (a, b)]
            for du, dv in self.moves(maker, other.step, a, b, (u, v)):
                found.append(
                    (u + du - half[0], u + du + half[0], v + dv - half[1], v + dv + half[1])
                )
        return found

    @staticmethod
    def moves(
        maker: _Maker, step: dict[str, Any] | None, a: int, b: int, start: tuple[float, float]
    ) -> list[tuple[float, float]]:
        if step is None:
            return [(0.0, 0.0)]
        values = maker.sliders.values
        if step["type"] == "circular_pattern" and step["axis"] in {"xyz"[a], "xyz"[b]}:
            return [(0.0, 0.0)]  # the copies are on other sides of a round piece
        if step["type"] == "circular_pattern":
            radius = math.hypot(*start)
            first = math.atan2(start[1], start[0])
            turns = [first + 2 * math.pi * i / step["count"] for i in range(step["count"])]
            return [
                (radius * math.cos(t) - start[0], radius * math.sin(t) - start[1]) for t in turns
            ]
        axes = {"xyz"[a]: 0, "xyz"[b]: 1}
        spacing = evaluate(step["spacing"], values)
        second = evaluate(step.get("second_spacing", 0.0), values)
        found = []
        for i in range(step["count"]):
            for j in range(step.get("second_count", 1)):
                move = [0.0, 0.0]
                move[axes[step["axis"]]] += i * spacing
                if "second_axis" in step:
                    move[axes[step["second_axis"]]] += j * second
                found.append((move[0], move[1]))
        return found

    def edge(self, maker: _Maker, cut: Cut, solid: Solid, width: float, axis: int) -> float:
        """A good distance from the edge: in the middle of the free strip, or close to it."""
        a, b = face_axes(cut.side)
        room = maker.value(solid.size[axis])
        ring = head_room(cut, width)
        least = ring / 2 + 0.5
        usual = min(max(least, 0.12 * room), max(least, 15.0))
        inside = [
            (rect[0], rect[1]) if axis == a else (rect[2], rect[3])
            for rect in self.blocks(maker, solid, cut.side, a, b)
        ]
        ends = [max(abs(low), abs(high)) for low, high in inside]
        reach = max((end for end in ends if end < room / 2 - ring * 0.8), default=None)
        if reach is None:
            return min(usual, room / 2)
        strip = room / 2 - reach
        return min(max(strip / 2, least), usual) if strip > 2 * usual else strip / 2

    def is_free(self, blocks: list[Rect], u: float, v: float, radius: float) -> bool:
        return all(
            math.hypot(max(r[0] - u, 0, u - r[1]), max(r[2] - v, 0, v - r[3])) >= radius - 0.01
            for r in blocks
        )

    def sideways(
        self, maker: _Maker, cut: Cut, solid: Solid, width: Lin, axis: int, half: Lin
    ) -> Lin | None:
        """Another height for two holes, when something stands between or under them."""
        a, b = face_axes(cut.side)
        blocks = self.blocks(maker, solid, cut.side, a, b)
        other = a + b - axis
        size = maker.value(width)
        ring = head_room(cut, size) / 2
        along = maker.value(half)
        room = maker.value(solid.size[other]) / 2

        def free(shift: float) -> bool:
            spots = [(s * along, shift) if axis == a else (shift, s * along) for s in (-1, 1)]
            return all(self.is_free(blocks, u, v, ring) for u, v in spots)

        if not blocks or free(0.0):
            return None
        return self.shift(maker, cut, solid, other, room, ring, free)

    @staticmethod
    def shift(
        maker: _Maker, cut: Cut, solid: Solid, axis: int, room: float, ring: float, free: Any
    ) -> Lin | None:
        """The place closest to an edge that is free, as a distance from this edge."""
        for sign in (1.0, -1.0):
            distance = ring + 0.5
            best = None
            while distance < room:
                if free(sign * (room - distance)):
                    best = distance if best is None else best
                    if distance >= 1.4 * ring or not free(sign * (room - distance - 1)):
                        best = distance
                        break
                elif best is not None:
                    break
                distance += 1
            if best is not None:
                label = f"{cut.id.replace('_', ' ').capitalize()}: distance to the edge"
                edge = maker.slider(f"{cut.id}_from_edge", label, round(best, 1))
                return (solid.size[axis] * 0.5 - edge) * sign
        return None

    def single(
        self, maker: _Maker, cut: Cut, solid: Solid, width: Lin, a: int, b: int
    ) -> tuple[int, Lin] | None:
        """One screw hole that can't sit in the middle, because something stands there."""
        if cut.kind != "screw_hole" or not is_flat(solid.piece, cut.side):
            return None
        blocks = self.blocks(maker, solid, cut.side, a, b)
        ring = head_room(cut, maker.value(width)) / 2
        if not blocks or self.is_free(blocks, 0, 0, ring):
            return None
        for axis in (b, a):
            room = maker.value(solid.size[axis]) / 2

            def free(shift: float, axis: int = axis) -> bool:
                u, v = (shift, 0.0) if axis == a else (0.0, shift)
                return self.is_free(blocks, u, v, ring)

            place = self.shift(maker, cut, solid, axis, room, ring, free)
            if place is not None:
                return axis, place
        return None

    def circle(self, maker: _Maker, cut: Cut, solid: Solid, width: float, a: int, b: int) -> float:
        """The diameter of a circle of holes: between the middle and the edge."""
        room = min(maker.value(solid.size[a]), maker.value(solid.size[b]))
        ring = head_room(cut, width)
        if cut.from_edge and 2 * cut.from_edge < room:
            return room - 2 * cut.from_edge
        inner = 0.0
        for rect in self.blocks(maker, solid, cut.side, a, b):
            reach = max(abs(value) for value in rect)
            inner = max(inner, 2 * reach if reach < room / 2 - ring * 0.8 else 0.0)
        for other in self.plan.cuts:
            same = other.into == cut.into and AXIS_OF[other.side] == AXIS_OF[cut.side]
            if other is not cut and same and other.count == 1:
                inner = max(inner, *other.widths)
        if solid.room[a] is not None and solid.piece.shape == "round":
            inner = max(inner, maker.value(solid.room[a] or Lin()))
        if inner:
            return (room + inner) / 2
        return max(room - ring - 2, 0.6 * room) if room > 2 * ring else room / 2


__all__ = ["HEAD", "Free", "hole_for", "make_room"]
