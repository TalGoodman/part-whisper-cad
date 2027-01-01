"""Pieces that the words of the user leave no doubt about, added by our own code.

A small model often forgets one: the second bar of a T, the spout of a funnel, the rim of a bushing
or the raised edge of a shelf. It does not find them in a second try either. Each rule here stands
for a whole family of things, never for one object.
"""

from __future__ import annotations

import re

from part_whisper.ai import said
from part_whisper.ai.facts import Understanding
from part_whisper.ai.guard import free_name
from part_whisper.ai.place import HEAD
from part_whisper.ai.plan import Cut, Piece, Plan
from part_whisper.ai.room import (
    AXIS_OF,
    along_of,
    dims,
    face_axes,
    is_height_of_a_piece,
    screw_for,
    set_dim,
)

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
    r"|\b(?:in the shape of|shaped like) an? (cross|plus)\b"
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
    if letter in {"U", "L"} and not re.search(r"\bflat\b|\bflach|\bplate\b", text, re.IGNORECASE):
        return  # a U-shaped holder can also stand upright, which only the AI can tell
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
    alike = len({(c.kind, *c.widths[:1]) for c in holes}) < 2 and all(
        len(set(c.widths)) == 1 for c in holes
    )
    if len(holes) != len(plan.cuts) or not alike:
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

_SPOUT = re.compile(
    r"\bspout|\bnozzle\b|\bfunnel|ausguss|tülle|trichter|משפך|זרבובית", re.IGNORECASE
)
_FUNNEL = re.compile(r"\bfunnel|trichter|משפך", re.IGNORECASE)
_SPOUT_NAME = re.compile(r"spout|neck|tube|nozzle|outlet|pipe|stem")


def spout(plan: Plan, text: str) -> None:
    """A cone that ends in a spout goes on as a tube at its narrow end."""
    cones = [p for p in plan.pieces if p.shape == "cone"]
    asked = _SPOUT.search(text)
    if not asked or len(cones) != 1 or not cones[0].top_width:
        return
    if re.search(
        r"\b(?:for|under|für) (?:an?|the|my|ein\w*) (?:\w+ )?$", text[: asked.start()], re.I
    ):
        return  # a holder for a funnel is none
    cone = cones[0]
    if cone.inside != "open_both" and _FUNNEL.search(text):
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
    name = free_name(plan, "spout")
    plan.pieces.append(
        piece(name, "round", [width, width, height], on=cone.id, side=side, inside="open_both",
              wall=wall)
    )  # fmt: skip
    rename_needs(plan, {n.by for n in plan.must_have if _SPOUT_NAME.search(n.by)}, name)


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


def fits_hole(plan: Plan, size: float, needs_body: bool = True) -> bool:
    inner = [
        p for p in plan.pieces
        if p.goes_into == size or (p.shape == "round" and 0 < size - p.width <= 1.5)
    ]  # fmt: skip
    wider = [p for p in plan.pieces if min(p.width, p.depth) > size + 2]
    return bool(wider) and (bool(inner) or not needs_body)


GOES_IN = re.compile(
    r"\bgrommets?\b|\bbushings?\b|\bplugs?\b|\bstoppers?\b|\bsleeves?\b|\binserts?\b|\bbungs?\b"
    r"|durchführung|kabeldurchlass|buchse|stopfen|stöpsel|hülse|פקק|שרוול|מעבר כבל",
    re.IGNORECASE,
)


