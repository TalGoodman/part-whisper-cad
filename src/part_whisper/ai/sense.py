"""Common sense for a plan, before anything is built.

`sensible` repairs slips that leave no doubt about what was meant: three holes that are all in the
middle form a row, and a socket that the user wants 20 mm deep does not go through. `plan_problems`
names what the plan leaves out. The AI gets these sentences once and plans again.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from part_whisper.ai import said
from part_whisper.ai.facts import Understanding, checked_sizes
from part_whisper.ai.plan import Cut, Piece, Plan
from part_whisper.ai.room import (
    AXIS_OF,
    PLAY,
    along_of,
    dims,
    face_axes,
    is_flat,
    set_dim,
    sign_of,
)
from part_whisper.ai.standards import CAMERA, CAMERA_HOLE, Standard

# --------------------------------------------------------------------------- letters and pictures

_LETTERS = re.compile(
    r"\b(?:letters?|lettering|letter\w*|text|words?|writing|written|engrav\w*|emboss\w*|inscription"
    r"|initials?|numbers? on|digits?|labell?ed|monogram"
    r"|schrift\w*|beschrift\w*|buchstaben?|gravur|graviert\w*|aufschrift|initialen"
    r")\b|\b(?:names?|namen?)\b(?! of)|(?:אותיות|כיתוב|חריטה|חרוט|טקסט|כתוב|(?<!\w)ה?שם(?!\w))",
    re.IGNORECASE,
)
_SAYS = re.compile(
    r"\b(?:says?|saying|reads?|reading|spells?|mit der aufschrift)\b\W{1,4}[\"'“„«A-Z]"
    r"|\b(?:with|mit)\b[^.]{0,20}[\"“„«][^\"”“»]{1,40}[\"”“»]",
)
_PICTURE = re.compile(
    r"\b(?:logos?|pictures?|photos?|images?|drawings?|icons?|emblems?|symbols?|silhouettes?|motifs?"
    r"|qr[- ]?codes?|bilde?r?|fotos?|motiv\w*|wappen)\b(?! (?:frame|ledge|rail|hook|hanger|shelf))"
    r"|לוגו|(?<!\w)ציור",
    re.IGNORECASE,
)
_OF_A_THING = re.compile(
    r"(?:\bfor|\bhold\w*|\bhangs?|\bunder|\bbehind|\bfür|ל)\s+(?:an?|the|my|our|your|some|two|three|"
    r"small|large|ein\w*|mein\w*)?\s*(?:\w+\s+)?$",
    re.IGNORECASE,
)
NO_LETTERS = "letters (PartWhisper can't write on parts yet)"
NO_PICTURES = "the picture or logo (PartWhisper can't draw on parts yet)"


def cannot_do(text: str) -> list[str]:
    """Letters and pictures on the part. No shape of a recipe can make them."""
    found = []
    for words, sentence in ((_LETTERS, NO_LETTERS), (_SAYS, NO_LETTERS), (_PICTURE, NO_PICTURES)):
        for match in words.finditer(text):
            if sentence not in found and not _OF_A_THING.search(text[: match.start()]):
                found.append(sentence)
    return found


_WRITTEN = re.compile(
    r"(?:^|_)(?:text|letters?|lettering|name|names|logo|engraving|writing|word|initials?|picture"
    r"|symbol|icon|label)(?:_|$)"
)

# --------------------------------------------------------------------------- repairs


def sensible(plan: Plan, facts: Understanding, text: str, known: list[Standard]) -> Plan:
    plan = plan.model_copy(deep=True)
    if cannot_do(text):
        _without_writing(plan)
    _without_hole_of_thing(plan, text)
    _one_row(plan)
    _cuts_in_a_row(plan)
    _through_the_face(plan)
    _stairs(plan, text)
    _stands_up(plan)
    _standard_sizes(plan, known)
    for cut in plan.cuts:
        _right_kind(cut)
    _depths(plan, facts, text)
    return plan


def _without_writing(plan: Plan) -> None:
    """Holes in the shape of nothing where the name should be are worse than an empty plate."""
    plan.cuts = [cut for cut in plan.cuts if not _WRITTEN.search(cut.id)]
    used = {piece.on for piece in plan.pieces}
    kept = [p for p in plan.pieces if p.on is None or p.id in used or not _WRITTEN.search(p.id)]
    plan.pieces = kept


_HOLE_OF_THING = re.compile(
    r"\b(?:has|have|hat|haben)\b[^.]{0,25}?\b(?:hole|bore|opening|core|loch|bohrung|öffnung|kern)\b"
    r"|\b(?:hole|bore|core) of (?:the|a) \w+",
    re.IGNORECASE,
)


def hole_of_thing(text: str) -> float | None:
    """ "The roll has a 40 mm hole": this hole is in the roll, and a rod goes into it."""
    for match in _HOLE_OF_THING.finditer(text):
        sizes = list(said.lengths_mm(match[0]))
        if len(sizes) == 1:
            return sizes[0]
    return None


def _without_hole_of_thing(plan: Plan, text: str) -> None:
    hole = hole_of_thing(text)
    if hole is None:
        return
    plan.cuts = [c for c in plan.cuts if not (len(c.widths) == 1 and abs(c.widths[0] - hole) < 0.6)]
    for piece in plan.pieces:
        if piece.inside == "open_both" and piece.thing_inside == hole:
            piece.inside, piece.thing_inside = "solid", None
        across = [i for i in range(3) if i != along_of(piece)]
        if piece.shape == "round" and piece.on and abs(dims(piece)[across[0]] - hole) < 0.6:
            piece.goes_into = hole


def _one_row(plan: Plan) -> None:
    """Five equal walls that are named one by one: one wall, five times."""
    groups: dict[tuple[object, ...], list[Piece]] = {}
    for piece in plan.pieces:
        if piece.on and piece.count == 1 and piece.side != "center" and piece.shape != "rib":
            key = (piece.on, piece.side, piece.shape, *dims(piece), piece.inside, piece.top_width)
            groups.setdefault(key, []).append(piece)
    for same in groups.values():
        middle = [p for p in same if p.place == "middle"]
        if len(same) < 2 or len(middle) < (2 if len(same) == 2 else 1):
            continue
        places = {p.place for p in same}
        if len(places - {"middle"}) > 2:
            continue
        first = same[0]
        first.count, first.place = len(same), "middle"
        first.arrange = "two_sides" if len(places) > 1 else "row"
        gone = {piece.id for piece in same[1:]}
        first_cuts = [c for c in plan.cuts if c.into == first.id]
        plan.cuts = [c for c in plan.cuts if c.into not in gone]
        if any(p.on in gone for p in plan.pieces):
            for piece in plan.pieces:
                piece.on = first.id if piece.on in gone else piece.on
        _ = first_cuts
        plan.pieces = [p for p in plan.pieces if p.id not in gone]
        for need in plan.must_have:
            need.by = first.id if need.by in gone else need.by


def _cuts_in_a_row(plan: Plan) -> None:
    """Holes of 4, 5 and 6 mm that are all in the middle of the same side stand side by side."""
    groups: dict[tuple[object, ...], list[Cut]] = {}
    for cut in plan.cuts:
        single = cut.count == 1 and len(cut.widths) == 1 and cut.kind != "groove"
        if single and not cut.from_edge:
            key = (cut.into, cut.side, cut.kind, cut.open_at, cut.depth, cut.length, cut.for_thing)
            groups.setdefault(key, []).append(cut)
    for same in groups.values():
        if len(same) < 2:
            continue
        first, gone = same[0], {cut.id for cut in same[1:]}
        first.widths = [cut.widths[0] for cut in same]
        first.count, first.arrange = len(same), "row"
        plan.cuts = [cut for cut in plan.cuts if cut.id not in gone]
        for need in plan.must_have:
            need.by = first.id if need.by in gone else need.by


def _through_the_face(plan: Plan) -> None:
    """A slot that is cut into the narrow edge of a plate belongs into its large face."""
    pieces = {piece.id: piece for piece in plan.pieces}
    turned: dict[tuple[object, ...], list[Cut]] = {}
    for cut in plan.cuts:
        piece = pieces[cut.into]
        sizes = dims(piece)
        thin = min(range(3), key=lambda i: sizes[i])
        normal = AXIS_OF[cut.side]
        flat = piece.shape == "block" and sizes[thin] < 0.35 * sorted(sizes)[1]
        through_it = cut.depth is None and cut.kind in {"slot", "rectangle", "screw_hole"}
        if not flat or normal == thin or not through_it or cut.count > 1:
            continue
        if thin in {AXIS_OF.get(cut.open_at, -1)}:
            cut.open_at = "none"
        if min(cut.widths) < 0.5 * sizes[thin] and cut.kind != "slot":
            continue
        where = cut.side
        cut.side = ("right", "back", "top")[thin] if thin != 1 else "front"
        if cut.open_at == where:
            cut.open_at = "none"
        key = (cut.into, normal, cut.kind, cut.widths[0], cut.length)
        turned.setdefault(key, []).append(cut)
    for same in turned.values():
        if len(same) == 2:
            same[0].count, same[0].arrange, same[0].open_at = 2, "two_sides", "none"
            plan.cuts = [cut for cut in plan.cuts if cut is not same[1]]
            for need in plan.must_have:
                need.by = same[0].id if need.by == same[1].id else need.by


_STEPS = re.compile(r"\bsteps?\b|stairs?|staircase|stepped|terrace|\bstufen?\b|treppe|מדרג", re.I)


def _stairs(plan: Plan, text: str) -> None:
    """Blocks of the same size on top of each other are a tower. For steps, each lower one is deeper
    by the depth of one step."""
    if not _STEPS.search(text):
        return
    chain = [plan.pieces[0]]
    for piece in plan.pieces[1:]:
        if piece.on == chain[-1].id and piece.side == "top" and piece.shape == "block":
            chain.append(piece)
    depths = [piece.depth for piece in chain]
    if len(chain) < 2 or any(abs(depth - depths[-1]) > 0.5 for depth in depths):
        return
    for index, piece in enumerate(chain):
        piece.depth = depths[-1] * (len(chain) - index)
        piece.place = "back_edge"


def _stands_up(plan: Plan) -> None:
    """A rod that lies on a plate touches it only along a line. It is meant to stick out of it."""
    pieces = {piece.id: piece for piece in plan.pieces}
    for piece in plan.pieces:
        parent = pieces.get(piece.on or "")
        if parent is None or piece.shape != "round" or piece.side in {"center", "inside"}:
            continue
        along, normal = along_of(piece), AXIS_OF[piece.side]
        sizes = dims(piece)
        across = sizes[3 - along - normal] if along != normal else 0
        lies = along != normal and is_flat(parent, piece.side)
        if lies and dims(parent)[3 - along - normal] >= across and sizes[along] > across:
            if dims(parent)[along] < 0.5 * sizes[along] and parent.shape == "round":
                continue  # a bar across the end of a post
            sizes[along], sizes[normal] = sizes[normal], sizes[along]
            for axis in range(3):
                set_dim(piece, axis, sizes[axis])


def _standard_sizes(plan: Plan, known: list[Standard]) -> None:
    """Hole patterns of motors, fans and screens, and the widths of bearings and batteries."""
    for thing in known:
        if thing.spacing:
            _pattern(plan, thing)
        elif thing is CAMERA:
            for cut in plan.cuts:
                if cut.kind in {"round_hole", "screw_hole"} and 5.5 < cut.widths[0] < 7:
                    cut.kind, cut.widths, cut.for_thing = "round_hole", [CAMERA_HOLE], False
        else:
            _room_for(plan, thing)


def _pattern(plan: Plan, thing: Standard) -> None:
    pieces = {piece.id: piece for piece in plan.pieces}
    fours = [c for c in plan.cuts if max(c.count, len(c.widths)) == 4 and "hole" in c.kind]
    words = re.compile(r"motor|nema|fan|vesa|monitor|screen|mount")
    fours.sort(key=lambda c: (not words.search(c.id), c.kind != "screw_hole"))
    width = float(thing.screw[1:])
    if fours:
        cut = fours[0]
    else:
        side = {0: "right", 1: "front", 2: "top"}
        piece = max(
            (p for p in plan.pieces if p.shape in {"block", "round"}),
            key=lambda p: sorted(dims(p))[1] * sorted(dims(p))[2],
            default=plan.pieces[0],
        )
        thin = min(range(3), key=lambda i: dims(piece)[i])
        cut = Cut.model_validate(
            {"id": "mounting_holes", "into": piece.id, "side": side[thin], "kind": "screw_hole",
             "widths": [width]}
        )  # fmt: skip
        plan.cuts.append(cut)
    cut.kind, cut.widths, cut.count, cut.arrange = "screw_hole", [width], 4, "corners"
    cut.spacing, cut.from_edge, cut.depth = thing.spacing, None, None
    piece = pieces[cut.into]
    for axis in face_axes(cut.side):
        size = dims(piece)[axis]
        if size < thing.spacing + 2 * width + 4:
            set_dim(piece, axis, round(thing.face + (0 if thing.opening else 15)))
    if not thing.opening:
        return
    around = [c for c in plan.cuts if c.into == cut.into and c is not cut
              and AXIS_OF[c.side] == AXIS_OF[cut.side] and max(c.count, len(c.widths)) == 1
              and c.kind == "round_hole"]  # fmt: skip
    if around:
        around[0].widths, around[0].for_thing = [thing.opening], False
        around[0].depth = None
    elif piece.inside != "open_both":
        plan.cuts.append(
            Cut.model_validate(
                {"id": "center_opening", "into": cut.into, "side": cut.side, "kind": "round_hole",
                 "widths": [thing.opening]}
            )
        )  # fmt: skip


def _room_for(plan: Plan, thing: Standard) -> None:
    """A hole that is nearly as wide as the bearing or battery gets its true width."""
    for cut in plan.cuts:
        if cut.kind not in {"round_hole", "rectangle", "slot"}:
            continue
        for index, width in enumerate(cut.widths):
            if 0 <= width - thing.diameter <= 1.0 or abs(width - thing.diameter) < 0.3:
                cut.widths[index] = thing.diameter
                cut.for_thing = True
        if thing.bore and cut.for_thing and thing.diameter in cut.widths:
            cut.kind = "round_hole"
            cut.depth = thing.length if cut.depth is None or cut.depth < thing.length else cut.depth


def _right_kind(cut: Cut) -> None:
    """A round hole with a length is a long one. A thing that lies in it needs four corners."""
    if cut.kind == "round_hole" and cut.length and len(cut.widths) == 1:
        if cut.length > 1.2 * cut.widths[0] and cut.length != cut.depth:
            cut.kind = "rectangle" if cut.for_thing and cut.open_at == "none" else "slot"
        else:
            cut.length = None


_DEEP = re.compile(r"\bdeep\b|\bdepth\b|\btief\w*|עומק", re.IGNORECASE)
_KEEPS = re.compile(
    r"\btray|\bholder|\bstand\b|\brack\b|\borgani[sz]er|\bbox\b|\bblock\b|\bcase\b|\bdish|\bnest\b"
    r"|ständer|halter|ablage|kasten|schale|מגש|מעמד|מחזיק",
    re.IGNORECASE,
)


def _depths(plan: Plan, facts: Understanding, text: str) -> None:
    pieces = {piece.id: piece for piece in plan.pieces}
    deep = [
        s.mm
        for s in checked_sizes(facts, text)
        if _DEEP.search(s.of) and not any(abs(p.depth - s.mm) < 0.01 for p in plan.pieces)
    ]
    for cut in plan.cuts:
        piece = pieces[cut.into]
        normal = AXIS_OF[cut.side]
        thick = dims(piece)[normal]
        if cut.depth is not None or cut.kind in {"screw_hole", "groove"}:
            continue
        for_things = cut.for_thing or re.search(r"socket|tube|rod|dowel|pin", cut.id)
        if cut.kind == "round_hole" and deep and (for_things or len(deep) == 1):
            cut.depth = deep[0]
            continue
        facing = [
            other for other in plan.cuts
            if other is not cut and other.into == cut.into and other.side != cut.side
            and AXIS_OF[other.side] == normal and other.kind == cut.kind
        ]  # fmt: skip
        if cut.kind == "round_hole" and facing:
            # Two things that come from opposite sides each get their own half.
            cut.depth = round(min(0.42 * thick, 2 * cut.widths[0]), 1)
            continue
        if normal == 2 and cut.side == "top" and cut.open_at == "none" and piece.inside == "solid":
            narrow = min(cut.widths)
            lies = cut.kind in {"rectangle", "slot"} and (cut.length or 0) > 1.5 * narrow
            if lies and cut.for_thing:
                cut.depth = round(0.6 * narrow, 1)
            elif cut.for_thing and _KEEPS.search(text) and piece.on is None and narrow < 60:
                cut.depth = round(max(thick - 3.0, min(1.2 * narrow, 25.0)), 1)
        if _cuts_in_two(piece, cut):
            least = 12.0 if normal == 2 else 6.0
            if thick < least and not said.said_length(thick, text):
                set_dim(piece, normal, least + 3)
                thick = least + 3
            cut.depth = round(0.6 * thick, 1)
            if cut.open_at != "none" and AXIS_OF[cut.open_at] != normal:
                cut.open_at = "none"
                cut.length = dims(piece)[_long_axis(piece, cut)]


def _long_axis(piece: Piece, cut: Cut) -> int:
    a, b = face_axes(cut.side)
    if cut.length:
        return min((a, b), key=lambda i: abs(dims(piece)[i] - (cut.length or 0)))
    return a if dims(piece)[a] >= dims(piece)[b] else b


def _cuts_in_two(piece: Piece, cut: Cut) -> bool:
    """A narrow slit that goes through and runs over the whole piece."""
    if cut.kind not in {"slot", "rectangle"} or piece.inside != "solid" or max(cut.widths) > 8:
        return False
    a, b = face_axes(cut.side)
    longest = max(dims(piece)[a], dims(piece)[b])
    full = (cut.length or 0) >= 0.9 * longest
    slit = cut.side == "top" and max(cut.widths) <= 4 and cut.length is None and cut.count == 1
    return full or slit


# --------------------------------------------------------------------------- what is left out


@dataclass(frozen=True, slots=True)
class Gap:
    """Something that the plan leaves out."""

    for_ai: str
    for_user: str = ""
    """Empty when our code is not sure enough to tell the user"""


_PLAIN = re.compile(
    r"\bblocks?\b|\bcubes?\b|\bdis[ck]s?\b|\bspacers?\b|\bshims?\b|\bplates?\b|\bwedges?\b|\bslabs?\b"
    r"|\brods?\b|\bcylinders?\b|\bcones?\b|\bpucks?\b|\briser|\bcoaster|\bfeet\b|\bfoot\b|\bramps?\b"
    r"|würfel|scheibe|platte|klotz|keil|zylinder|פלטה|קוביה|דיסק",
    re.IGNORECASE,
)
_LETTER_SHAPE = re.compile(
    r"\b([LTUH])[- ]?(?:shape|form|profil|winkel|bracket|plate|piece|stück)"
    r"|\b(?:in the shape of|shaped like|wie) an? ([LTUH])\b"
    r"|\b(cross|plus)(?:[- ]?shape|[- ]?form|[ -]connector)|\b(kreuz)",
    re.IGNORECASE,
)
_WALL = re.compile(r"(?:^|_)(?:wall|plate|board|panel|shelf|floor|base|foot|side)(?:_|$|\d)")
_FOR_A_HOLE = re.compile(
    r"\b(?:for|into|in|covers?|fits?)\b (?:an? |the |my )?(?:[\w.,]+ ?)?(?:mm|cm|inch|\")[\w ]{0,12} "
    r"(?:hole|opening)\b|\bfür ein\w* [\w.,]+ ?mm[\w ]{0,8} ?(?:loch|öffnung)",
    re.IGNORECASE,
)
_PARTS = re.compile(
    r"\b(?P<number>\d{1,2}|two|three|four|five|six|seven|eight|nine|ten|twelve|zwei|drei|vier|fünf"
    r"|sechs|acht|zehn)\s+(?:(?!mm\b|cm\b|of\b|and\b|or\b|x\b|screws?\b|m\d)[a-z-]+\s+){0,2}?"
    r"(?P<thing>holes|slots|notches|slits|grooves|pegs|hooks|pins|arms|walls|legs|feet|ribs|steps"
    r"|shelves|compartments|pockets|sockets|teeth|fins|posts|sides|openings|cutouts|bars|prongs"
    r"|löcher|schlitze|stifte|haken|stufen|füße|fächer)\b",
    re.IGNORECASE,
)
_CUT_THINGS = re.compile(
    r"hole|slot|notch|slit|groove|compartment|pocket|socket|opening|cutout|löcher|schlitz|fächer", re.I
)


def plan_problems(
    plan: Plan, facts: Understanding, text: str, known: list[Standard]
) -> list[Gap]:
    """What the plan leaves out, each in one sentence for the AI."""
    gaps: list[Gap] = []
    gaps += _unmade_needs(plan, bool(cannot_do(text)))
    gaps += _unused_sizes(plan, facts, text, known)
    gaps += _letter_shape(plan, text)
    gaps += _counted(plan, text)
    first = plan.pieces[0]
    if len(plan.pieces) == 1 and not plan.cuts and first.inside == "solid":
        if first.shape in {"block", "round"} and not _PLAIN.search(text):
            gaps.append(
                Gap(
                    f"{first.id} alone is only a plain {first.shape}, which does nothing. Plan every "
                    "piece that the thing needs, such as a wide foot and an upright wall"
                )
            )
    for piece in plan.pieces:
        sizes = sorted(dims(piece))
        bar = piece.shape == "block" and sizes[1] < 0.3 * sizes[2] and sizes[1] <= 12
        if bar and _WALL.search(piece.id) and not re.search(r"bar|rail|strip|ledge", piece.id):
            w, d, h = dims(piece)
            gaps.append(
                Gap(
                    f"{piece.id} is only a thin bar of {w:g} x {d:g} x {h:g} mm. A wall or plate is "
                    "large in two directions and thin in one"
                )
            )
    if match := _FOR_A_HOLE.search(text):
        size = next(iter(said.lengths_mm(match[0])), None)
        if size and not any(w == size for cut in plan.cuts for w in cut.widths):
            gaps += _fits_a_hole(plan, size)
    if (hole := hole_of_thing(text)) and not any(
        min(dims(p)[i] for i in range(3) if i != along_of(p)) < hole for p in plan.pieces
        if p.on and p.shape in {"round", "block", "hexagon"}
    ):  # fmt: skip
        gaps.append(Gap(f"the thing has a hole of {hole:g} mm. Plan a round upright post that goes "
                        f"into it, with goes_into {hole:g}"))  # fmt: skip
    return gaps


def _unmade_needs(plan: Plan, letters: bool) -> list[Gap]:
    names = [piece.id for piece in plan.pieces] + [cut.id for cut in plan.cuts]
    gaps = []
    for need in plan.must_have:
        if need.by in names or any(need.by in name or name in need.by for name in names):
            continue
        if letters and (_WRITTEN.search(need.by) or _LETTERS.search(need.what)):
            continue
        gaps.append(
            Gap(f'"{need.what}" is made by {need.by}, but there is no piece or cut with this name. '
                "Add it")
        )  # fmt: skip
    return gaps


def _numbers(plan: Plan) -> list[float]:
    """Every size that the plan can show, also those of pieces that stand on each other."""
    found: list[float] = []
    for piece in plan.pieces:
        found += dims(piece)
        found += [v for v in (piece.top_width, piece.wall, piece.thing_inside, piece.goes_into,
                              piece.spacing) if v]  # fmt: skip
        if piece.inside != "solid":
            wall = piece.wall or 2.5
            found += [size - 2 * wall for size in dims(piece)]
            found += [size - wall for size in dims(piece)]
    for cut in plan.cuts:
        found += [*cut.widths, *(v for v in (cut.length, cut.depth, cut.spacing, cut.from_edge) if v)]
    return found


def extent(plan: Plan) -> list[float]:
    """The outer size of the whole part, roughly."""
    boxes: dict[str, list[tuple[float, float]]] = {}
    for piece in plan.pieces:
        sizes = dims(piece)
        if not piece.on or piece.on not in boxes:
            boxes[piece.id] = [(-sizes[0] / 2, sizes[0] / 2), (-sizes[1] / 2, sizes[1] / 2),
                               (0.0, sizes[2])]  # fmt: skip
            continue
        parent = boxes[piece.on]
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
        boxes[piece.id] = box
    return [
        max(box[axis][1] for box in boxes.values()) - min(box[axis][0] for box in boxes.values())
        for axis in range(3)
    ]


def _unused_sizes(
    plan: Plan, facts: Understanding, text: str, known: list[Standard]
) -> list[Gap]:
    numbers = [*_numbers(plan), *extent(plan)]
    bounds = {facts.max_size.x, facts.max_size.y, facts.max_size.z} if facts.max_size else set()
    standard = {thing.face for thing in known} | {CAMERA.diameter if CAMERA in known else 0}
    gaps = []
    for size in checked_sizes(facts, text):
        if size.unit == "deg" or size.mm in bounds or size.mm in standard:
            continue
        near = (size.mm, size.mm * 2, size.mm / 2 if "radius" in size.of else size.mm)
        if any(-0.6 <= number - value <= 1.1 for number in numbers for value in near[:2]):
            continue
        gaps.append(
            Gap(f"the size {size.mm:g} mm ({size.of}) of the text is in no piece and no cut. Use it")
        )
    return gaps


def _letter_shape(plan: Plan, text: str) -> list[Gap]:
    match = _LETTER_SHAPE.search(text)
    if not match:
        return []
    letter = next(group for group in match.groups() if group).upper()
    joined = len([p for p in plan.pieces if p.shape == "block" and p.count == 1])
    if letter in {"CROSS", "PLUS", "KREUZ"}:
        sides = {cut.side for cut in plan.cuts}
        if joined >= 2 or len(sides & {"left", "right", "front", "back"}) == 4:
            return []
        return [Gap("the text wants a cross. Plan two bars that cross, the second with side center")]
    needed = 3 if letter in {"U", "H"} else 2
    if joined >= needed:
        return []
    hints = {
        "T": "a stem and a second bar across its end",
        "L": "two bars that meet at their ends",
        "U": "a middle bar and one bar at each of its ends",
        "H": "two long bars and one between them",
    }
    return [Gap(f"the text wants the shape of the letter {letter}. Plan {hints[letter]}")]


def wanted_parts(text: str) -> list[tuple[int, str]]:
    """ "five pegs and two slots": the features that the text counts."""
    found = []
    for match in _PARTS.finditer(text):
        number = said.number_in(match["number"]) or 0
        if 1 < number <= 60:
            found.append((int(number), match["thing"].lower()))
    return found


def _counted(plan: Plan, text: str) -> list[Gap]:
    gaps = []
    for number, thing in wanted_parts(text):
        cuts = [max(cut.count, len(cut.widths)) for cut in plan.cuts]
        solid = [piece.count for piece in plan.pieces]
        counts = cuts if _CUT_THINGS.search(thing) else solid
        likely = [c.count for c in plan.pieces if re.search(thing[:3], c.id)]
        sums = {sum(cuts[i:j]) for i in range(len(cuts)) for j in range(i + 1, len(cuts) + 1)}
        pieces = {sum(likely), len(plan.pieces)} if counts is solid else set()
        if number in counts or (counts is cuts and number in sums) or number in pieces:
            continue
        gaps.append(
            Gap(f"the text wants {number} {thing}, but the plan does not have {number} of them",
                f"{number} {thing}")
        )  # fmt: skip
    return gaps


def _fits_a_hole(plan: Plan, size: float) -> list[Gap]:
    """A bushing for a hole needs a body that goes in, and a rim that stays out."""
    inner = [
        p for p in plan.pieces
        if p.goes_into == size or any(0 <= size - d <= 1.5 for d in dims(p)[:2])
    ]  # fmt: skip
    wider = [p for p in plan.pieces if min(dims(p)[0], dims(p)[1]) > size + 2]
    if inner and wider:
        return []
    return [
        Gap(
            f"the part goes into a hole of {size:g} mm. Plan a round flat rim that is about "
            f"{size + 12:.0f} mm wide and stays outside, and under it a round body with goes_into "
            f"{size:g}. An opening through both has to go through both pieces"
        )
    ]


__all__ = ["PLAY", "Gap", "cannot_do", "plan_problems", "sensible", "wanted_parts"]
