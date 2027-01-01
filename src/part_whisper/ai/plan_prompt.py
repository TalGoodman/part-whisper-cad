"""The instructions for a plan by pieces, with its examples. See plan.py."""

from __future__ import annotations

from typing import Any

from part_whisper.ai.facts import Understanding, checked_sizes, said_count
from part_whisper.ai.prompts import DATA_RULE, clean, compact
from part_whisper.ai.schemas import slim

PLAN = f"""You plan one solid part as JSON. You name its pieces and where each one sits. A program \
works out every position, so you never write coordinates. {DATA_RULE}

All sizes are in mm. width = x, left to right. depth = y, front to back. height = z, up. The user \
stands in front. A part on a wall has the wall at its back.

idea: how the thing is used, what it must do for that, and which pieces do it. Two short sentences.
must_have: what makes this thing what it is, and every wish of the text. For each one, "by" names \
the piece or cut that does it. Every name in "by" must be a piece or a cut below.
pieces: simple solids that are joined to one part. The first one has "on": null.
- shape: block. round = disc, rod or tube. cone = gets wider or narrower: width at the bottom, \
top_width at the top. hexagon: width across the flats. wedge = slope, full height at the back, \
zero at the front. point = flat piece that ends in a tip. rib = triangle that stiffens the corner \
between the piece it sits on and another one.
- width, depth, height: outer size. A rod that sticks out to the front is long in depth, such as \
12 x 45 x 12.
- on, side, place: the piece it sits on, the side of that piece, and the edge of that side with \
which it is flush. Side "inside" = stands on the floor of a hollow piece. Side "center" = crosses \
it in its middle.
- inside: leave it out for a solid piece. open_top (cup, tray), open_bottom (cap, lid), open_both \
(tube, sleeve, ring, funnel). wall = wall thickness.
- thing_inside: width of the thing that this hollow piece goes around, such as the tube under a \
cap. goes_into: width of the opening that this piece is put into. The program adds the play.
- count, arrange, spacing: several equal pieces as row, two_sides, corners, circle or grid. \
spacing = distance between their centers.
cuts: what is taken away from a piece.
- into, side: the piece, and the side where the tool enters.
- kind: round_hole. screw_hole, widths [4] for M4. slot = long hole with round ends. rectangle. \
groove = channel over the whole side.
- widths: one number for all, or one for each if they differ. length: of a slot or rectangle. \
depth: only if it does not go all the way through.
- count, arrange: middle, row, two_sides = left and right, corners, circle, grid. spacing = \
distance between centers, for circle its diameter. from_edge = center to the edge.
- open_at: the edge where a slot is open, so that a thing can be pushed in from there.
- for_thing: true if a thing of exactly this width goes in.
cannot: wishes that need letters, pictures, threads, gear teeth or moving parts. They can't be made.

Rules:
- Every piece and every cut of the thing must be there. One block alone is hardly ever enough.
- What holds something upright needs a wide foot and an upright piece. What carries a hanging \
thing needs an arm with a raised tip. What hangs over an edge needs a piece in front of it, one \
above it and one behind it. Things that are pushed in need slots that are open at one edge.
- Use every size of the text unchanged. Choose usual sizes for the rest: plates 3 to 5 mm, walls 2 \
to 3 mm.
- Make only what the thing needs. Screw holes only where the thing is screwed on. No roundings.
"""


def _piece(
    name: str, shape: str, size: tuple[float, float, float], on: str | None = None,
    side: str = "top", place: str = "middle", **more: Any,
) -> dict[str, Any]:  # fmt: skip
    width, depth, height = size
    sizes = {"width": width, "depth": depth, "height": height}
    return {"id": name, "shape": shape, **sizes, "on": on, "side": side, "place": place, **more}


def _cut(
    name: str, into: str, side: str, kind: str, widths: list[float], **more: Any
) -> dict[str, Any]:
    start: dict[str, Any] = {"id": name, "into": into, "side": side, "kind": kind, "widths": widths}
    order = ("length", "depth", "count", "arrange", "spacing", "from_edge", "open_at", "for_thing")
    usual = {"count": 1, "arrange": "middle"}
    return start | {key: (usual | more)[key] for key in order if key in usual | more}


def _plan(
    idea: str, needs: dict[str, str], pieces: list[dict[str, Any]], *cuts: dict[str, Any],
    cannot: tuple[str, ...] = (),
) -> dict[str, Any]:  # fmt: skip
    must_have = [{"what": what, "by": by} for what, by in needs.items()]
    return {
        "idea": idea, "must_have": must_have, "pieces": pieces, "cuts": list(cuts),
        "cannot": list(cannot),
    }  # fmt: skip


