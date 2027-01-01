"""Ends and edges: pointed and round ends, holes at one end, cross handles, square sockets, rings,
plates with many holes, and parts for the edge of a board.

Small models know these words, but place the pieces wrongly. Each rule needs clear words.
"""

from __future__ import annotations

import re
from typing import Any

from part_whisper.ai import said
from part_whisper.ai.facts import Understanding, checked_sizes
from part_whisper.ai.inner import NAMES_OF_SIZES
from part_whisper.ai.intent import Sides, piece, rename_needs
from part_whisper.ai.plan import Cut, Plan
from part_whisper.ai.room import AXIS_OF, along_of, dims, face_axes, set_dim

_NUMBER = r"(\d+(?:[.,]\d+)?)"


def _cut(name: str, into: str, side: str, kind: str, width: float, **more: Any) -> Cut:
    start = {"id": name, "into": into, "side": side, "kind": kind, "widths": [width]}
    return Cut.model_validate(start | more)


def _mm(text: str) -> float:
    return float(text.replace(",", "."))


# --------------------------------------------------------------------------- pointed ends

POINTED = re.compile(
    r"\bpointed\b|\bpointy\b|\bsharp (?:end|tip)|\bends? in a (?:point|tip)|\bspitz\w*|מחודד|חוד\b",
    re.IGNORECASE,
)


def pointed_strip(plan: Plan, facts: Understanding, text: str) -> None:
    """ "A label, 150 mm long and 20 mm wide, with a pointed end": a flat strip with a tip.
    The whole length is the one that the user says."""
    if not POINTED.search(text) or len(plan.pieces) > 3:
        return
    if any(p.shape not in {"block", "point", "wedge"} or p.count > 1 for p in plan.pieces):
        return
    named: dict[str, float] = {}
    for size in checked_sizes(facts, text):
        for key in ("wall", "length", "height", "width"):
            if NAMES_OF_SIZES[key].search(size.of) and key not in named:
                named[key] = size.mm
                break
    long = named.get("length") or named.get("height") or 0.0
    longest = max(max(dims(p)) for p in plan.pieces)
    long = long or longest
    wide = named.get("width", sorted(dims(plan.pieces[-1]))[1])
    thick = named.get("wall", min(min(dims(p)) for p in plan.pieces))
    thick = thick if thick <= 6 or "wall" in named else 3.0
    if long < 3 * wide or wide < 2 * thick:
        return
    gone = {p.id for p in plan.pieces}
    tip = float(round(min(1.2 * wide, long / 3)))
    plan.pieces = [
        piece("blade", "block", [wide, long - tip, thick]),
        piece("tip", "point", [wide, tip, thick], on="blade", side="front"),
    ]
    plan.cuts = [cut for cut in plan.cuts if "hole" in cut.kind]
    for cut in plan.cuts:
        cut.into, cut.side, cut.depth = "blade", "top", None
    rename_needs(plan, gone, "blade")


# --------------------------------------------------------------------------- round ends, one end

ROUND_ENDS = re.compile(
    r"\b(?:round(?:ed)?|semi-?circular|half[- ]round) ends?\b|\brunden? enden|abgerundeten? enden"
    r"|קצוות (?:עגולים|מעוגלים)",
    re.IGNORECASE,
)


def round_ends(plan: Plan, text: str) -> None:
    """A strip with round ends: its two short sides are half circles."""
    if not ROUND_ENDS.search(text):
        return
    for one in plan.pieces:
        low, middle, high = sorted(dims(one))
        # A hole as wide as the strip is meant as its round end.
        ends = {
            c.id
            for c in plan.cuts
            if c.into == one.id and c.kind == "round_hole" and c.widths[0] > 0.7 * middle
            and not said.said_length(c.widths[0], text)
        }  # fmt: skip
        plan.cuts = [c for c in plan.cuts if c.id not in ends]
        rename_needs(plan, ends, one.id)
        flat = one.shape == "block" and one.inside == "solid" and low < 0.6 * middle
        if flat and high > 1.2 * middle and one.on is None:
            one.make_round_ends()
            return


