"""Ends and edges: pointed and round ends, holes at one end, cross handles, square sockets, rings,
plates with many holes, and parts for the edge of a board.

Small models know these words, but place the pieces wrongly. Each rule needs clear words.
"""

from __future__ import annotations

import re
from typing import Any

from part_whisper.ai import said
from part_whisper.ai.facts import Understanding, checked_sizes
from part_whisper.ai.guard import boxes, free_name
from part_whisper.ai.inner import NAMES_OF_SIZES
from part_whisper.ai.intent import Sides, piece, rename_needs
from part_whisper.ai.plan import Cut, Piece, Plan
from part_whisper.ai.room import AXIS_OF, along_of, dims, face_axes, set_dim

_NUMBER = rf"({said.NUMBER})"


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


_NAMED_ROUND = re.compile(
    r"round(?:ed|ing)?_?(?:corner|end)|(?:end|corner)_?(?:round|radi|cap|arc)|fillet|radius|^arcs?$"
)


def round_ends(plan: Plan, text: str) -> None:
    """A strip with round ends: its two short sides are half circles."""
    if not ROUND_ENDS.search(text):
        return
    # Small models plan the roundings as cuts or pieces of their own.
    first = plan.pieces[0]
    used = {p.on for p in plan.pieces} | {c.into for c in plan.cuts}
    extra = {p.id for p in plan.pieces[1:] if _NAMED_ROUND.search(p.id) and p.id not in used}
    extra |= {c.id for c in plan.cuts if _NAMED_ROUND.search(c.id) and "hole" not in c.id}
    plan.pieces = [p for p in plan.pieces if p.id not in extra]
    plan.cuts = [c for c in plan.cuts if c.id not in extra]
    rename_needs(plan, extra, first.id)
    if first.inside == "open_both" and min(dims(first)) <= 2 * (first.wall or 2):
        first.inside, first.wall = "solid", None  # too thin for an inside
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
    corners = size * 1.42 if host.shape == "round" else size
    least = float(round(corners + 5)) if host.shape == "round" else size + 6
    for axis in range(3):
        now = dims(host)[axis]
        # A width that the user has named stays, when there is some wall around the corners.
        enough = said.said_length(now, text) and now >= corners + 1.6
        if axis != along and now < least and not enough:
            set_dim(host, axis, least)
    above = any(p.on == host.id and p.side == "top" for p in plan.pieces)
    more: dict[str, Any] = {"length": size}
    if above and along == 2:
        deep = float(round(max(1.5 * size, 12.0)))
        if said.said_length(host.height, text):
            deep = min(deep, host.height - 3) if host.height > 6 else host.height / 2
        host.height = max(host.height, deep + 3)
        more["depth"] = deep
    low, high = Sides[along]
    plan.cuts.append(
        _cut(
            free_name(plan, "square_hole"),
            host.id,
            low if above else high,
            "rectangle",
            size,
            **more,
        )
    )
    rename_needs(plan, same, "square_hole")


# --------------------------------------------------------------------------- rings

_A_RING = re.compile(r"(?:\w*ring|\bhoop|\bcollar)s?\s*$|טבעת", re.IGNORECASE)
"""The thing itself is a ring. "A ring holder" is none."""


def ring_is_open(plan: Plan, text: str) -> None:
    """A ring is open in its middle. What is round like a ball lies on it, so the ring is
    narrower than the ball and keeps it from falling through."""
    name = re.split(
        r"[,.;:\d(]|\b(?:for|with|on|of|to|in|that|which|so|made|für|mit|auf|aus|von|zum)\b",
        text,
        maxsplit=1,
    )[0]
    first = plan.pieces[0]
    if not _A_RING.search(name) or first.shape != "round" or along_of(first) != 2:
        return
    attached = [p for p in plan.pieces if p.on == first.id]
    thing = said.ball(text)
    if thing and any(c.side in {"top", "bottom"} and c.widths[0] >= thing for c in plan.cuts):
        # The ball would fall through an opening of its own width.
        gone = {c.id for c in plan.cuts if c.side in {"top", "bottom"} and c.widths[0] >= thing}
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
    if thing:
        first.thing_inside = None
        first.width = first.depth = round(0.75 * thing) + 2 * first.wall


# --------------------------------------------------------------------------- many holes

MANY_HOLES = re.compile(
    r"\b(?:many|lots of|a lot of|numerous) (?:\w+ ){0,2}?holes\b|\bperforated\b"
    r"|\bviele[nr]? (?:\w+ ){0,2}?löcher\w*|\bgelocht\w*|\blochblech|הרבה חורים|חורים רבים",
    re.IGNORECASE,
)


_HOLE_SIZE = re.compile(
    rf"{_NUMBER} ?mm[ -](?:\w+ )?(?:holes?|löcher\w*)|\bholes? (?:of |with )?{_NUMBER} ?mm",
    re.IGNORECASE,
)