PLAN_EXAMPLES: list[tuple[str, dict[str, Any]]] = [
    (
        "coat rail, board 300 mm wide with four pegs, with our logo",
        _plan(
            "It is screwed to a wall and coats hang on pegs in front. A board carries the pegs.",
            {"board 300 mm wide": "board", "four pegs": "pegs",
             "screwed to the wall": "screw_holes"},
            [
                _piece("board", "block", (300, 8, 60)),
                _piece("pegs", "round", (12, 45, 12), "board", "front", count=4, arrange="row"),
            ],
            _cut("screw_holes", "board", "front", "screw_hole", [4], count=2, arrange="two_sides"),
            cannot=("logo",),
        ),
    ),
    (
        "wall holder for a garden hose nozzle with a 22 mm neck",
        _plan(
            "The neck is pushed from the front into an open slot of a shelf. A plate at its back "
            "is screwed to the wall.",
            {"carries the nozzle": "shelf", "neck 22 mm": "neck_slot", "sits at the wall":
             "wall_plate", "fixed": "screw_holes"},
            [
                _piece("shelf", "block", (60, 60, 5)),
                _piece("wall_plate", "block", (60, 5, 50), "shelf", "top", "back_edge"),
            ],
            _cut("neck_slot", "shelf", "top", "slot", [22], length=40, open_at="front",
                 for_thing=True),
            _cut("screw_holes", "wall_plate", "front", "screw_hole", [4], count=2,
                 arrange="two_sides"),
        ),
    ),
    (
        "napkin holder, 140 mm wide",
        _plan(
            "Napkins stand between two upright walls. A wide foot joins the walls and keeps it "
            "from tipping over.",
            {"stands by itself": "foot", "holds from the front": "front_wall", "holds from behind":
             "back_wall"},
            [
                _piece("foot", "block", (140, 60, 4)),
                _piece("front_wall", "block", (140, 4, 60), "foot", "top", "front_edge"),
                _piece("back_wall", "block", (140, 4, 90), "foot", "top", "back_edge"),
            ],
        ),
    ),
    (
        "necklace stand, 250 mm high",
        _plan(
            "Necklaces hang over a bar at the top. A post carries the bar, and a wide round foot "
            "keeps it upright.",
            {"does not tip over": "foot", "250 mm high": "post", "necklaces hang on it": "bar"},
            [
                _piece("foot", "round", (110, 110, 8)),
                _piece("post", "round", (16, 16, 237), "foot", "top"),
                _piece("bar", "round", (150, 10, 10), "post", "top"),
            ],
        ),
    ),
    (
        "hook for a flower pot that hangs over a 20 mm thick fence board",
        _plan(
            "A bridge lies on the board, with a plate behind it and one in front. The pot hangs on "
            "an arm with a raised tip.",
            {"room for 20 mm": "bridge", "can't slip off": "back_plate", "sits in front":
             "front_plate", "carries the pot": "arm", "pot stays on": "tip"},
            [
                _piece("front_plate", "block", (30, 4, 90)),
                _piece("bridge", "block", (30, 20.5, 4), "front_plate", "back", "top_edge"),
                _piece("back_plate", "block", (30, 4, 40), "bridge", "back", "top_edge"),
                _piece("arm", "block", (30, 35, 6), "front_plate", "front", "bottom_edge"),
                _piece("tip", "block", (30, 5, 12), "arm", "top", "front_edge"),
            ],
        ),
    ),
    (
        "lamp shade holder: a cone from 40 to 90 mm, on a sleeve for a 28 mm pipe",
        _plan(
            "The sleeve goes over the pipe. The cone above it opens upward, and both are open "
            "from end to end.",
            {"cone 40 to 90 mm": "cone", "goes over the 28 mm pipe": "sleeve"},
            [
                _piece("cone", "cone", (40, 40, 50), top_width=90, inside="open_both", wall=2),
                _piece("sleeve", "round", (33, 33, 25), "cone", "bottom", inside="open_both",
                       wall=2,
                       thing_inside=28),
            ],
        ),
    ),
    (
        "flat plus-shaped plate for two crossing slats, 4 mm thick, eight screws",
        _plan(
            "Two flat bars cross in the middle. Each bar lies on one slat and has four holes.",
            {"bar along one slat": "bar", "bar along the other": "cross_bar", "eight screws: four":
             "bar_holes", "and four": "cross_holes"},
            [
                _piece("bar", "block", (120, 30, 4)),
                _piece("cross_bar", "block", (30, 120, 4), "bar", "center"),
            ],
            _cut("bar_holes", "bar", "top", "screw_hole", [4], count=4, arrange="row"),
            _cut("cross_holes", "cross_bar", "top", "screw_hole", [4], count=4, arrange="row"),
        ),
    ),
    (
        "inner corner brace for a wooden crate, three plates of 50 x 50 mm",
        _plan(
            "Three plates meet in one corner at right angles: one lies, one stands at its back and "
            "one at its left.",
            {"lies on the bottom": "floor", "rear wall": "back_wall", "side wall": "left_wall"},
            [
                _piece("floor", "block", (50, 50, 4)),
                _piece("back_wall", "block", (50, 4, 46), "floor", "top", "back_edge"),
                _piece("left_wall", "block", (4, 50, 46), "floor", "top", "left_edge"),
            ],
        ),
    ),
    (
        "corner connector for three 10 mm tubes, 15 mm deep",
        _plan(
            "Three tubes are pushed into a block from the left, from the front and from above. It "
            "must be thicker than the tubes.",
            {"joins the tubes": "hub", "tube from the left": "left_socket", "tube from the front":
             "front_socket", "tube from above": "top_socket"},
            [_piece("hub", "block", (28, 28, 28))],
            _cut("left_socket", "hub", "left", "round_hole", [10], depth=15, for_thing=True),
            _cut("front_socket", "hub", "front", "round_hole", [10], depth=15, for_thing=True),
            _cut("top_socket", "hub", "top", "round_hole", [10], depth=15, for_thing=True),
        ),
    ),
    (
        "rest for six paint brushes with 8 mm handles",
        _plan(
            "The brushes lie in notches that are open at the top of an upright wall. A foot keeps "
            "the wall from tipping over.",
            {"carries the brushes": "wall", "six open places": "notches",
             "stands by itself": "foot"},
            [
                _piece("foot", "block", (110, 50, 4)),
                _piece("wall", "block", (110, 6, 35), "foot", "top"),
            ],
            _cut("notches", "wall", "front", "slot", [8], length=12, count=6, arrange="row",
                 open_at="top", for_thing=True),
        ),
    ),
    (
        "box for punches of 8, 10 and 14 mm and one tray for small parts next to them",
        _plan(
            "The punches stand in three holes of a block. A hollow box beside it holds the small "
            "parts.",
            {"punches 8, 10 and 14 mm": "punch_holes", "carries them": "block",
             "small parts": "tray"},
            [
                _piece("block", "block", (90, 40, 25)),
                _piece("tray", "block", (60, 40, 25), "block", "right", "bottom_edge",
                       inside="open_top", wall=2),
            ],
            _cut("punch_holes", "block", "top", "round_hole", [8, 10, 14], depth=20, count=3,
                 arrange="row", for_thing=True),
        ),
    ),
]  # fmt: skip


