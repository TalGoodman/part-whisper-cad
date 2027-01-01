"""Pieces that the words of the user leave no doubt about, added by our own code.

A small model often forgets one: the second bar of a T, the spout of a funnel, the rim of a bushing
or the raised edge of a shelf. It does not find them in a second try either. Each rule here stands
for a whole family of things, never for one object.
"""

from __future__ import annotations

import re

from part_whisper.ai import said
from part_whisper.ai.facts import Understanding
from part_whisper.ai.place import HEAD
from part_whisper.ai.plan import Cut, Piece, Plan
from part_whisper.ai.room import AXIS_OF, along_of, dims, face_axes, screw_for, set_dim

Sides = {0: ("left", "right"), 1: ("front", "back"), 2: ("bottom", "top")}


def piece(name: str, shape: str, size: list[float], **more: object) -> Piece:
    sizes = dict(zip(("width", "depth", "height"), size, strict=True))
    return Piece.model_validate({"id": name, "shape": shape, **sizes, **more})


def rename_needs(plan: Plan, gone: set[str], by: str) -> None:
    for need in plan.must_have:
        need.by = by if need.by in gone else need.by


# --------------------------------------------------------------------------- letters as shapes

LETTER_SHAPE = re.compile(
    r"\b([LTUH])[- ]?(?:shape|form|profil|winkel|bracket|plate|piece|stück)"
    r"|\b(?:in the shape of|shaped like|wie) an? ([LTUH])\b"
    r"|\b(cross|plus)(?:[- ]?shape|[- ]?form)|\b(kreuz)(?:form|förmig)",
    re.IGNORECASE,
)


def letter_of(text: str) -> str:
    match = LETTER_SHAPE.search(text)
    letter = next((group for group in match.groups() if group), "") if match else ""
    return "+" if len(letter) > 1 else letter.upper()


