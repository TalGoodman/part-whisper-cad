"""Sizes that are said for the inside, channels, and openings for the things that a part is for.

"30 mm wide inside" is no outer size. A small model sometimes adds the walls and sometimes not, so
our own code reads these words and plans the outside from the inside.
"""

from __future__ import annotations

import re

from part_whisper.ai import said
from part_whisper.ai.facts import Understanding, checked_sizes
from part_whisper.ai.intent import letter_of, piece, rename_needs
from part_whisper.ai.plan import Cut, Piece, Plan
from part_whisper.ai.room import AXIS_OF, along_of, dims

_NUMBER = rf"({said.NUMBER})"
# "70 mm in diameter" are no inches.
_UNIT = (
    r"(mm|cm|inch(?:es)?|in\b(?! (?:diameter|the|width|length|height|depth|its?|an?|one|front)\b)"
    r"|\"|″)"
)
# "Clear" can also be a material: "for 2 mm clear plastic".
_INSIDE = (
    r"(?:inside|inner|internal(?:ly)?|interior"
    r"|clear(?= (?:inner |inside )?(?:width|opening|space|room|inside|diameter|height|length)\b)"
    r"|innen\w*|lichte?\w*|פנימי\w*|בפנים)"
)
_WIDE = r"(?:(?:in )?(?:wide|width|across|long|length|breit|lang|diameter))"
_NEXT = rf"(?: ?{_UNIT})? ?(?:x|×|by|auf|על) ?{_NUMBER}"
_BEFORE = re.compile(
    rf"{_NUMBER}(?:{_NEXT})? ?{_UNIT} (?:{_WIDE} )?(?:on the |at the |im )?{_INSIDE}",
    re.IGNORECASE,
)
_AFTER = re.compile(
    rf"\b{_INSIDE} (?:{_WIDE} |size |measures? |dimensions? |opening |space |room )?"
    rf"(?:of |is |: ?)?{_NUMBER}(?:{_NEXT})?(?:{_NEXT})? ?{_UNIT}",
    re.IGNORECASE,
)


_AND_DEEP = re.compile(
    rf",? (?:and|und) {_NUMBER} ?{_UNIT} (?:deep|high|tall|tief|hoch)\b", re.IGNORECASE
)
""" "Inside 3 by 2 inches and 1.5 inches deep". In "92 x 64 mm inside, 30 mm deep", the 30 mm can
also be the whole height, and then the plan decides."""


def inner_sizes(text: str) -> list[float]:
    """ "92 x 64 mm inside", "30 mm wide inside" and "an inner width of 30 mm", in mm.
    "Inner size 80 x 55 x 25 mm" has the inner height as its third number."""
    third = None
    if match := _BEFORE.search(text):
        first, _, second, unit = match.groups()
    elif match := _AFTER.search(text):
        first, _, second, _, third, unit = match.groups()
    else:
        return []
    numbers = (first, second, third)
    found = [round(float(n.replace(",", ".")) * _mm_per(unit), 4) for n in numbers if n]
    of_inside = match.re is _AFTER
    if of_inside and len(found) == 2 and (deep := _AND_DEEP.match(text, match.end())):
        found.append(round(float(deep[1].replace(",", ".")) * _mm_per(deep[2]), 4))
    return found


def _mm_per(unit: str) -> float:
    return {"mm": 1.0, "cm": 10.0}.get(unit.lower(), 25.4)


def inside_first(plan: Plan, text: str) -> None:
    """The outside of a hollow block follows from the inside that the user has named."""
    sizes = inner_sizes(text)
    hollow = [p for p in plan.pieces if p.inside != "solid" and p.shape in {"block", "round"}]
    if not sizes or not hollow or hollow[0].thing_inside or hollow[0].goes_into:
        return
    box = hollow[0]
    wall = box.wall = box.wall or 2.5
    if box.shape == "round":
        if len(sizes) == 1 and along_of(box) == 2:
            box.width = box.depth = sizes[0] + 2 * wall
            box.set_room(sizes[0], sizes[0])
        return
    if len(sizes) == 1:
        nearest = min((0, 1), key=lambda i: abs(dims(box)[i] - 2 * wall - sizes[0]))
        room: list[float | None] = [None, None]
        room[nearest] = sizes[0]
    else:
        room = [sizes[0], sizes[1]]
    for axis, size in enumerate(room):
        if size is not None:
            setattr(box, ("width", "depth")[axis], size + 2 * wall)
    if len(sizes) == 3:
        box.height = sizes[2] + (wall if box.inside == "open_top" else 0)
        if box.inside == "open_top":
            box.set_inner_height(sizes[2])
    box.set_room(room[0], room[1])


# --------------------------------------------------------------------------- channels