def bushing(plan: Plan, text: str) -> None:
    """What sits in a hole has a body that goes in, and a wider rim that keeps it there."""
    size = hole_to_fill(text)
    if size is None or fits_hole(plan, size) or any(size in cut.widths for cut in plan.cuts):
        return
    if any(p.count > 1 for p in plan.pieces) or len(plan.pieces) > 3:
        return
    if not GOES_IN.search(text) or any(cut.kind == "screw_hole" for cut in plan.cuts):
        return  # a plate that only covers the hole is right as it is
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
        # A hole that goes through the rim goes on through the body below it.
        cut = {"id": "opening", "into": "rim", "side": "top", "kind": "round_hole",
               "widths": [width]}  # fmt: skip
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
        if sizes and board.height == high and said.times_said(high, text) == 1:
            board.height = 4.0
        axis = AXIS_OF[side]
        size = [board.width, board.depth, high]
        size[axis] = min(max(board.height, 3.0), 5.0)
        name = free_name(plan, "edge")
        plan.pieces.append(
            piece(name, "block", size, on=board.id, side="top", place=f"{side}_edge")
        )
        rename_needs(plan, {n.by for n in plan.must_have if _LIP_NAME.search(n.by)}, name)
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


def walls_along_edges(plan: Plan) -> None:
    """A thin wall at the front edge runs along this edge. Small models often turn it around, and
    then it stands across the middle."""
    pieces = {p.id: p for p in plan.pieces}
    for one in plan.pieces:
        parent = pieces.get(one.on or "")
        side = one.place.removesuffix("_edge")
        if parent is None or one.shape != "block" or one.count > 1 or one.side != "top":
            continue
        if not one.place.endswith("_edge") or AXIS_OF.get(side) not in (0, 1):
            continue
        axis = AXIS_OF[side]
        thick, long = dims(one)[1 - axis], dims(one)[axis]
        turned = thick < 0.3 * long and long >= 0.9 * dims(parent)[axis]
        if turned and long <= dims(parent)[1 - axis] + 0.01:
            one.width, one.depth = one.depth, one.width


def flat_base(plan: Plan, text: str) -> None:
    """ "120 mm high" for a foot with a wall on it: the wall reaches that height, not the foot."""
    heights = {mm for name, mm in said.named_sizes(text) if name == "height"}
    if len(heights) != 1 or is_height_of_a_piece(text):
        return
    high = next(iter(heights))
    for base in plan.pieces:
        walls = [p for p in plan.pieces if p.on == base.id and p.side == "top"]
        tall = [w for w in walls if 0.75 * high <= w.height <= high + 0.01]
        thin = [w for w in tall if min(w.width, w.depth) <= 0.2 * w.height]
        if base.on is None and base.shape == "block" and abs(base.height - high) < 0.01 and thin:
            base.height = 5.0
            for wall in tall:
                wall.height = high - base.height


_CLAMPS = re.compile(
    r"\bclamp\w*|\b(?:set|grub|lock(?:ing)?|thumb) ?screws?\b|\btighten\w*"
    r"|klemm\w*|maden\w*|feststell\w*"
    r"|בורג הידוק",
    re.IGNORECASE,
)


def holes_in_the_foot(plan: Plan, text: str) -> None:
    """Screws that come from above go through the foot beside the block, not through the block. A
    screw that clamps something stays in the block."""
    if _CLAMPS.search(text):
        return
    pieces = {p.id: p for p in plan.pieces}
    for cut in plan.cuts:
        host = pieces[cut.into]
        foot = pieces.get(host.on or "")
        if cut.kind != "screw_hole" or cut.side not in {"top", "bottom"} or foot is None:
            continue
        flat = foot.on is None and foot.shape in {"block", "round"} and lies(foot)
        bored = any(c.into == host.id and c.kind != "screw_hole" for c in plan.cuts)
        held = any(c.into == foot.id and c.kind == "screw_hole" for c in plan.cuts)
        clamps = _CLAMPS.search(cut.id.replace("_", " "))
        if (
            host.side == "top"
            and flat
            and bored
            and foot.inside == "solid"
            and not held | bool(clamps)
        ):
            cut.into, cut.side, cut.depth = foot.id, "top", None