_ONE_END = re.compile(
    r"\b(?:hole|bore|opening)\b[^.;]{0,25}\b(?:at|near|in|on|close to) (?:one|the|its) "
    r"(?:end|top|short side|narrow side)\b"
    r"|\bloch\b[^.;]{0,25}\b(?:an|am) (?:einem |einen )?ende\b|חור[^.;]{0,15}בקצה",
    re.IGNORECASE,
)


def hole_at_one_end(plan: Plan, text: str) -> None:
    """ "With a 5 mm hole at one end": not in the middle of the strip."""
    if not _ONE_END.search(text):
        return
    holes = [c for c in plan.cuts if c.kind in {"round_hole", "screw_hole"}]
    if len(holes) != 1 or max(holes[0].count, len(holes[0].widths)) > 1:
        return
    (hole,) = holes
    host = next(p for p in plan.pieces if p.id == hole.into)
    sizes = dims(host)
    thin = min(range(3), key=lambda i: sizes[i])
    a, b = (i for i in range(3) if i != thin)
    long, short = (a, b) if sizes[a] >= sizes[b] else (b, a)
    if host.shape != "block" or sizes[long] < 1.3 * sizes[short]:
        return
    if AXIS_OF[hole.side] != thin:
        hole.side = ("right", "front", "top")[thin]
    least = hole.widths[0] / 2 + 2.5
    if not hole.from_edge or not least <= hole.from_edge <= 0.3 * sizes[long]:
        hole.from_edge = round(max(least, min(sizes[short] / 2, 0.2 * sizes[long])), 1)
    hole.move_to_end("top" if long == 2 else Sides[long][0])


# --------------------------------------------------------------------------- handles and sockets

_ACROSS = re.compile(
    r"\bt[- ]?(?:handle|grip)|\bcross[- ]?(?:bar|handle|piece|grip)|\b(?:bar|handle) across"
    r"|quergriff|querstange|querstab|ידית רוחבית",
    re.IGNORECASE,
)
_HANDLE = re.compile(r"handle|grip|bar|cross|quer|griff")


def cross_handle(plan: Plan, text: str) -> None:
    """A cross handle lies on top of its shaft. Small models let it stand up."""
    if not _ACROSS.search(text):
        return
    first = plan.pieces[0]
    if len(plan.pieces) == 2 and _HANDLE.search(first.id) and not _HANDLE.search(plan.pieces[1].id):
        # The plan starts with the handle. The shaft comes first, and the handle on top of it.
        shaft = plan.pieces[1]
        if shaft.count == 1 and shaft.shape in {"block", "round"}:
            long, other = max(dims(shaft)), sorted(dims(shaft))[1]
            shaft.width = shaft.depth = other if other < long else min(dims(shaft))
            shaft.height, shaft.on, shaft.side, shaft.place = long, None, "top", "middle"
            long, other = max(dims(first)), sorted(dims(first))[1]
            first.width, first.depth, first.height = long, other, other
            first.on, first.side, first.place = shaft.id, "top", "middle"
            plan.pieces = [shaft, first]
    for one in plan.pieces:
        upright = one.height > 1.5 * max(one.width, one.depth)
        if _HANDLE.search(one.id) and one.on and one.side in {"top", "bottom"} and upright:
            thick = max(min(one.width, one.depth), 8.0)
            one.width, one.depth, one.height = one.height, thick, thick


_SQUARE_HOLE = re.compile(
    rf"{_NUMBER} ?mm[- ](?:wide )?"
    r"(?:square[- ](?:hole|socket|drive|opening|bore|recess)|vierkant\w*)"
    rf"|\bsquare (?:hole|socket|opening|bore|recess) (?:of |with )?{_NUMBER} ?mm"
    rf"|\bvierkant\w* (?:von |mit )?{_NUMBER} ?mm|חור מרובע (?:של )?{_NUMBER}",
    re.IGNORECASE,
)