def letter_from_plate(plan: Plan, text: str) -> None:
    """One plate although the text wants a T, an L, a U or a cross: it is split into its bars."""
    letter = letter_of(text)
    if letter not in {"T", "L", "U", "+"} or not plan.pieces or _is_letter(plan, letter):
        return
    if len(plan.pieces) > 1:
        if not re.search(r"\bflat\b|\bflach", text, re.IGNORECASE) or len(plan.pieces) > 3:
            return
        if any(p.shape != "block" for p in plan.pieces):
            return
    plate = max(plan.pieces, key=lambda p: sorted(dims(p))[1] * sorted(dims(p))[2]).model_copy()
    for axis in range(3):
        # Small models name the thickness of a flat part, and then bars as thin as wires.
        flat = [v for v in dims(plate) if v <= 0.4 * max(dims(plate))]
        if len(flat) > 1 and dims(plate)[axis] == sorted(dims(plate))[1]:
            set_dim(plate, axis, max(dims(plate)))
            break
    if plate.shape != "block" or plate.inside != "solid":
        return
    sizes = dims(plate)
    thin = min(range(3), key=lambda i: sizes[i])
    a, b = (i for i in range(3) if i != thin)
    if sizes[thin] > 0.4 * min(sizes[a], sizes[b]):
        return
    holes = [c for c in plan.cuts if c.kind in {"screw_hole", "round_hole"}]
    if len(holes) != len(plan.cuts):
        return
    heads = [HEAD[screw_for(w)] + 4 for c in holes if c.kind == "screw_hole" for w in c.widths]
    wide = float(round(max([0.3 * min(sizes[a], sizes[b]), 15.0, *heads])))
    count = sum(max(c.count, len(c.widths)) for c in holes)
    for axis in (a, b):
        if not said.said_length(sizes[axis], text):
            sizes[axis] = max(sizes[axis], 3.2 * wide)
    first, second = list(sizes), list(sizes)
    low, high = Sides[b]
    more: list[Piece] = []
    if letter == "+":
        first[b], second[a] = wide, wide
        more = [piece("cross_bar", "block", second, on="bar", side="center")]
    elif letter == "T":
        first[a], first[b] = wide, sizes[b] - wide
        second[b] = wide
        more = [piece("cross_bar", "block", second, on="bar", side=high)]
    else:
        first[b] = wide
        second[a], second[b] = wide, sizes[b] - wide
        ends = Sides[a][: 1 if letter == "L" else 2]
        names = ("side_bar", "second_side_bar")
        more = [
            piece(name, "block", second, on="bar", side=high, place=f"{end}_edge")
            for name, end in zip(names, ends, strict=False)
        ]
    _ = low
    gone = {*(p.id for p in plan.pieces), *(cut.id for cut in holes)}
    plan.pieces = [piece("bar", "block", first), *more]
    face = Sides[thin][0 if thin == 1 else 1]
    plan.cuts = []
    left, bars = count, plan.pieces
    for index, bar in enumerate(reversed(bars)):
        share = -(-left // (len(bars) - index))
        left -= share
        if share:
            cut = {
                "id": f"{bar.id}_holes", "into": bar.id, "side": face, "kind": holes[0].kind,
                "widths": holes[0].widths[:1], "count": share,
                "arrange": "row" if share > 1 else "middle",
            }  # fmt: skip
            plan.cuts.append(Cut.model_validate(cut))
    rename_needs(plan, gone, "bar")


def _is_letter(plan: Plan, letter: str) -> bool:
    """The AI has made the bars itself: blocks in one plane, as many as the letter has."""
    bars = [p for p in plan.pieces if p.shape == "block"]
    if len(bars) != (3 if letter == "U" else 2) or len(bars) != len(plan.pieces):
        return False
    thin = {min(range(3), key=lambda i: dims(bar)[i]) for bar in bars}
    wide = all(sorted(dims(bar))[1] >= 10 for bar in bars)
    return len(thin) == 1 and wide and all(AXIS_OF.get(b.side, 3) not in thin for b in bars[1:])


# --------------------------------------------------------------------------- spouts and necks

_SPOUT = re.compile(r"\bspout|\bnozzle\b|\bfunnel|ausguss|tülle|trichter|משפך|זרבובית", re.IGNORECASE)
_SPOUT_NAME = re.compile(r"spout|neck|tube|nozzle|outlet|pipe|stem")


def spout(plan: Plan, text: str) -> None:
    """A cone that ends in a spout goes on as a tube at its narrow end."""
    cones = [p for p in plan.pieces if p.shape == "cone"]
    if not _SPOUT.search(text) or len(cones) != 1 or not cones[0].top_width:
        return
    cone = cones[0]
    if cone.inside != "open_both":
        cone.inside, cone.wall = "open_both", cone.wall or 2.0
    plan.cuts = [cut for cut in plan.cuts if not _SPOUT_NAME.search(cut.id)]
    others = [p for p in plan.pieces if p is not cone]
    for tube in others:
        ends = {"bottom": cone.width, "top": cone.top_width or 0}
        if tube.on == cone.id and tube.side in ends and tube.shape == "round":
            own, far = ends[tube.side], ends["top" if tube.side == "bottom" else "bottom"]
            if own > 2 * tube.width and far < own:
                # The spout sits at the narrow end, so the cone is turned around.
                cone.width, cone.top_width = cone.top_width or cone.width, cone.width
                cone.depth = cone.width
    if others:
        return
    narrow_top = (cone.top_width or 0) < cone.width
    width = min(cone.top_width or cone.width, cone.width)
    if width < 2:
        return
    wall = min(cone.wall or 2.0, 0.2 * width)
    side = "top" if narrow_top else "bottom"
    height = float(round(max(15.0, 0.5 * cone.height)))
    plan.pieces.append(
        piece("spout", "round", [width, width, height], on=cone.id, side=side, inside="open_both",
              wall=wall)
    )  # fmt: skip
    rename_needs(plan, {n.by for n in plan.must_have if _SPOUT_NAME.search(n.by)}, "spout")


# --------------------------------------------------------------------------- things in a hole

FOR_A_HOLE = re.compile(
    r"\b(?:for|into|in|covers?|fits?)\b (?:an? |the |my )?(?:[\w.,]+ ?)?(?:mm|cm|inch|\")"
    r"[\w ]{0,12} (?:hole|opening)\b|\bfür ein\w* [\w.,]+ ?mm[\w ]{0,8} ?(?:loch|öffnung)",
    re.IGNORECASE,
)
_OPEN = re.compile(
    r"\bopening|\bhole\b|\bcables?\b|\bbushing|\bgrommet|\bpass|öffnung|kabel|durchführung|buchse"
    r"|כבל|פתח",
    re.IGNORECASE,
)


def hole_to_fill(text: str) -> float | None:
    """ "For a 60 mm hole in a desk": the part goes into it."""
    match = FOR_A_HOLE.search(text)
    return next(iter(said.lengths_mm(match[0])), None) if match else None


def fits_hole(plan: Plan, size: float) -> bool:
    inner = [
        p for p in plan.pieces
        if p.goes_into == size or (p.shape == "round" and 0 < size - p.width <= 1.5)
    ]  # fmt: skip
    wider = [p for p in plan.pieces if min(p.width, p.depth) > size + 2]
    return bool(inner and wider)


def bushing(plan: Plan, text: str) -> None:
    """What sits in a hole has a body that goes in, and a wider rim that keeps it there."""
    size = hole_to_fill(text)
    if size is None or fits_hole(plan, size) or any(size in cut.widths for cut in plan.cuts):
        return
    if any(p.count > 1 for p in plan.pieces) or len(plan.pieces) > 3:
        return
    widths = [w for cut in plan.cuts for w in cut.widths if w < size - 6]
    rest = FOR_A_HOLE.sub(" ", text, count=1)
    named = [w for w in said.lengths_mm(rest) if w < size - 6]
    opening = next((w for w in widths if w in named), None) or next(iter(named), None)
    rim = round(size + max(10.0, 0.2 * size))
    gone = {p.id for p in plan.pieces} | {c.id for c in plan.cuts}
    plan.pieces = [
        piece("rim", "round", [rim, rim, 3]),
        piece("body", "round", [size, size, 15], on="rim", side="bottom", goes_into=size),
    ]
    plan.cuts = []
    if _OPEN.search(rest):
        width = opening or round(0.5 * size)
        for host in plan.pieces:
            cut = {"id": f"opening_{host.id}", "into": host.id, "side": "top",
                   "kind": "round_hole", "widths": [width]}  # fmt: skip
            plan.cuts.append(Cut.model_validate(cut))
    rename_needs(plan, gone, "rim")


# --------------------------------------------------------------------------- raised edges

_EDGE = re.compile(
    r"(?P<before>(?:[\w.,]+\s+){0,5}?)\b(?P<name>lip|edge|rim|ledge|border|kante|rand)\b"
    r"(?P<after>[^.;]{0,40})",
    re.IGNORECASE,
)
_RAISED = re.compile(r"\braised|\bhigh\b|\btall\b|\bupright|\bwith an?\b|hoh|erhöht", re.IGNORECASE)
_WHERE = re.compile(r"\b(front|back|left|right|vorne?|hinten|links|rechts)\b", re.IGNORECASE)
_SIDE_OF = {"vorn": "front", "vorne": "front", "hinten": "back", "links": "left", "rechts": "right"}
_LIP_NAME = re.compile(r"(?:^|_)(?:lip|edge|rim|ledge|border|stop|kerb|front|ridge)(?:_|$)")


def raised_edge(plan: Plan, text: str) -> None:
    """ "With a 10 mm high edge at the front": a strip on the front edge of the lying plate."""
    flat = [p for p in plan.pieces if p.shape == "block" and p.on is None and lies(p)]
    if not flat or any(_LIP_NAME.search(p.id) for p in plan.pieces if p.on):
        return
    board = flat[0]
    for match in _EDGE.finditer(text):
        where = _WHERE.search(match["after"]) or _WHERE.search(match["before"])
        if not where or not _RAISED.search(match["before"]):
            continue
        side = _SIDE_OF.get(where[1].lower(), where[1].lower())
        sizes = list(said.lengths_mm(match["before"]))
        high = sizes[0] if sizes else 10.0
        if board.height == high and said.times_said(high, text) == 1:
            board.height = 4.0
        axis = AXIS_OF[side]
        size = [board.width, board.depth, high]
        size[axis] = min(max(board.height, 3.0), 5.0)
        plan.pieces.append(
            piece("edge", "block", size, on=board.id, side="top", place=f"{side}_edge")
        )
        rename_needs(plan, {n.by for n in plan.must_have if _LIP_NAME.search(n.by)}, "edge")
        return


def lies(one: Piece) -> bool:
    return one.height == min(dims(one)) and one.height < 0.5 * min(one.width, one.depth)


def raised_edges(plan: Plan) -> None:
    """A lip in front of a shelf that is no higher than the shelf keeps nothing from falling."""
    pieces = {p.id: p for p in plan.pieces}
    for one in plan.pieces:
        parent = pieces.get(one.on or "")
        if parent is None or one.shape != "block" or parent.shape != "block" or one.count > 1:
            continue
        named = re.search(r"(?:^|_)(?:lip|edge|rim|ledge|border|kerb|stop)(?:_|$)", one.id)
        if not named or not lies(parent) or one.side not in {"front", "back", "left", "right"}:
            continue
        if one.place == "bottom_edge" and one.height > parent.height + 1:
            continue
        axis = AXIS_OF[one.side]
        one.place = f"{one.side}_edge"  # type: ignore[assignment]
        one.side = "top"
        if dims(one)[axis] > 0.3 * dims(parent)[axis]:
            set_dim(one, axis, max(3.0, min(parent.height, 6.0)))
        set_dim(one, 1 - axis, dims(parent)[1 - axis])


# --------------------------------------------------------------------------- walls on a floor

_WALL = re.compile(r"wall|side|plate|panel|back|front|upright")


def walls_on_floor(plan: Plan) -> None:
    """An upright wall that only touches the thin edge of a floor stands on it instead."""
    pieces = {p.id: p for p in plan.pieces}
    for one in plan.pieces:
        parent = pieces.get(one.on or "")
        if parent is None or one.shape != "block" or parent.shape != "block" or one.count > 1:
            continue
        beside = one.side in {"front", "back", "left", "right"}
        free = one.place in {"middle", "left_edge", "right_edge", "front_edge", "back_edge"}
        upright = one.height > 2.5 * parent.height and min(one.width, one.depth) < 0.3 * one.height
        if not beside or not free or not lies(parent) or not upright or not _WALL.search(one.id):
            continue
        axis = AXIS_OF[one.side]
        if dims(one)[axis] > dims(one)[1 - axis]:
            one.width, one.depth = one.depth, one.width
        one.place = f"{one.side}_edge"  # type: ignore[assignment]
        one.side = "top"


_WALL_WORDS = re.compile(
    r"\b(?:for|on|to|at|against) (?:the |a |my )?wall\b|wall[- ]?mount|\ban die wand|\bfür die wand"
    r"|an der wand|לקיר|על הקיר",
    re.IGNORECASE,
)


def wall_plate(plan: Plan, text: str) -> None:
    """A shelf on a wall is screwed on through an upright plate, not through its own long depth."""
    if not _WALL_WORDS.search(text):
        return
    pieces = {p.id: p for p in plan.pieces}
    for cut in plan.cuts:
        host = pieces[cut.into]
        if cut.kind != "screw_hole" or not lies(host) or host.shape != "block":
            continue
        through = dims(host)[AXIS_OF[cut.side]]
        alone = len(plan.pieces) == 1
        if (cut.side in {"top", "bottom"} and alone) or (cut.side not in {"top", "bottom"}
                                                         and through < 25):  # fmt: skip
            continue
        upright = [p for p in plan.pieces if p.shape == "block" and p.depth < 0.4 * p.height
                   and p.place == "back_edge"]  # fmt: skip
        if upright:
            wall = upright[0]
        else:
            high = max(25.0, 2 * HEAD[screw_for(cut.widths[0])] + 8)
            thick = min(max(host.height, 3.0), 5.0)
            wall = piece("wall_plate", "block", [host.width, thick, high], on=host.id, side="top",
                         place="back_edge")  # fmt: skip
            plan.pieces.append(wall)
        cut.into, cut.side, cut.depth, cut.from_edge = wall.id, "front", None, None
        return


# --------------------------------------------------------------------------- caps


def cap(plan: Plan, facts: Understanding, text: str, square: bool) -> None:
    """A cap is closed at one end and goes over the thing, or into it."""
    capped = re.search(r"\b(?:cap|lid|cover|kappe|deckel)\b|מכסה|כיפה", text, re.IGNORECASE)
    if not capped or any(p.goes_into for p in plan.pieces):
        return
    hollow = [p for p in plan.pieces if p.inside != "solid"]
    main = hollow[0] if hollow else plan.pieces[0]
    if square and main.shape == "round" and len(plan.pieces) == 1:
        main.shape = "block"
    later = text[capped.end() :]
    thing = re.search(r"\b(?:for|over|on|onto|für|auf)\b|(?<!\w)ל", later, re.IGNORECASE)
    if main.inside == "open_both" and not re.search(r"\bopen\b|\bhole|loch|offen", text, re.I):
        main.inside = "open_bottom"
    if not thing or _OWN.search(later) or any(p.thing_inside for p in plan.pieces):
        return
    sizes = said.lengths_mm(later[thing.end() :])
    across = [i for i in range(3) if i != along_of(main)]
    wide = [dims(main)[i] for i in across]
    if not sizes:
        return
    around = max(sizes)
    near = min(wide) <= around + 8 and max(wide) >= around - 8
    if len(plan.pieces) == 1 and near and abs(wide[0] - wide[1]) < 0.02 * wide[0] + 2:
        main.inside, main.thing_inside = "open_bottom", around
        for axis in across:
            set_dim(main, axis, around + 5)
        plan.cuts = [cut for cut in plan.cuts if cut.kind != "rectangle" and cut.count == 1
                     and cut.widths[0] < 0.6 * around]  # fmt: skip
        if main.height < 10 and not said.said_length(main.height, text):
            main.height = 14.0


_OWN = re.compile(r"\b(?:cap|lid|cover) (?:is|should be|has)\b|\bits own\b", re.IGNORECASE)


# --------------------------------------------------------------------------- screws in plates


def holes_in_large_faces(plan: Plan) -> None:
    """Screws don't go through the 3 mm edge of a plate, they go through the plate."""
    pieces = {p.id: p for p in plan.pieces}
    for cut in plan.cuts:
        host = pieces[cut.into]
        sizes = dims(host)
        thin = min(range(3), key=lambda i: sizes[i])
        normal = AXIS_OF[cut.side]
        a, b = face_axes(cut.side)
        flat = host.shape == "block" and sizes[thin] < 0.35 * sorted(sizes)[1]
        if cut.kind != "screw_hole" or not flat or normal == thin or thin not in {a, b}:
            continue
        if sizes[thin] < max(cut.widths) + 5:
            cut.side = Sides[thin][0 if thin == 1 else 1]  # type: ignore[assignment]


__all__ = [
    "bushing", "cap", "fits_hole", "hole_to_fill", "holes_in_large_faces", "letter_from_plate",
    "letter_of", "raised_edge", "raised_edges", "spout", "wall_plate", "walls_on_floor",
]  # fmt: skip