def boards(plan: Plan, text: str) -> None:
    """A board on a wall has a face. Small models give it the height of its own thickness."""
    for one in plan.pieces:
        fronts = [p for p in plan.pieces if p.on == one.id and p.side in {"front", "back"}]
        fronts += [c for c in plan.cuts if c.into == one.id and c.side in {"front", "back"}]
        named = re.search(r"board|plate|wall|panel|rail", one.id)
        flat = one.shape == "block" and max(one.depth, one.height) < 0.2 * one.width
        low = one.on is None and one.height < 25 and not said.said_length(one.height, text)
        if named and flat and fronts and low:
            one.height = 40.0


# --------------------------------------------------------------------------- walls in a corner

_THREE_WALLS = re.compile(
    r"\b(?:three|3|drei)\b[^.]{0,30}\b(?:walls?|plates?|sides?|panels?|faces?|wände|platten|seiten)\b"
    r"[^.]{0,60}\b(?:meet|join|corner|right angle|ecke|rechten winkel|treffen)"
    r"|שלוש[^.]{0,30}(?:דפנות|קירות|פלטות)",
    re.IGNORECASE,
)


def corner_of_walls(plan: Plan, text: str) -> None:
    """Three walls that meet in one corner. Small models plan thin sticks, or a fourth wall."""
    blocks = [p for p in plan.pieces if p.shape == "block" and p.inside == "solid"]
    if not _THREE_WALLS.search(text) or len(blocks) != len(plan.pieces) or plan.cuts:
        return
    if not 2 <= len(blocks) <= 4 or any(p.count > 1 for p in blocks):
        return
    thick = min(min(dims(p)) for p in blocks)
    long = [max(dims(p)[axis] for p in blocks) for axis in range(3)]
    if thick > 0.3 * min(long):
        return
    gone = {p.id for p in blocks}
    upright = max(long[2] - thick, thick)
    plan.pieces = [
        piece("floor", "block", [long[0], long[1], thick]),
        piece("back_wall", "block", [long[0], thick, upright],
              on="floor", side="top", place="back_edge"),
        piece("side_wall", "block", [thick, long[1], upright],
              on="floor", side="top", place="left_edge"),
    ]  # fmt: skip
    rename_needs(plan, gone, "floor")


# --------------------------------------------------------------------------- arms around a hub


def arms_around(plan: Plan) -> None:
    """Four arms in a circle around a block: one on each of its sides, with its own holes."""
    pieces = {p.id: p for p in plan.pieces}
    for arm in list(plan.pieces):
        hub = pieces.get(arm.on or "")
        if hub is None or arm.count != 4 or arm.arrange != "circle" or hub.shape != "block":
            continue
        cuts = [c for c in plan.cuts if c.into == arm.id]
        room = len(plan.pieces) + 3 <= 12 and len(plan.cuts) + 3 * len(cuts) <= 12
        level = any(c.side not in {"top", "bottom"} for c in cuts)
        upright = arm.height > 1.5 * max(arm.width, arm.depth)
        upright = upright or (arm.side in {"top", "bottom"} and not level)
        if arm.shape != "block" or upright or not room or any(p.on == arm.id for p in plan.pieces):
            continue
        normals = [AXIS_OF[c.side] for c in cuts if c.side not in {"top", "bottom"}]
        along = normals[0] if normals else max((0, 1), key=lambda i: dims(arm)[i])
        long, across = dims(arm)[along], dims(arm)[1 - along]
        new, new_cuts = [], []
        for side in ("front", "right", "back", "left"):
            size = [across, long] if AXIS_OF[side] == 1 else [long, across]
            new.append(
                piece(f"{side}_arm", "block", [*size, arm.height],
                      on=hub.id, side=side, place="middle")
            )  # fmt: skip
            for index, cut in enumerate(cuts):
                outer = cut.side not in {"top", "bottom"}
                name = f"{side}_{cut.id[:30]}{index or ''}"
                changes = {"id": name, "into": f"{side}_arm", "side": side if outer else cut.side}
                new_cuts.append(cut.model_copy(update=changes))
        for axis in (0, 1):
            set_dim(hub, axis, max(min(dims(hub)[axis], 1.5 * across), across))
        gone = {arm.id, *(c.id for c in cuts)}
        place = plan.pieces.index(arm)
        plan.pieces[place : place + 1] = new
        plan.cuts = [c for c in plan.cuts if c.id not in gone] + new_cuts
        rename_needs(plan, gone, "front_arm")