def _named_hole(text: str) -> float | None:
    """ "Many 8 mm holes" """
    found = {_mm(m[1] or m[2]) for m in _HOLE_SIZE.finditer(text)}
    return found.pop() if len(found) == 1 else None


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
    named = next((w for c in old for w in c.widths if said.said_length(w, text)), None)
    named = named or _named_hole(text)
    number = sum(max(c.count, len(c.widths)) for c in old)
    if number >= (7 if named else 12) or room < 25:
        return
    width = named or (5.0 if room >= 50 else 3.0)
    gone = {c.id for c in old}
    plan.cuts = [c for c in plan.cuts if c.id not in gone]
    if named:
        apart = width + max(2.5, 0.3 * width)
        rings = max(1, min(3, int((room / 2 - width / 2 - 2) / apart)))
        rows = max(2, min(7, int((room - 4) / apart)))
    else:
        rings, rows = (3 if room >= 90 else 2), max(3, min(7, int(0.62 * room / 9)))
    # A round plate has a hole in its middle and full rings around it.
    count = 1 + 3 * rings * (rings + 1) if host.shape == "round" else rows * rows
    plan.cuts.append(
        _cut(free_name(plan, "air_holes"), host.id, ("right", "front", "top")[thin], "round_hole",
             width, count=count, arrange="grid")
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


_A_BOARD = re.compile(r"(?:^|_)(?:shelf|board|desk|table|plank|panel|worktop|tabletop)(?:_|$)")


_LIES = re.compile(r"\bfront\b|shelf|desk|table|worktop|tisch|regal|brett", re.IGNORECASE)


def _as_wide(cut: Cut, thick: float) -> bool:
    return any(0 <= width - thick <= 2.5 for width in cut.widths)


def holds_board(plan: Plan, thick: float, text: str) -> bool:
    """Whether the plan has a slot for a board of this thickness, or two jaws with room for it."""
    play = said.play_of_jaws(text)
    for cut in plan.cuts:
        # A slot that comes from above or below is for a board that stands.
        stands = cut.side in {"front", "back"} and cut.open_at in {"top", "bottom"}
        if (
            cut.kind != "round_hole"
            and _as_wide(cut, thick)
            and not (stands and _LIES.search(text))
        ):
            return True
    found = [box for name, box in boxes(plan).items() if name]
    for low in found:
        for high in found:
            over = [min(low[i][1], high[i][1]) - max(low[i][0], high[i][0]) for i in (0, 1)]
            if min(over) >= 5 and -0.01 <= high[2][0] - low[2][1] - thick <= play:
                return True
    return False


def _jaws_fitted(plan: Plan, thick: float) -> bool:
    """Two jaws with one piece between them, only too far apart or too close: that piece gets the
    height of the board."""
    where = {name: box for name, box in boxes(plan).items() if name}
    for low in where.values():
        for high in where.values():
            gap = high[2][0] - low[2][1]
            over = [min(low[i][1], high[i][1]) - max(low[i][0], high[i][0]) for i in (0, 1)]
            if min(over) < 5 or not 5 < gap < 4 * thick:
                continue
            between = [
                p for p in plan.pieces
                if p.shape == "block" and p.id in where and where[p.id] not in (low, high)
                and abs(where[p.id][2][0] - low[2][1]) < 0.1
                and abs(where[p.id][2][1] - high[2][0]) < 0.1
            ]  # fmt: skip
            if len(between) == 1:
                between[0].height = round(thick + 0.5, 2)
                return True
    return False


def on_board_edge(plan: Plan, text: str) -> None:
    """ "Pushed onto the front edge of a 19 mm thick shelf": a clip with two jaws, open to the back.
    Everything else of the plan stays and sits on the front of the clip."""
    thick = said.board_edge(text)
    if thick is None or holds_board(plan, thick, text) or _jaws_fitted(plan, thick):
        return
    # Small models plan the board itself, too. It is no part of the part.
    board = {
        p.id for p in plan.pieces
        if _A_BOARD.search(p.id) and any(abs(size - thick) < 0.6 for size in dims(p))
        and all(c.into != p.id for c in plan.cuts)
    }  # fmt: skip
    rest = [p for p in plan.pieces if p.id not in board]
    if len(rest) > 9:
        return
    # A hole as wide as the board is thick was meant for the board. The clip has room for it.
    meant = {c.id for c in plan.cuts if c.kind != "screw_hole" and _as_wide(c, thick)}
    plan.cuts = [c for c in plan.cuts if c.id not in meant]
    for one in rest:
        if one.on in board or one is rest[0]:
            one.on = rest[0].id if one is not rest[0] else None
    gap = round(thick + 0.5, 2)
    plan.pieces = rest
    upright = len(rest) == 1 and not plan.cuts and _stands(rest[0], thick)
    clip, upper, lower = (free_name(plan, n) for n in ("clip", "upper_jaw", "lower_jaw"))
    more: dict[str, Any] = {}
    wide = 40.0
    if upright or not rest:
        wide = min(max([30.0, *(max(p.width, p.depth) for p in rest)]), 60.0) if rest else wide
    else:
        root = rest[0]
        wide = min(max(root.width, 20.0), 60.0)
        more = {"on": root.id, "side": "back", "place": "middle"}
    jaws = [
        piece(clip, "block", [wide, 4, gap], **more),
        piece(upper, "block", [wide, 39, 4], on=clip, side="top", place="front_edge"),
        piece(lower, "block", [wide, 39, 4], on=clip, side="bottom", place="front_edge"),
    ]
    if upright:
        # What stands up in the plan stands on the upper jaw.
        one = rest[0]
        thin = min(one.width, one.depth)
        # "19 mm thick" is said about the board, and not about what stands on it.
        one.width, one.depth = (4.0 if abs(thin - thick) < 0.6 else thin), 39.0
        one.on, one.side, one.place = upper, "top", "middle"
        plan.pieces = [*jaws, one]
    else:
        plan.pieces = [*rest, *jaws]
    rename_needs(plan, board | meant, clip)


def _stands(one: Piece, thick: float) -> bool:
    thin = min(one.width, one.depth) <= 0.3 * one.height
    return one.shape == "block" and thin and one.height > 1.5 * thick


__all__ = [
    "MANY_HOLES",
    "POINTED",
    "ROUND_ENDS",
    "cross_handle",
    "frame_around",
    "holds_board",
    "hole_at_one_end",
    "many_holes",
    "on_board_edge",
    "pointed_strip",
    "ring_is_open",
    "round_ends",
    "square_socket",
]
