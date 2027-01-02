"""What is in a part: compartments of a box, hexagonal pockets, the edge around a plate.

And openings that small models put into the wrong place of a piece.
"""

from __future__ import annotations

import re

from part_whisper.ai import said
from part_whisper.ai.facts import Understanding, checked_sizes
from part_whisper.ai.guard import free_name, many, rooms
from part_whisper.ai.inner import NAMES_OF_SIZES, inner_sizes
from part_whisper.ai.intent import lies, piece, rename_needs
from part_whisper.ai.plan import Cut, Plan
from part_whisper.ai.room import AXIS_OF, along_of, dims, set_dim

_NUMBERS = {
    "two": 2, "zwei": 2, "three": 3, "drei": 3, "four": 4, "vier": 4, "five": 5, "fünf": 5,
    "six": 6, "sechs": 6, "שני": 2, "שלושה": 3, "ארבעה": 4,
}  # fmt: skip
_COMPARTMENTS = re.compile(
    rf"(?<!\w)(?P<n>{'|'.join(_NUMBERS)}|[2-8]) (?:[a-zäöü]+ ){{0,2}}?"
    r"(?:compartments?|sections?|cells?|fächern?|fach|תאים)\b",
    re.IGNORECASE,
)
_ONE_WALL = re.compile(
    r"\b(?:wall|divider|partition|trennwand|wand) (?:in|across|through|down) (?:the |its )?"
    r"(?:middle|center|centre|der mitte)|מחיצה באמצע",
    re.IGNORECASE,
)
_NO_BOX = re.compile(r"\bplates?\b|\bshel(?:f|ves)\b|\bdrawer divider|platte|regal", re.IGNORECASE)
_DIVIDES = re.compile(r"divid|wall|compart|partition|section|cell|mid|fach|wand")


_UNEQUAL = re.compile(
    r"\bin front\b|\bbehind\b|\b(?:larger|bigger|smaller|wider|narrower|longer|different|unequal)\b"
    r"|\bone (?:long|large|big|small|wide|narrow)\b|\bvorne\b|\bdahinter\b"
    r"|\b(?:größer|kleiner|breiter|länger|verschieden|unterschiedlich)\w*",
    re.IGNORECASE,
)
""" "Three compartments in front and a long one behind" are not three equal ones"""