# --------------------------------------------------------------------------- over an edge


def clasp(plan: Plan, text: str) -> None:
    """ "Hangs over a 40 mm thick door": a bridge as deep as that, with a plate down on each "
    "side."""
    thick = goes_around(plan, text)
    root = plan.pieces[0]
    if thick is None or root.shape != "block" or root.inside != "solid":
        return
    flat = re.compile(r"plate|wall|back|front|leg|flap|lip|drop|side")
    bars = [p for p in plan.pieces if p.shape == "block" and flat.search(p.id)]
    wide = max([p.width for p in (root, *bars) if p.width >= p.depth] or [root.width])
    wide = wide if said.said_length(wide, text) else min(max(wide, 20.0), 120.0)
    gone = {p.id for p in bars if p is not root and not any(c.into == p.id for c in plan.cuts)}
    kept = [p for p in plan.pieces if p is not root and p.id not in gone]
    if any(p.id in {"bridge", "front_plate", "back_plate"} for p in kept):
        return
    plates = []
    for side in ("front", "back"):
        found = [max(p.depth, p.height) for p in bars if side in p.id]
        drop = min(max([30.0, *(v for v in found if v > 15)]), 120.0)
        plates.append(
            piece(f"{side}_plate", "block", [wide, 5, drop + 5],
                  on="bridge", side=side, place="top_edge")
        )  # fmt: skip
    for one in kept:
        # What was on the bridge or a plate goes to the front, where people reach it.
        if one.on in {root.id, *gone}:
            one.on, one.side, one.place = "front_plate", "front", "bottom_edge"
            if one.depth < 15 and one.height > one.depth:
                one.depth, one.height = one.height, one.depth
    plan.pieces = [piece("bridge", "block", [wide, thick + 1, 5]), *plates, *kept]
    for cut in plan.cuts:
        cut.into = "front_plate" if cut.into in {root.id, *gone} else cut.into
    rename_needs(plan, {root.id, *gone}, "bridge")
    if HOOK.search(text) and not kept:
        plan.pieces.append(
            piece("hook_arm", "block", [min(wide, 20.0), 30, 6],
                  on="front_plate", side="front", place="bottom_edge")
        )  # fmt: skip


HOOK = re.compile(r"\bhooks?\b|haken\b|(?<!\w)ו?וו(?:ים)?(?!\w)", re.IGNORECASE)


def hook_tip(plan: Plan, text: str) -> None:
    """An arm that sticks out holds no bag. A hook has a tip that goes up at its end."""
    if not HOOK.search(text):
        return
    carried = {p.on for p in plan.pieces}
    pieces = {p.id: p for p in plan.pieces}
    for tip in plan.pieces:
        # A tip as deep as its arm leaves no room for what hangs on the hook.
        arm = pieces.get(tip.on or "")
        ends = tip.side == "top" and tip.place == "front_edge" and re.search("tip|lip|hook", tip.id)
        if arm is None or not ends or arm.side != "front" or tip.depth < 0.4 * arm.depth:
            continue
        if not said.said_length(arm.depth, text):
            arm.depth = max(arm.depth, 30.0)
        tip.depth = min(tip.depth, 5.0, 0.3 * arm.depth)
    for arm in list(plan.pieces):
        free = arm.side == "front" and arm.shape == "block" and arm.id not in carried
        named = re.search(r"hook|arm|haken", arm.id)
        flat = arm.depth >= 1.2 * arm.height
        if not (named and free and flat and arm.on) or arm.count > 1 or len(plan.pieces) > 10:
            continue
        if arm.depth < 30 and not said.said_length(arm.depth, text):
            arm.depth = 30.0  # room for a strap behind the tip
        thick = max(3.0, min(arm.height, 6.0))
        name = free_name(plan, "tip")
        high = float(round(max(12.0, min(0.5 * arm.depth, 25.0))))
        plan.pieces.append(
            piece(name, "block", [arm.width, thick, high],
                  on=arm.id, side="top", place="front_edge")
        )  # fmt: skip