_CHANNEL = re.compile(
    r"\bchannels?\b|\bgutters?\b|\btroughs?\b|\bprofiles?\b|\btrack\b|\bangle (?:bar|iron|profile)"
    r"|rinne\b|\w*profil\b|\bschiene\b|תעלה|פרופיל",
    re.IGNORECASE,
)


def channel(plan: Plan, facts: Understanding, text: str) -> None:
    """A long U or L: a floor with one or two walls along its length. Small models lay the walls
    flat beside the floor, or close the ends."""
    letter = letter_of(text) or (
        "U" if re.search(r"gutter|trough|channel|rinne|תעלה", text) else ""
    )
    blocks = all(p.shape == "block" for p in plan.pieces)
    if letter not in {"U", "L"} or not _CHANNEL.search(text) or not blocks or len(plan.pieces) > 4:
        return
    if re.search(r"\bflat\b|\bflach", text, re.IGNORECASE) or any(
        "hole" not in cut.kind for cut in plan.cuts if cut.kind != "rectangle"
    ):
        return
    named: dict[str, float] = {}
    for size in checked_sizes(facts, text):
        for key, words in NAMES_OF_SIZES.items():
            if words.search(size.of) and key not in named:
                named[key] = size.mm
                break
    largest = sorted((max(dims(p)[i] for p in plan.pieces) for i in range(3)), reverse=True)
    wall = named.get("wall", min(min(dims(p)) for p in plan.pieces))
    wall = wall if wall <= 8 else 3.0
    long = named.get("length", largest[0])
    wide = named.get("width", max(largest[1], 4 * wall))
    high = named.get("height", max(largest[2], 4 * wall))
    inner = inner_sizes(text)[:1] == [wide]
    walls = 2 if letter == "U" else 1
    outside = wide + walls * wall if inner else wide
    if min(outside - walls * wall, high - wall) < 1:
        return
    floor = piece("floor", "block", [long, outside, wall])
    if inner:
        floor.set_room(None, wide, walls)
    sides = ("front", "back")[:walls] if walls == 2 else ("back",)
    uprights = [
        piece(f"{side}_wall", "block", [long, wall, high - wall],
              on="floor", side="top", place=f"{side}_edge")
        for side in sides
    ]  # fmt: skip
    gone = {p.id for p in plan.pieces}
    plan.pieces = [floor, *uprights]
    plan.cuts = [
        c for c in plan.cuts if "hole" in c.kind and c.id not in {p.id for p in plan.pieces}
    ]
    for cut in plan.cuts:
        cut.into, cut.side, cut.depth = "floor", "top", None
    rename_needs(plan, gone, "floor")


NAMES_OF_SIZES = {
    "wall": re.compile(r"wall|thick|wand|dick|stärke|עובי", re.IGNORECASE),
    "length": re.compile(r"length|long|läng|lang|אורך", re.IGNORECASE),
    "width": re.compile(r"width|wide|breit|across|רוחב", re.IGNORECASE),
    "height": re.compile(r"height|high|deep|depth|hoch|höhe|tief|גובה|עומק", re.IGNORECASE),
}


# --------------------------------------------------------------------------- round lengths


def long_round(one: Piece, text: str) -> None:
    """A round piece or a cone is as deep as wide. Another depth that the user has named is meant as
    its length."""
    if one.shape not in {"cone", "round", "hexagon"} or one.on or abs(one.width - one.depth) < 0.5:
        return
    # A rod is as high as wide when it lies, and then its depth is the length.
    free = not said.said_length(one.height, text) or abs(one.height - one.width) < 0.01
    if said.said_length(one.depth, text) and free:
        one.height, one.depth = one.depth, one.width


def notch_at_the_rim(plan: Plan, text: str) -> None:
    """A notch for a thumb or a cable is at the open side of a box, not at its closed floor."""
    pieces = {p.id: p for p in plan.pieces}
    for cut in plan.cuts:
        box = pieces[cut.into]
        ends = {"open_top": ("bottom", "top"), "open_bottom": ("top", "bottom")}.get(box.inside)
        if not ends or cut.kind not in {"slot", "rectangle"} or cut.open_at != ends[0]:
            continue
        if not re.search(rf"\bat the {ends[0]}\b", text, re.IGNORECASE):
            cut.open_at = ends[1]  # type: ignore[assignment]


# --------------------------------------------------------------------------- things to take in

_THING = re.compile(
    r"\b(?:for|hold\w*|join\w*|connect\w*|carr\w+|keep\w*|für|hält|verbind\w*)\b[^.;]{0,30}?"
    rf"{_NUMBER}(?: ?(?:x|×|by) ?{_NUMBER})? ?{_UNIT}[ -](?:(?:thick|wide|round|square)[ -])?"
    r"(?:(?!hole|slot|screw)[a-zäöü]+ )?"
    r"(?P<thing>rods?|tubes?|pipes?|dowels?|slats?|sticks?|poles?|cables?|pens?|pencils?|bars?|hoses?"
    r"|shafts?|axles?|bottles?|cans?|brush(?:es)?|stäbe?|rohre?|stangen?|kabel|leisten?)\b",
    re.IGNORECASE,
)