def compartments(plan: Plan, facts: Understanding, text: str) -> None:
    """ "A box with three equal compartments": one hollow box with two thin walls in it. Small
    models plan three boxes on a plate, or a lying wall."""
    found = _COMPARTMENTS.search(text)
    number = (_NUMBERS.get(found["n"].lower()) or int(found["n"])) if found else 2
    if not (found or _ONE_WALL.search(text)) or _NO_BOX.search(text):
        return
    if re.search(r"\brows?\b|\breihen?\b", text, re.IGNORECASE):
        return
    hollow = [p for p in plan.pieces if p.inside == "open_top"]
    shell = hollow[0] if hollow else max(plan.pieces, key=lambda p: p.width * p.depth)
    others = [p for p in plan.pieces if p is not shell]
    inner = all(p.shape == "block" and _DIVIDES.search(p.id) for p in others)
    if shell.shape != "block" or not inner or shell.on:
        return
    three = said.triple(text)
    if number in rooms(plan) and (three is None or dims(shell) == [*three.sizes]):
        return
    if any(many(cut) == number and cut.side == "top" for cut in plan.cuts):
        return  # pockets are compartments, too
    if rooms(plan) and _UNEQUAL.search(text):
        return
    high = max([p.height for p in plan.pieces])
    for size in checked_sizes(facts, text):
        if NAMES_OF_SIZES["height"].search(size.of) and size.of.lower() != "depth":
            high = size.mm
    if three:
        for axis, size in enumerate(three.sizes):
            set_dim(shell, axis, size)
        high = three.height
    shell.height = high
    shell.inside = "open_top"
    wall = shell.wall = shell.wall or 2.5
    along = 0 if shell.width >= shell.depth else 1
    if dims(shell)[along] < number * (wall + 4) or high < wall + 4:
        return
    rows = _rows_of(number, text)
    if dims(shell)[1 - along] < rows * (wall + 4):
        return
    gone = {p.id for p in others}
    gone |= {cut.id for cut in plan.cuts if cut.into in gone or cut.kind == "rectangle"}
    plan.cuts = [cut for cut in plan.cuts if cut.id not in gone]
    plan.pieces = [shell]
    first = ""
    for axis, parts in ((along, number // rows), (1 - along, rows)):
        if parts < 2:
            continue
        size = [wall, wall, high - wall]
        size[1 - axis] = dims(shell)[1 - axis] - 2 * wall
        name = free_name(plan, "divider" if axis == along else "long_divider")
        first = first or name
        plan.pieces.append(
            piece(name, "block", size, on=shell.id, side="inside", count=parts - 1,
                  arrange="row" if parts > 2 else "middle")
        )  # fmt: skip
    rename_needs(plan, gone, first)


_ROWS = re.compile(
    r"(?<![\d.,])([2-8]) ?(?:x|×|by|mal|auf) ?([2-8])\b(?! ?(?:mm|cm|[x×.,]\s?\d))", re.I
)


def _rows_of(number: int, text: str) -> int:
    """ "6 compartments, 3 by 2" are two rows. The longer side gets more of them."""
    for match in _ROWS.finditer(text):
        sides = int(match[1]), int(match[2])
        if sides[0] * sides[1] == number:
            return min(sides)
    return 1


_A_BOX = re.compile(
    r"^(?!.*\bopen (?:at|on|to|in) (?:the |one )?(?:front|side|back|left|right)"
    r"|.*\bopen[- ](?:front|sided)|.*\b(?:vorn\w*|seitlich) offen)"
    r".*\b(?:box|tray|bin|kiste|schachtel)\b",
    re.IGNORECASE | re.DOTALL,
)
_FOUR_WALLS = {"front", "back", "left", "right"}


def box_of_walls(plan: Plan, facts: Understanding, text: str) -> None:
    """A floor with four walls around it is a hollow box, which our own code makes exactly."""
    base = plan.pieces[0]
    walls = [p for p in plan.pieces if p.on == base.id and p.shape == "block" and p.count == 1]
    sides = {side for p in walls for side in _FOUR_WALLS if side in (p.id + p.place + p.side)}
    # A box has four walls, also when the AI has forgotten one.
    enough = sides == _FOUR_WALLS or (len(sides) == 3 and _A_BOX.search(text))
    alone = len(walls) == len(plan.pieces) - 1 >= 3 and enough
    # A box with sizes for its inside is closed all around, unless the text wants a side open.
    inner = _A_BOX.search(text) and inner_sizes(text)
    alone = alone or bool(inner and len(walls) == len(plan.pieces) - 1 >= 1 and sides)
    if not alone or base.shape != "block":
        return
    # With a hollow floor the box is there already, and the wall on top of it is one too many.
    hollow = inner and base.inside == "open_top"
    if not hollow and (not lies(base) or base.inside != "solid"):
        return
    gone = {p.id for p in walls}
    if any(cut.into in gone for cut in plan.cuts):
        return
    thick = next((s.mm for s in checked_sizes(facts, text) if re.search("wall|wand", s.of)), None)
    if thick is None:
        found = re.search(rf"walls? (?:of )?({said.NUMBER}) ?mm", text, re.IGNORECASE)
        thick = float(found[1].replace(",", ".")) if found else max(1.6, min(base.height, 4.0))
    base.height = max(p.height for p in walls)
    base.inside, base.wall = "open_top", thick
    plan.pieces = [base]
    rename_needs(plan, gone, base.id)


# --------------------------------------------------------------------------- hexagons

_HEX_HOLE = re.compile(
    r"\bhex(?:agon(?:al)?)? (?:[a-z]+ )?(?:hole|pocket|recess|socket|opening|bore|cut-?out)"
    r"|\b(?:pocket|recess|hole|seat|opening)s? for (?:an? |the )?"
    r"(?:m\d+ |hex(?:agon(?:al)?)? )?nut\b"
    r"|sechskant(?:loch|öffnung|tasche|ige\w* loch)|חור משושה",
    re.IGNORECASE,
)
_NUT = re.compile(r"\bM ?(\d{1,2})[ -](?:hex )?(?:nut|mutter)\b", re.IGNORECASE)
# Width across the flats and height of a hexagon nut, ISO 4032.
NUTS = {3: (5.5, 2.4), 4: (7, 3.2), 5: (8, 4.7), 6: (10, 5.2), 8: (13, 6.8), 10: (16, 8.4)}
NUT_PLAY = 0.3


def hexagonal_holes(plan: Plan, text: str) -> None:
    """Our schema asks the AI for round holes. When the text wants a hexagonal one, it gets it."""
    if not _HEX_HOLE.search(text):
        return
    round_ = [c for c in plan.cuts if c.kind in {"round_hole", "screw_hole", "rectangle"}]
    nut = NUTS.get(int(match[1])) if (match := _NUT.search(text)) else None
    named = [c for c in round_ if re.search(r"hex|nut|pocket|recess|socket|key", c.id)]
    if not named and len(round_) != 1:
        return
    hole = (named or round_)[0]
    hole.kind, hole.length = "round_hole", None
    hole.make_hexagonal()
    if nut:
        hole.widths = [nut[0] + NUT_PLAY]
        host = next(p for p in plan.pieces if p.id == hole.into)
        deep = nut[1] + NUT_PLAY
        if dims(host)[AXIS_OF[hole.side]] > deep + 1.5:
            hole.depth = round(deep, 2)


# --------------------------------------------------------------------------- edges, slots


def no_empty_plates(plan: Plan) -> None:
    """A rectangle as large as the plate would take away the whole plate."""
    pieces = {p.id: p for p in plan.pieces}
    for cut in list(plan.cuts):
        host = pieces[cut.into]
        a, b = (i for i in range(3) if i != AXIS_OF[cut.side])
        if cut.kind == "rectangle" and cut.count == 1 and len(cut.widths) == 2 and not cut.length:
            cut.length = cut.widths.pop()  # "60 x 40" is one opening with two sizes
        smaller = min(dims(host)[a], dims(host)[b])
        sides = [cut.widths[0], cut.length or cut.widths[0]]
        if cut.kind == "rectangle" and cut.count == 1 and min(sides) >= 0.95 * smaller:
            plan.cuts.remove(cut)
            rename_needs(plan, {cut.id}, host.id)


_RIM = re.compile(
    r"\bwith an? (?:[\w.,]+ ){0,5}?(?P<name>edge|rim|border|lip)\b(?P<after>[^.;,]{0,30})"
    r"|\bmit (?:\w+ )?(?:[\w.,]+ ){0,5}?(?P<german>rand)\b",
    re.IGNORECASE,
)
_SOME_SIDE = re.compile(r"front|back|left|right|one|top|bottom|inner|vorn|hint|link|recht", re.I)
_IS_RIM = re.compile(r"(?:^|_)(?:rim|edge|border|lip|rand)(?:_|$)")


def rim_around(plan: Plan, text: str) -> None:
    """ "A plate with a 10 mm high edge": the edge goes all around, when no side is named."""
    match = _RIM.search(text)
    if not match or _SOME_SIDE.search(match[0]):
        return
    base = plan.pieces[0]
    hollow = [p for p in plan.pieces if p.inside != "solid"]
    if hollow:
        named = said.lengths_mm(match[0])
        for one in hollow:
            if named and one.on == base.id and not said.said_length(one.height, text):
                one.height = min(named)
            if one.on == base.id and _IS_RIM.search(one.id):
                one.keep_floor()
        return
    if base.shape not in {"block", "round"} or base.on or not lies(base) or len(plan.pieces) > 11:
        return
    if not re.search(r"\bhigh\b|\btall\b|\braised\b|hoh|erhöht", match[0], re.IGNORECASE):
        return
    strips = {p.id for p in plan.pieces if p.on == base.id and _IS_RIM.search(p.id)}
    if any(p.on in strips for p in plan.pieces):
        return
    sizes = said.lengths_mm(match[0])
    high = min(sizes, default=5.0)
    gone = strips | {c.id for c in plan.cuts if c.into in strips or _IS_RIM.search(c.id)}
    plan.pieces = [p for p in plan.pieces if p.id not in strips]
    plan.cuts = [c for c in plan.cuts if c.id not in gone]
    if base.height == high and said.times_said(high, text) == 1:
        base.height = 4.0
    size = [base.width, base.depth, high]
    rim = piece(free_name(plan, "rim"), base.shape, size, on=base.id, side="top",
                inside="open_both", wall=3)  # fmt: skip
    rim.keep_floor()
    plan.pieces.append(rim)
    rename_needs(plan, gone, rim.id)


_IS_PLATE = re.compile(r"(?:^|_)(?:plate|disc|disk|cover|panel|board|lid|platte|scheibe)(?:_|$)")


def solid_plate(plan: Plan, text: str) -> None:
    """A flat plate that is planned as an open ring, but has its holes where nothing would be."""
    for one in plan.pieces:
        # "100 wide, 3 deep, 3 high" is a rod, or a disc that the AI has described wrongly.
        flat = max(one.depth, one.height) < 0.3 * one.width
        if one.shape == "round" and _IS_PLATE.search(one.id) and flat:
            one.depth = one.width
        if one.inside != "open_both" or one.thing_inside or not _IS_PLATE.search(one.id):
            continue
        along = along_of(one)
        across = [size for axis, size in enumerate(dims(one)) if axis != along]
        holes = [c for c in plan.cuts if c.into == one.id and AXIS_OF[c.side] == along]
        if one.height < 0.2 * max(across) and holes:
            one.inside, one.wall = "solid", None
    for cut in plan.cuts:
        host = next(p for p in plan.pieces if p.id == cut.into)
        if host.shape != "round" or cut.count < 3 or AXIS_OF[cut.side] != along_of(host):
            continue
        if cut.kind == "slot" and cut.arrange == "circle":
            # Slots that let air through lie side by side. In a circle they would cross.
            span = 0.6 * host.width
            pitch = span / cut.count
            if not said.said_length(cut.widths[0], text):
                cut.widths = [round(min(cut.widths[0], 0.6 * pitch), 1)]
            cut.open_at, cut.arrange, cut.spacing = "none", "row", round(pitch, 1)
            cut.length = round(0.42 * host.width, 1)
        elif cut.arrange == "circle":
            cut.open_at = "none"
            if cut.spacing and cut.spacing < 0.3 * host.width:
                cut.spacing = None
        elif cut.kind == "screw_hole" and cut.arrange == "row":
            cut.arrange, cut.from_edge = "circle", None
    for one in plan.pieces:
        if one.arrange == "corners" and one.count == 3:
            one.arrange = "circle"


def open_to_the_front(plan: Plan, text: str) -> None:
    """A slot that is open at the thin edge of a plate goes through the plate, and stays open
    there. A thing lies in it, so it is at least as deep as wide."""
    pieces = {p.id: p for p in plan.pieces}
    for cut in plan.cuts:
        host = pieces[cut.into]
        sizes = dims(host)
        thin = min(range(3), key=lambda i: sizes[i])
        flat = host.shape == "block" and sizes[thin] < 0.35 * sorted(sizes)[1]
        normal = AXIS_OF[cut.side]
        if cut.kind != "slot" or cut.open_at != cut.side or not flat or normal == thin:
            continue
        if not re.search(r"\bopen\b|\bcomb\b|notch|\boffen|kerbe|פתוח", text, re.IGNORECASE):
            continue
        cut.side = ("right", "front", "top")[thin]
        cut.depth = None
        long = float(round(1.2 * cut.widths[0]))
        cut.length = max(cut.length or 0, long) if cut.count == 1 else cut.length
        if (
            cut.length
            and sizes[normal] < cut.length + 8
            and not said.said_length(sizes[normal], text)
        ):
            set_dim(host, normal, cut.length + 10)


def drains(plan: Plan, text: str) -> None:
    """Slots in the floor of a box let water out. They don't cut its walls open."""
    if re.search(r"\bopen (?:at|to|on|in) (?:the )?(?:front|side)", text, re.IGNORECASE):
        return
    pieces = {p.id: p for p in plan.pieces}
    for cut in plan.cuts:
        if pieces[cut.into].inside == "open_top" and cut.side == "bottom":
            cut.open_at = "none"


def slots_at_both_ends(plan: Plan) -> None:
    """ "left_slot" and "right_slot" are open at the left and at the right."""
    slots = {c.id.split("_")[0]: c for c in plan.cuts if c.kind == "slot" and c.count == 1}
    for pair in (("left", "right"), ("front", "back")):
        if not all(side in slots for side in pair):
            continue
        both: list[Cut] = [slots[side] for side in pair]
        if both[0].into != both[1].into or "none" in {c.open_at for c in both}:
            continue
        host = next(p for p in plan.pieces if p.id == both[0].into)
        long = 0 if host.width >= host.depth else 1
        if {AXIS_OF[str(c.open_at)] for c in both} == {long} and both[0].open_at != both[1].open_at:
            continue  # they are at the two ends already, whatever they are called
        for side, cut in zip(pair, both, strict=True):
            if AXIS_OF[cut.side] != AXIS_OF[side]:
                cut.open_at = side  # type: ignore[assignment]


__all__ = [
    "box_of_walls",
    "compartments",
    "drains",
    "hexagonal_holes",
    "open_to_the_front",
    "rim_around",
    "slots_at_both_ends",
    "solid_plate",
]
