"""Watches over the rules that repair a plan.

Our rules repair the slips of small models. On a good plan the same rule can do harm: it puts a clip
for the edge of a desk in the place of a hook, and the arm of the hook is gone. So each rule works
under this guard. What it did is taken back when something got lost that the user has named: a size,
a count, a piece, or a hole. An error in one rule costs only this rule, never the part.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from typing import Any

from part_whisper.ai import said
from part_whisper.ai.plan import Cut, Piece, Plan
from part_whisper.ai.room import AXIS_OF, dims, sign_of

log = logging.getLogger(__name__)

# --------------------------------------------------------------------------- what a plan shows


def numbers(plan: Plan) -> list[float]:
    """Every size that the plan can show, also those of pieces that stand on each other."""
    found: list[float] = []
    for piece in plan.pieces:
        found += dims(piece)
        found += [v for v in (piece.top_width, piece.wall, piece.thing_inside, piece.goes_into,
                              piece.spacing, *piece.room) if v]  # fmt: skip
        if piece.inside != "solid":
            wall = piece.wall or 2.5
            found += [size - 2 * wall for size in dims(piece)]
            found += [size - wall for size in dims(piece)]
    for cut in plan.cuts:
        found += [
            *cut.widths,
            *(v for v in (cut.length, cut.depth, cut.spacing, cut.from_edge) if v),
        ]
    return [*found, *_between_walls(plan)]


def _between_walls(plan: Plan) -> list[float]:
    """The room between two walls on the same floor, or between the floor and its edge."""
    found = []
    for floor in plan.pieces:
        for axis in (0, 1):
            thick = 0.0
            for one in plan.pieces:
                side = one.place.removesuffix("_edge") if one.side == "top" else ""
                if one.on != floor.id or one.height <= dims(one)[axis]:
                    continue
                pair = one.count == 2 and one.arrange == "two_sides"
                if pair and dims(one)[axis] <= dims(one)[1 - axis]:
                    thick += 2 * dims(one)[axis]
                elif AXIS_OF.get(side) == axis:
                    thick += dims(one)[axis]
            if thick:
                found.append(dims(floor)[axis] - thick)
    return found


def boxes(plan: Plan) -> dict[str, list[tuple[float, float]]]:
    """Where each piece is, roughly, as low and high in width, depth and height."""
    found: dict[str, list[tuple[float, float]]] = {}
    for piece in plan.pieces:
        sizes = dims(piece)
        if not piece.on or piece.on not in found:
            found[piece.id] = [(-sizes[0] / 2, sizes[0] / 2), (-sizes[1] / 2, sizes[1] / 2),
                               (0.0, sizes[2])]  # fmt: skip
            continue
        parent = found[piece.on]
        normal = AXIS_OF.get(piece.side, 2)
        box = []
        for axis in range(3):
            low, high = parent[axis]
            middle = (low + high) / 2
            half = sizes[axis] / 2
            place = piece.place.removesuffix("_edge")
            if axis == normal and piece.side not in {"center", "inside"}:
                middle = high + half if sign_of(piece.side) > 0 else low - half
            elif piece.side == "inside" and axis == 2:
                middle = low + half
            elif place != "middle" and AXIS_OF[place] == axis:
                middle = high - half if sign_of(place) > 0 else low + half
            box.append((middle - half, middle + half))
        found[piece.id] = box
    return found


def extent(plan: Plan) -> list[float]:
    """The outer size of the whole part, roughly."""
    found = boxes(plan).values()
    return [
        max(box[axis][1] for box in found) - min(box[axis][0] for box in found) for axis in range(3)
    ]


# --------------------------------------------------------------------------- what a text counts

_PARTS = re.compile(
    r"\b(?P<number>\d{1,2}|two|three|four|five|six|seven|eight|nine|ten|twelve|zwei|drei|vier|fünf"
    r"|sechs|acht|zehn|שני|שתי|שלושה?|ארבעה?|חמישה|חמש|שישה|שש|שמונה|עשרה?)\s+"
    rf"(?:M ?\d{{1,2}} |{said.NUMBER}(?: ?[x×] ?{said.NUMBER})? ?(?:mm|cm)[ -])?(?:screw[- ])?"
    r"(?:(?!mm\b|cm\b|of\b|and\b|or\b|x\b|screws?\b|m\d|und\b|oder\b)[^\W\d_][^\W\d_-]*[ -]+){0,2}?"
    r"(?P<thing>holes|slots|notches|slits|grooves|pegs|hooks|pins|arms|walls|legs|feet|ribs|steps"
    r"|shelves|rungs|lobes|spokes|fingers|tines|blades|knobs|loops|compartments|pockets|sockets"
    r"|teeth|fins|posts|sides|openings|cutouts|bars|prongs|löchern?|bohrungen|schlitzen?|stiften?"
    r"|haken|stufen|füßen?|fächern?|חורים|חריצים|ווים|רגליים|יתדות|תאים|שיניים)\b",
    re.IGNORECASE,
)
CUT_THINGS = re.compile(
    r"hole|slot|notch|slit|groove|compartment|pocket|socket|opening|cutout|löcher|bohrung|schlitz"
    r"|fächer|חורים|חריצים|תאים",
    re.I,
)
ROOMS = re.compile(r"compart|section|cell|fach|fäch|תאים", re.IGNORECASE)


def wanted_parts(text: str) -> list[tuple[int, str]]:
    """ "five pegs and two slots": the features that the text counts."""
    return [(number, thing) for number, _, thing in _wanted(text)]


def _wanted(text: str) -> list[tuple[int, int, str]]:
    """For each place the number, the number with others of the same sentence, and the thing."""
    found = []
    for match in _PARTS.finditer(text):
        number = said.number_in(match["number"]) or 0
        number *= said.rows_before(text, match.start())  # "three rows of five pegs"
        if 1 < number <= 60:
            number = int(number)
            more = number + said.more_of_them(text, number, match.end())
            more = max(more, number * said.on_sides(text, match.end(), match.start()))
            found.append((number, more, match["thing"].lower()))
    return found


def many(cut: Cut) -> int:
    return max(cut.count, len(cut.widths))


def rooms(plan: Plan) -> set[int]:
    """How many compartments the walls inside a piece make. Two walls across two make nine."""
    found = set()
    for shell in plan.pieces:
        across = {0: 0, 1: 0}
        for wall in plan.pieces:
            upright = wall.width != wall.depth and wall.height > min(wall.width, wall.depth)
            if wall.on == shell.id and wall.side == "inside" and upright:
                across[0 if wall.width < wall.depth else 1] += wall.count
        if any(across.values()):
            found.add((across[0] + 1) * (across[1] + 1))
    return found


def missing_counts(plan: Plan, text: str) -> list[tuple[int, str]]:
    """What the text counts and the plan does not have as often."""
    found = []
    wanted = _wanted(text)
    for number, more, thing in wanted:
        cuts = [many(cut) for cut in plan.cuts]
        solid = [piece.count for piece in plan.pieces]
        counts = cuts if CUT_THINGS.search(thing) else solid
        likely = [c.count for c in plan.pieces if re.search(thing[:3], c.id)]
        if ROOMS.search(thing) and number in rooms(plan):
            continue
        sums = {sum(cuts[i:j]) for i in range(len(cuts)) for j in range(i + 1, len(cuts) + 1)}
        pieces = {sum(likely), len(plan.pieces)} if counts is solid else set()
        if number in counts or (counts is cuts and number in sums) or number in pieces:
            continue
        # "Two holes at the top and two at the bottom" can be one cut with four of them.
        together = sum(n for n, _, other in wanted if other == thing)
        if together in counts or more in counts:
            continue
        found.append((number, thing))
    return found


# --------------------------------------------------------------------------- names


def free_name(plan: Plan, name: str) -> str:
    """This name, or one with a number when a piece or a cut has it already."""
    taken = {one.id for one in [*plan.pieces, *plan.cuts]}
    if name not in taken:
        return name
    return next(n for n in (f"{name[:21]}_{i}" for i in range(2, 200)) if n not in taken)


def well_formed(plan: Plan) -> bool:
    """Every name is there once, and every piece sits on an earlier one. So each walk from a piece
    down to the first one ends."""
    seen: set[str] = set()
    for index, piece in enumerate(plan.pieces):
        if piece.id in seen or (piece.on not in seen if index else piece.on is not None):
            return False
        seen.add(piece.id)
    pieces = set(seen)
    for cut in plan.cuts:
        if cut.id in seen or cut.into not in pieces:
            return False
        seen.add(cut.id)
    return bool(pieces)


# --------------------------------------------------------------------------- the guard

_COMMON = {
    "plate", "block", "body", "base", "part", "box", "tray", "holder", "front", "back", "left",
    "right", "top", "bottom", "side", "main", "center", "middle", "upper", "lower", "inner",
    "outer", "first", "second", "and", "for", "the", "with", "small", "large", "round", "hole",
    "holes", "slot", "slots", "screw", "screws", "wall", "walls", "mount", "stand", "flat", "long",
}  # fmt: skip
"""Words that say where a piece is or what the whole thing is, and not which piece is meant"""
_NAME_ENDS = re.compile(r"[,.;:]|\b(?:for|with|on|that|which|und|für|mit|auf)\b", re.IGNORECASE)
_ALWAYS = {"hook", "arm", "handle", "peg", "rib", "legs", "leg"}
"""Pieces that do the work, also when the whole thing has their name"""


class Guard:
    """Lets one rule after the other work on the plan, and takes back what does harm."""

    def __init__(self, plan: Plan, text: str) -> None:
        self.plan = plan.model_copy(deep=True)
        self.text = text
        self.undone: list[str] = []
        self._sizes = said.lengths_mm(text)
        # "A corner protector" is the whole thing, and a piece called corner is no wish of its own.
        name = set(_NAME_ENDS.split(text.lower(), maxsplit=1)[0].split()) - _ALWAYS
        words = set(re.findall(r"[^\W\d_]{3,}", text.lower()))
        self._words = words - _COMMON - name
        if said.board_edge(text):
            # The board is no part of the part, whatever a plan makes of it.
            self._words -= {"shelf", "board", "desk", "table", "plank", "panel", "worktop"}
        # "With round ends" names a shape, and no pieces. "An end stop" is another matter.
        if re.search(r"\bround(?:ed)? ends?\b", text, re.IGNORECASE):
            self._words -= {"end", "ends", "rounded"}

    def __call__(
        self, rule: Callable[..., Any], *more: Any, drops: bool = False, spare: float | None = None
    ) -> Any:
        """`drops`: taking away a cut is what this rule is for, so a size may go with its cut.
        `spare`: the size of a thing that the part itself should not have."""
        before = self.plan.model_copy(deep=True)
        try:
            result = rule(self.plan, *more)
        except Exception as error:
            # No text of the error, because it can hold words of the user.
            self._undo(rule, before, type(error).__name__)
            return None
        if self.plan == before:
            return result
        if lost := self._lost(before, self.plan, drops, spare):
            self._undo(rule, before, lost)
            return None
        return result

    def _undo(self, rule: Callable[..., Any], before: Plan, why: str) -> None:
        name = getattr(rule, "__name__", "rule")
        log.info("the rule %s was taken back: %s", name, why)
        self.plan = before
        self.undone.append(f"{name}: {why}")

    def _lost(self, before: Plan, after: Plan, drops: bool, spare: float | None) -> str:
        """What the plan had and has no more. Empty when nothing got lost."""
        if not well_formed(after):
            return "names"
        kept = before.model_copy(update={"cuts": []}) if drops else before
        old, new = [*numbers(kept), *extent(before)], [*numbers(after), *extent(after)]
        for size in self._sizes:
            if size != spare and _has(old, size, 0.02) and not _has(new, size, 1.1):
                return "a size"
        if set(missing_counts(after, self.text)) - set(missing_counts(before, self.text)):
            return "a count"
        gone = self._named(before.pieces) - self._named(after.pieces)
        if gone - {word for cut in after.cuts for word in _words_of(cut.id)}:
            return "a piece"
        if not drops and _holes(after) < _holes(before):
            return "a hole"
        return ""

    def _named(self, pieces: list[Piece]) -> set[str]:
        """Words of the text that are names of pieces: "arm", "rib", "hook"."""
        return {
            word for piece in pieces for word in _words_of(piece.id)
            if word in self._words or f"{word}s" in self._words
        }  # fmt: skip


def _words_of(name: str) -> set[str]:
    return {word.rstrip("s") if len(word) > 4 else word for word in name.split("_")}


def _has(sizes: list[float], size: float, near: float) -> bool:
    return any(abs(one - size) <= near for one in sizes)


def _holes(plan: Plan) -> int:
    times = {piece.id: piece.count for piece in plan.pieces}
    return sum(many(cut) * times.get(cut.into, 1) for cut in plan.cuts)


__all__ = [
    "CUT_THINGS",
    "ROOMS",
    "Guard",
    "boxes",
    "extent",
    "free_name",
    "many",
    "missing_counts",
    "numbers",
    "rooms",
    "wanted_parts",
    "well_formed",
]