def things_to_take(text: str) -> list[tuple[float, str]]:
    """Width and name of the things that the part is for: "for two 20 x 20 mm slats"."""
    found: list[tuple[float, str]] = []
    for match in _THING.finditer(text):
        first, second, unit, thing = match[1], match[2], match[3], match["thing"]
        times = _mm_per(unit)
        sizes = [float(n.replace(",", ".")) * times for n in (first, second) if n]
        found.append((min(sizes), thing))
    return found


_JOINS = re.compile(
    r"\bconnectors?\b|\bjoints?\b|\bcouplers?\b|\bcoupling|\bjoin(?:s|ing)?\b|\bconnect(?:s|ing)?\b"
    r"|verbinde\w*|verbinder|מחבר",
    re.IGNORECASE,
)
_RIGHT_ANGLE = re.compile(
    r"right[- ]angle|\bcorner|90|\bell?bow|rechte\w* winkel|\becke|פינה|זווית", re.I
)
_FLAT_PART = re.compile(
    r"\bflat\b|\bplates?\b|\bbrackets?\b|\bbraces?\b|\bflach|platte|winkel\b", re.I
)


def connector(plan: Plan, text: str) -> None:
    """ "A connector for two 20 x 20 mm slats at a right angle": a block with a deep socket for each
    of them. Only when the plan has no place for them at all."""
    things = things_to_take(text)
    if len(things) != 1 or not _JOINS.search(text) or _FLAT_PART.search(text):
        return
    size, name = things[0]
    number = said.count_things(text) or 2
    if takes(plan, size) or not 2 <= number <= 4 or size > 80 or re.search(r"hose|cable", name):
        return
    if number == 4:
        sides = ["right", "left", "front", "back"]
    elif number == 3:
        sides = ["right", "front", "top"]
    else:
        sides = ["right", "top"] if _RIGHT_ANGLE.search(text) else ["right", "left"]
    deep = float(round(min(max(1.2 * size, 12.0), 40.0)))
    for length in sorted(said.lengths_mm(text)):
        deep = length if length != size and re.search(r"\bdeep\b|tief", text) else deep
    outer = float(round(size + 7))
    square = re.search(r"slat|leist|square|\bbars?\b", text, re.I) or re.search(
        r"\d ?[x×] ?\d", text
    )
    gone = {p.id for p in plan.pieces} | {c.id for c in plan.cuts}
    plan.pieces = [piece("hub", "block", [outer, outer, outer])]
    plan.cuts = []
    for side in sides:
        sizes = [outer, outer, outer]
        sizes[AXIS_OF[side]] = deep + 2  # a stop at the end of the socket
        plan.pieces.append(piece(f"{side}_arm", "block", sizes, on="hub", side=side))
        cut = {"id": f"{side}_socket", "into": f"{side}_arm", "side": side, "widths": [size],
               "depth": deep,
               "kind": "rectangle" if square else "round_hole", "for_thing": True,
               "length": size if square else None}  # fmt: skip
        plan.cuts.append(Cut.model_validate(cut))
    rename_needs(plan, gone, "hub")


def takes(plan: Plan, size: float) -> bool:
    """Something in the plan is as wide as the thing, or a little wider."""
    rooms = [width for cut in plan.cuts for width in cut.widths]
    for one in plan.pieces:
        rooms += [v for v in (one.thing_inside, one.goes_into) if v]
        if one.inside != "solid":
            rooms += [v - 2 * (one.wall or 2.5) for v in dims(one)]
    # Two walls with room between them hold a thing, too.
    walls = [p for p in plan.pieces if p.on and p.side == "top"]
    for base in plan.pieces:
        beside = [p for p in walls if p.on == base.id]
        for axis in (0, 1):
            if len(beside) > 1 or sum(p.count for p in beside) > 1:
                rooms.append(dims(base)[axis] - sum(dims(p)[axis] for p in beside[:2]))
    # A hose goes over the outside of a tube.
    rooms += [v for one in plan.pieces if one.inside == "open_both"
              for v in (one.width, one.top_width) if v]  # fmt: skip
    return any(-0.1 <= room - size <= 2.5 for room in rooms)


__all__ = [
    "NAMES_OF_SIZES",
    "channel",
    "connector",
    "inner_sizes",
    "inside_first",
    "long_round",
    "notch_at_the_rim",
    "takes",
    "things_to_take",
]