_WALL_WORDS = re.compile(
    r"\b(?:for|on|to|at|against) (?:the |a |my )?wall\b|wall[- ]?(?:mount|holder|hook|bracket|rack)"
    r"|wandhalter|\ban die wand|\bfür die wand"
    r"|an der wand|לקיר|על הקיר",
    re.IGNORECASE,
)


_FLAT_THING = re.compile(
    r"\bflat\b|\bboards?\b|\bpanels?\b|\bplates?\b|\bsigns?\b|\bcovers?\b|\bframes?\b|flach|platte"
    r"|schild|tafel|לוח|פלטה|שלט",
    re.IGNORECASE,
)
_A_SHELF = re.compile(r"\bshel(?:f|ves)\b|\bledge\b|regal|ablage|מדף", re.IGNORECASE)
_AFTER_THE_NAME = re.compile(
    r"[,.;:]|\b(?:for|with|on|over|that|which|to|für|mit|auf|an|über)\b", re.IGNORECASE
)


def _name_of(text: str) -> str:
    """ "A flat tool board for the wall" -> "A flat tool board" """
    return _AFTER_THE_NAME.split(text, maxsplit=1)[0]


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
        # Tools hang through the holes of a shelf, so its screws need another plate.
        held = any(
            c.into == host.id
            and (
                c.open_at != "none" or (c.kind == "round_hole" and max(c.count, len(c.widths)) > 1)
            )
            for c in plan.cuts
        )
        name = _name_of(text)
        if len(plan.pieces) == 1 and _FLAT_THING.search(name) and not _A_SHELF.search(name):
            continue  # a board that lies flat on the wall
        alone = len(plan.pieces) == 1 and not held
        lip = any(_LIP_NAME.search(p.id) for p in plan.pieces if p.on == host.id)
        # A plate with pegs that is planned lying on its back is right as it is.
        from_above = cut.side in {"top", "bottom"}
        if (alone or not (lip or held)) if from_above else through < 25:
            continue
        upright = [p for p in plan.pieces if p.shape == "block" and p.depth < 0.4 * p.height
                   and p.place == "back_edge"]  # fmt: skip
        if upright:
            wall = upright[0]
        else:
            high = max(25.0, 2 * HEAD[screw_for(cut.widths[0])] + 8)
            thick = min(max(host.height, 3.0), 5.0)
            size = [host.width, thick, high]
            wall = piece(free_name(plan, "wall_plate"), "block", size, on=host.id, side="top",
                         place="back_edge")  # fmt: skip
            plan.pieces.append(wall)
        cut.into, cut.side, cut.depth, cut.from_edge = wall.id, "front", None, None
        return


def goes_around(plan: Plan, text: str) -> float | None:
    """ "Hangs over a 40 mm thick door": the thickness, when nothing in the plan leaves room for it
    between two pieces."""
    size = said.goes_over(text)
    if size is None or said.board_edge(text):
        return None  # the edge of a board gets jaws, see ends.py
    for one in plan.pieces:
        for axis in (0, 1):
            if not 0 <= dims(one)[axis] - size <= 3:
                continue
            # Only what reaches down well below the bridge holds on to the thing.
            hangs = max(15.0, 2 * one.height)
            ends = {
                p.side for p in plan.pieces
                if p.on == one.id and AXIS_OF.get(p.side) == axis and p.height >= hangs
            }  # fmt: skip
            below = [p for p in plan.pieces if p.on == one.id and p.side == "bottom"]
            own = 1 if one.on and AXIS_OF.get(one.side) == axis else 0
            if len(ends) + own + len(below) >= 2:
                return None
    if any(any(0 <= w - size <= 3 for w in c.widths) and c.kind != "round_hole" for c in plan.cuts):
        return None
    return size