def square_socket(plan: Plan, text: str) -> None:
    """ "A tube with an 8 mm square hole": a square opening, in a piece that is wide enough for it.
    With something on top, it comes from below."""
    match = _SQUARE_HOLE.search(text)
    if not match:
        return
    size = _mm(next(group for group in match.groups() if group))
    if any(c.kind == "rectangle" and abs(c.widths[0] - size) < 1 for c in plan.cuts):
        return
    shafts = [p for p in plan.pieces if p.shape in {"block", "round"} and p.count == 1
              and not _HANDLE.search(p.id)]  # fmt: skip
    if not shafts:
        return
    host = shafts[0]
    same = {c.id for c in plan.cuts if c.into == host.id and abs(c.widths[0] - size) < 1}
    plan.cuts = [c for c in plan.cuts if c.id not in same]
    host.inside, host.wall, host.thing_inside, host.goes_into = "solid", None, None, None
    along = along_of(host)
    least = float(round(size * 1.42 + 5)) if host.shape == "round" else size + 6
    for axis in range(3):
        if axis != along and dims(host)[axis] < least:
            set_dim(host, axis, least)
    above = any(p.on == host.id and p.side == "top" for p in plan.pieces)
    more: dict[str, Any] = {"length": size}
    if above and along == 2:
        deep = float(round(max(1.5 * size, 12.0)))
        host.height = max(host.height, deep + 3)
        more["depth"] = deep
    low, high = Sides[along]
    plan.cuts.append(
        _cut("square_hole", host.id, low if above else high, "rectangle", size, **more)
    )
    rename_needs(plan, same, "square_hole")


# --------------------------------------------------------------------------- rings

_A_RING = re.compile(r"\b(?:ring|hoop|collar)s?\b|\bring\w*|טבעת", re.IGNORECASE)
_ROUND_THING = re.compile(
    rf"\b(?:round flask|flask|ball|sphere|globe|bulb|egg|kugel|rundkolben|ei|כדור)\b"
    rf"[^.;]{{0,20}}?{_NUMBER} ?mm"
    rf"|{_NUMBER} ?mm (?:wide |thick )?(?:round )?(?:flask|ball|sphere|globe|bulb"
    r"|kugel|rundkolben)",
    re.IGNORECASE,
)


def _ball(text: str) -> float | None:
    match = _ROUND_THING.search(text)
    return _mm(next(group for group in match.groups() if group)) if match else None


def ring_is_open(plan: Plan, text: str) -> None:
    """A ring is open in its middle. What is round like a ball lies on it, so the ring is
    narrower than the ball and keeps it from falling through."""
    name = re.split(r"[,.;:]|\b(?:for|with|on|that|which|so|für|mit|auf)\b", text, maxsplit=1)[0]
    first = plan.pieces[0]
    if not _A_RING.search(name) or first.shape != "round" or along_of(first) != 2:
        return
    attached = [p for p in plan.pieces if p.on == first.id]
    ball = _ball(text)
    if ball and any(c.side in {"top", "bottom"} and c.widths[0] >= ball for c in plan.cuts):
        # The ball would fall through an opening of its own width.
        gone = {c.id for c in plan.cuts if c.side in {"top", "bottom"} and c.widths[0] >= ball}
        plan.cuts = [c for c in plan.cuts if c.id not in gone]
        rename_needs(plan, gone, first.id)
    if first.inside == "solid":
        if any(c.into == first.id and c.side in {"top", "bottom"} for c in plan.cuts):
            return
        if any(p.count == 1 and p.place == "middle" and p.side != "bottom" for p in attached):
            return
        first.inside = "open_both"
    wide = [max(p.width, p.depth) for p in attached if p.side in {"top", "bottom"}]
    if not first.wall or any(first.wall < w + 1 for w in wide):
        first.wall = max([w + 2 for w in wide], default=max(3.0, round(0.1 * first.width)))
    if ball:
        first.thing_inside = None
        first.width = first.depth = round(0.75 * ball) + 2 * first.wall


# --------------------------------------------------------------------------- many holes

MANY_HOLES = re.compile(
    r"\b(?:many|lots of|a lot of|numerous) (?:\w+ ){0,2}?holes\b|\bperforated\b"
    r"|\bviele[nr]? (?:\w+ ){0,2}?löcher\w*|\bgelocht\w*|\blochblech|הרבה חורים|חורים רבים",
    re.IGNORECASE,
)