def plan_schema() -> dict[str, Any]:
    from part_whisper.ai.plan import Plan

    schema = slim(Plan, answer_all=True)
    pieces, cuts = schema["$defs"]["Piece"], schema["$defs"]["Cut"]
    pieces["required"] = ["id", "shape", "width", "depth", "height", "on", "side", "place"]
    cuts["required"] = ["id", "into", "side", "kind", "widths", "count", "arrange"]
    return schema


def plan_system() -> str:
    parts = [PLAN]
    for message, answer in PLAN_EXAMPLES:
        parts.append(f"\nExample: {message}\n{compact(answer)}\n")
    return "".join(parts)


def plan_task(
    facts: Understanding, text: str, answers: dict[str, str], known: list[str] | None = None
) -> str:
    """The user's words, the sizes that our code has checked, and standards that it knows."""
    lines = [f"<user>{text}</user>", f"In English: {facts.task}"]
    for size in checked_sizes(facts, text):
        unit = "degrees" if size.unit == "deg" else "mm"
        lines.append(f"- {size.of}: {size.mm:g} {unit}")
    for screws in facts.screws:
        count = said_count(screws, text)
        lines.append(f"- {f'{count} holes' if count else 'holes'} for {screws.size} screws")
    if facts.load:
        load = facts.load
        lines.append(f"- load: {load.value:g} {load.unit}, {load.direction}")
    if facts.max_size:
        box = facts.max_size
        lines.append(f"- must fit into {box.x:g} x {box.y:g} x {box.z:g} {box.unit}")
    lines += [f"- {clean(about)}: {clean(answer)}" for about, answer in answers.items()]
    lines += [f"- standard: {text}" for text in known or []]
    return "\n".join([*lines, "Plan this part."])