# --------------------------------------------------------------------------- caps


def cap(plan: Plan, facts: Understanding, text: str, square: bool) -> None:
    """A cap is closed at one end and goes over the thing, or into it."""
    capped = re.search(r"\b(?:cap|lid|cover|kappe|deckel)\b|מכסה|כיפה", text, re.IGNORECASE)
    if not capped or any(p.goes_into for p in plan.pieces):
        return
    if any(cut.kind == "screw_hole" for cut in plan.cuts) or _FLAT_COVER.search(text):
        return  # it is screwed on, and does not go over the thing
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
    over_hole = _A_HOLE.search(later[thing.end() :])
    if over_hole and main.inside == "solid" and len(plan.pieces) == 1 and min(dims(main)) <= 6:
        wide = sorted(dims(main))[1]
        if any(wide > hole for hole in said.lengths_mm(over_hole[0])):
            return  # a flat cover lies on the hole, and goes over nothing
    across = [i for i in range(3) if i != along_of(main)]
    wide = [dims(main)[i] for i in across]
    if not sizes:
        return
    around = max(sizes)
    near = min(wide) <= around + 8 and max(wide) >= around - 8
    if len(plan.pieces) == 1 and near and abs(wide[0] - wide[1]) < 0.02 * wide[0] + 2:
        main.inside, main.thing_inside = "open_bottom", around
        own = wide[0] > around + 1 and said.said_length(wide[0], text)
        if own:
            main.wall = None  # the cap has its own width, so the wall is what is left
        for axis in across:
            set_dim(main, axis, wide[0] if own else around + 5)
        plan.cuts = [cut for cut in plan.cuts if cut.kind != "rectangle" and cut.count == 1
                     and cut.widths[0] < 0.6 * around]  # fmt: skip
        if main.height < 10 and not said.said_length(main.height, text):
            main.height = 14.0


_A_HOLE = re.compile(
    r"^\s*(?:an?|the|my|one|ein\w*|das|die)?\s*(?:\d[\d.]* ?(?:mm|cm)[ -])?"
    r"(?:(?:wide|round|square|cable|wall|drain|old|large|small|rund\w*|groß\w*)[ -]){0,2}"
    r"(?:holes?|openings?|loch|öffnung)\b(?:,? (?:of |with |that is |von )?\d[\d.]* ?(?:mm|cm))?",
    re.IGNORECASE,
)
""" "Cover for a 100 mm hole" """
_FLAT_COVER = re.compile(
    r"\bflat (?:[a-z]+ )?(?:cover|lid|cap)\b|\b(?:cover|lid) plate|abdeckplatte"
    r"|flache\w* (?:deckel|abdeck)"
    r"|(?:cover|lid|cap)\b[^.;]{0,30}\bflat\b",
    re.IGNORECASE,
)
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
        if not flat or normal == thin or thin not in {a, b}:
            continue
        across = max(cut.widths)
        screw = cut.kind == "screw_hole" and sizes[thin] < across + 5
        # Nothing round is wider than the edge that it goes into.
        if screw or (cut.kind == "round_hole" and sizes[thin] < across):
            cut.side = Sides[thin][0 if thin == 1 else 1]  # type: ignore[assignment]


__all__ = [
    "GOES_IN",
    "arms_around",
    "boards",
    "bushing",
    "cap",
    "clasp",
    "corner_of_walls",
    "fits_hole",
    "goes_around",
    "hole_to_fill",
    "holes_in_large_faces",
    "hook_tip",
    "letter_from_plate",
    "letter_of",
    "raised_edge",
    "raised_edges",
    "spout",
    "wall_plate",
    "walls_on_floor",
]  # fmt: skip