def many_holes(plan: Plan, text: str) -> None:
    """ "With many holes" means a grid of small holes, not one large opening."""
    if not MANY_HOLES.search(text):
        return
    plates = [p for p in plan.pieces if p.shape in {"block", "round"} and p.inside == "solid"]
    if not plates:
        return
    host = max(plates, key=lambda p: sorted(dims(p))[1] * sorted(dims(p))[2])
    sizes = dims(host)
    thin = along_of(host) if host.shape == "round" else min(range(3), key=lambda i: sizes[i])
    room = min(size for axis, size in enumerate(sizes) if axis != thin)
    old = [c for c in plan.cuts if c.into == host.id and c.kind != "screw_hole"
           and AXIS_OF[c.side] == thin]  # fmt: skip
    if sum(max(c.count, len(c.widths)) for c in old) >= 12 or room < 25:
        return
    gone = {c.id for c in old}
    plan.cuts = [c for c in plan.cuts if c.id not in gone]
    rows = max(3, min(7, int(0.62 * room / 9)))
    width = 5.0 if room >= 50 else 3.0
    # A round plate has a hole in its middle and full rings around it.
    count = (37 if room >= 90 else 19) if host.shape == "round" else rows * rows
    plan.cuts.append(
        _cut("air_holes", host.id, ("right", "front", "top")[thin], "round_hole", width,
             count=count, arrange="grid")
    )  # fmt: skip
    rename_needs(plan, gone, "air_holes")


def frame_around(plan: Plan, text: str) -> None:
    """ "A frame around a 60 x 40 mm display, 8 mm wide all around": the outside is the opening
    and twice that width."""
    border = said.frame_width(text)
    openings = [c for c in plan.cuts if c.kind == "rectangle" and len(plan.pieces) == 1]
    if border is None or len(openings) != 1 or plan.pieces[0].shape != "block":
        return
    (opening,), host = openings, plan.pieces[0]
    long = opening.length or (opening.widths[1] if len(opening.widths) == 2 else opening.widths[0])
    for axis, size in zip(face_axes(opening.side), (opening.widths[0], long), strict=True):
        set_dim(host, axis, size + 2 * border)
    for cut in plan.cuts:
        if cut.kind == "screw_hole" and cut.arrange == "corners":
            cut.from_edge, cut.spacing = border / 2, None
            if border < 10 and not re.search(rf"\bm{cut.widths[0]:g}\b", text, re.IGNORECASE):
                cut.widths = [3.0]


# --------------------------------------------------------------------------- the edge of a board


def on_board_edge(plan: Plan, text: str) -> None:
    """ "Pushed onto the front edge of a 19 mm thick shelf": two jaws and a back, open to the board.
    What stands up in the plan stands on the upper jaw."""
    thick = said.board_edge(text)
    if thick is None:
        return
    if any(0 <= w - thick <= 2.5 and c.open_at != "none" and c.kind != "round_hole"
           for c in plan.cuts for w in c.widths):  # fmt: skip
        return
    tall = [p for p in plan.pieces if p.shape == "block" and p.height > 1.5 * thick]
    wall = max(tall, key=lambda p: p.height) if tall else None
    high = wall.height if wall else 0.0
    wide = 40.0
    if wall and max(wall.width, wall.depth) <= 60:
        wide = max(wall.width, wall.depth, 30.0)
    gone = {p.id for p in plan.pieces} | {c.id for c in plan.cuts}
    gap = round(thick + 0.5, 2)
    plan.pieces = [
        piece("front", "block", [wide, 4, gap]),
        piece("upper_jaw", "block", [wide, 39, 4], on="front", side="top", place="front_edge"),
        piece("lower_jaw", "block", [wide, 39, 4], on="front", side="bottom", place="front_edge"),
    ]
    if wall:
        plan.pieces.append(
            piece("divider", "block", [4, 39, high], on="upper_jaw", side="top", place="middle")
        )
    plan.cuts = []
    rename_needs(plan, gone, "divider" if wall else "front")


__all__ = [
    "MANY_HOLES",
    "POINTED",
    "ROUND_ENDS",
    "cross_handle",
    "frame_around",
    "hole_at_one_end",
    "many_holes",
    "on_board_edge",
    "pointed_strip",
    "ring_is_open",
    "round_ends",
    "square_socket",
]
