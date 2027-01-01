"""Forms that small models describe almost right: discs with a bore, pulleys, dishes, angles, legs.

Each rule acts only when the plan can not be meant as it stands, or when the text is clear.
"""

from __future__ import annotations

import re

from part_whisper.ai import said
from part_whisper.ai.facts import Understanding, checked_sizes, said_count
from part_whisper.ai.guard import extent, free_name, many, wanted_parts
from part_whisper.ai.inner import NAMES_OF_SIZES
from part_whisper.ai.intent import piece, rename_needs
from part_whisper.ai.plan import Cut, Plan
from part_whisper.ai.room import AXIS_OF, along_of, dims, set_dim


def solid_around_bore(plan: Plan) -> None:
    """A small hole in the middle of a wide opening would be a hole in the air, so the piece is
    solid and has only the small hole."""
    for one in plan.pieces:
        if one.inside != "open_both" or one.shape not in {"round", "block", "hexagon"}:
            continue
        along = along_of(one)
        across = [size for axis, size in enumerate(dims(one)) if axis != along]
        clear = min(across) - 2 * (one.wall or 2.5)
        for cut in plan.cuts:
            middle = cut.count == 1 and len(cut.widths) == 1 and cut.arrange != "circle"
            round_ = cut.kind in {"round_hole", "screw_hole"}
            if cut.into == one.id and middle and round_ and AXIS_OF[cut.side] == along:
                if cut.widths[0] < 0.8 * clear:
                    one.inside, one.wall = "solid", None
                    one.thing_inside = one.goes_into = None
                break


def rod_in_its_own_sleeve(plan: Plan) -> None:
    """A rod of the part that stands in a sleeve of the same part needs no sleeve. A sleeve is for
    a thing that is not part of the part."""
    pieces = {p.id: p for p in plan.pieces}
    for rod in list(plan.pieces):
        sleeve = pieces.get(rod.on or "")
        if sleeve is None or not sleeve.thing_inside or rod.inside != "solid" or rod.count > 1:
            continue
        across = sorted(dims(rod))[:2]
        if all(abs(size - sleeve.thing_inside) > 0.5 for size in across) or rod.shape != "round":
            continue
        rod.on, rod.side, rod.place = sleeve.on, sleeve.side, sleeve.place
        plan.pieces.remove(sleeve)
        plan.cuts = [cut for cut in plan.cuts if cut.into != sleeve.id]
        for other in plan.pieces:
            if other.on == sleeve.id:
                other.on = rod.id
        rename_needs(plan, {sleeve.id}, rod.id)
        return


_AROUND = re.compile(
    r"\b(?:groove|channel|track|nut|rille)\b[^.;]{0,40}?\b(?:around|round|along|um)\b[^.;]{0,20}?"
    r"\b(?:edge|rim|outside|circumference|side|rand|umfang|außen\w*)\b|\bpulley|seilrolle|גלגלת",
    re.IGNORECASE,
)


def groove_around(plan: Plan, text: str) -> None:
    """A groove around the edge of a disc: three discs on each other, the middle one narrower."""
    if not _AROUND.search(text):
        return
    for cut in [c for c in plan.cuts if c.kind in {"groove", "slot"}]:
        disc = next(p for p in plan.pieces if p.id == cut.into)
        attached = any(p.on == disc.id for p in plan.pieces)
        if disc.shape != "round" or disc.inside != "solid" or along_of(disc) != 2 or attached:
            continue
        wide = cut.widths[0]
        high = disc.height
        if high < wide + 2:
            if said.said_length(high, text):
                wide = round(0.5 * high, 1)
            else:
                high = wide + 3
        rim = round((high - wide) / 2, 2)
        deep = cut.depth or cut.length or 0
        deep = deep if 0.5 <= deep <= disc.width / 5 else round(min(wide, disc.width / 8), 1)
        size = disc.width
        disc.height = rim
        middle = piece(free_name(plan, "groove_core"), "round", [size - 2 * deep] * 2 + [wide],
                       on=disc.id, side="top")  # fmt: skip
        upper = piece(
            free_name(plan, "upper_disc"), "round", [size, size, rim], on=middle.id, side="top"
        )
        plan.pieces += [middle, upper]
        plan.cuts.remove(cut)
        for other in plan.cuts:
            if other.into == disc.id and "hole" in other.kind:
                # From the top through all three discs.
                other.into, other.side, other.depth = upper.id, "top", None
                other.go_on()
        rename_needs(plan, {cut.id}, middle.id)
        return


def both_sides(plan: Plan, text: str) -> None:
    """ "A sign, 120 x 40 mm": a single plate that has only one of the two sizes gets the other."""
    sides = said.area(text)
    if not sides or said.triple(text) or len(plan.pieces) != 1 or plan.pieces[0].shape != "block":
        return
    one, left = plan.pieces[0], [0, 1, 2]
    if any(size in {*c.widths, c.length, c.spacing} for c in plan.cuts for size in sides):
        return
    for size in sides:
        found = next((axis for axis in left if abs(dims(one)[axis] - size) < 0.01), None)
        if found is not None:
            left.remove(found)
    if len(left) != 2:
        return
    missing = next((s for s in sides if all(abs(s - v) > 0.01 for v in dims(one))), sides[0])
    wider = max(left, key=lambda axis: dims(one)[axis])
    if not said.said_length(dims(one)[wider], text):
        set_dim(one, wider, missing)


_THICK = re.compile(
    rf"(?P<before>[^.;]{{0,40}})(?<![\w.,/]){said.NUMBER} ?(?:mm|cm|inch(?:es)?|in)"
    r"[ -](?:thick|dick|stark)\b",
    re.IGNORECASE,
)
_A_THICK_THING = re.compile(
    r"\b(?:for|over|on|onto|to|of|under|around|walls?|floor|rim|für|auf|über|wand|boden)\b"
    r"(?:[^,]{0,30})$",
    re.IGNORECASE,
)


def thick_as_said(plan: Plan, text: str) -> None:
    """ "A block, 20 mm thick" has no side of 3 mm. Small models put the 20 mm elsewhere."""
    one = plan.pieces[0]
    sizes = dims(one)
    thin = min(range(3), key=lambda axis: sizes[axis])
    found = list(_THICK.finditer(text))
    if len(plan.pieces) != 1 or len(found) != 1 or one.shape != "block" or one.inside != "solid":
        return
    if _A_THICK_THING.search(found[0]["before"]):
        return
    thick = next((mm for name, mm in said.named_sizes(text) if name == "thickness"), 0.0)
    wrong = [axis for axis in range(3) if abs(sizes[axis] - thick) < 0.01]
    if thick <= sizes[thin] or not wrong or said.said_length(sizes[thin], text):
        return
    set_dim(one, thin, thick)
    if said.times_said(thick, text) == 1:
        set_dim(one, wrong[0], float(round(1.25 * thick)))  # its size was the thickness


_SPACER = re.compile(
    r"\bspacers?\b|\bstand-?offs?\b|\bwashers?\b|\b(?:distanz|abstand|unterleg)\w*|דיסקית|שייבה|מרווח",
    re.IGNORECASE,
)
_OUTER = re.compile(r"outer|outside|außen|חיצוני", re.IGNORECASE)
_INNER = re.compile(r"inner|inside|innen|bore|hole|loch|bohrung|פנימי|חור", re.IGNORECASE)


def spacer(plan: Plan, facts: Understanding, text: str) -> None:
    """A spacer or a washer has one hole in its middle. Small models plan several holes, or take the
    hole for a thing that needs room around it."""
    holes = all("hole" in cut.kind for cut in plan.cuts)
    if not _SPACER.search(text) or len(plan.pieces) != 1 or not holes:
        return
    if any(number > 1 and "hole" in thing for number, thing in wanted_parts(text)):
        return
    one, sizes = plan.pieces[0], checked_sizes(facts, text)
    outer = next((s.mm for s in sizes if _OUTER.search(s.of)), None)
    clear = next((s.mm for s in sizes if _INNER.search(s.of) and s.mm != outer), None)
    three = said.triple(text)
    if three:
        # "30 x 20 x 10 mm with a 6 mm hole" is a block, and "washer 30 x 8.4 x 3" is round.
        others = [mm for mm in said.lengths_mm(text) if mm not in three.sizes]
        clear = others[0] if len(others) == 1 else None
        if clear is None and not plan.cuts:
            return
    if three and one.shape in {"block", "round"}:
        one.shape, one.inside, one.wall = "block", "solid", None
        one.thing_inside = one.goes_into = None
        for axis, size in enumerate(three.sizes):
            set_dim(one, axis, size)
        if clear:
            rename_needs(plan, {cut.id for cut in plan.cuts}, "hole")
            plan.cuts = [_middle_hole(one.id, "round_hole", clear)]
        return
    if outer and clear and clear < outer - 0.5:
        one.shape, one.inside, one.wall = "round", "open_both", (outer - clear) / 2
        one.thing_inside = one.goes_into = None
        one.width = one.depth = outer
        one.set_room(clear, clear)
        rename_needs(plan, {cut.id for cut in plan.cuts}, one.id)
        plan.cuts = []
        return
    screws = facts.screws
    if clear or len(screws) != 1 or one.inside != "solid" or said_count(screws[0], text):
        return
    gone = {cut.id for cut in plan.cuts}
    plan.cuts = [_middle_hole(one.id, "screw_hole", float(screws[0].size[1:]))]
    rename_needs(plan, gone, "hole")


def _middle_hole(into: str, kind: str, size: float) -> Cut:
    return Cut.model_validate(
        {
            "id": "hole" if into != "hole" else "bore",
            "into": into,
            "side": "top",
            "kind": kind,
            "widths": [size],
        }
    )


_HOLLOW = re.compile(
    r"\b(?:dish|tray|bowl|box|bin|cup|basket|bucket|trough|schale|schüssel|kiste|becher|wanne)\b"
    r"|קערה|קופסה|מגש",
    re.IGNORECASE,
)


def dish(plan: Plan, text: str) -> None:
    """A dish has a rim. Only when the plan is one solid block with nothing cut in from above."""
    name = re.split(r"[,.;:]|\b(?:for|with|that|under|which|für|mit|unter)\b", text, maxsplit=1)[0]
    if len(plan.pieces) != 1 or not _HOLLOW.search(name) or said.goes_over(text):
        return
    one = plan.pieces[0]
    if one.inside != "solid" or one.shape not in {"block", "round"} or along_of(one) != 2:
        return
    if any(cut.side == "top" for cut in plan.cuts) or one.height < 6:
        return
    one.inside, one.wall = "open_top", 2.5
    for cut in plan.cuts:
        if cut.side == "bottom":
            cut.open_at = "none"


_ANGLE = re.compile(
    r"(?<![^\W\d_])(?:eck|metall|montage|stahl|befestigungs)?winkel(?![^\W\d_])"
    r"|\b(?:corner|angle|right[- ]angle|L)[- ]bracket|\bL[- ]angle|\bangle (?:iron|plate)|זוויתן",
    re.IGNORECASE,
)
_ANGLE_SIZES = {
    "leg": re.compile(
        r"\blegs?\b|\barms?\b|schenkel|\bsides?\b|length|long|länge|lang", re.IGNORECASE
    ),
    "wall": NAMES_OF_SIZES["wall"],
    "width": NAMES_OF_SIZES["width"],
    "high": re.compile(r"height|high|tall|hoch|höhe|גובה", re.IGNORECASE),
    "deep": re.compile(r"deep|depth|tief|עומק", re.IGNORECASE),
}


def angle(plan: Plan, facts: Understanding, text: str) -> None:
    """A corner bracket whose two legs lie flat beside each other: the second leg stands up."""
    if not _ANGLE.search(text) or re.search(r"\bflat\b|\bflach", text, re.IGNORECASE):
        return
    if any(p.shape != "block" for p in plan.pieces):
        return
    named: dict[str, float] = {}
    for size in checked_sizes(facts, text):
        for key, words in _ANGLE_SIZES.items():
            if words.search(size.of) and key not in named:
                named[key] = size.mm
                break
    # With every size in the text there is nothing left to guess.
    clear = {"wall", "width", "high", "deep"} <= {*named}
    thin = {min(range(3), key=lambda i, p=p: dims(p)[i]) for p in plan.pieces}
    holes = [c for c in plan.cuts if "hole" in c.kind]
    if len(holes) != len(plan.cuts) or not (clear or (len(thin) == 1 and len(plan.pieces) < 3)):
        return
    if len(thin) == 2 and len(plan.pieces) == 2 and 2 in thin:
        whole: dict[str, float] = dict(zip(["width", "deep", "high"], extent(plan), strict=True))
        whole["wall"] = min(min(dims(p)) for p in plan.pieces)
        if all(abs(whole[key] - size) < 0.6 for key, size in named.items() if key in whole):
            return  # one leg lies, one stands, and every size is right
    sizes = sorted(dims(plan.pieces[0]))
    thick = named.get("wall", sizes[0])
    wide = named.get("width", sizes[1])
    leg = named.get("leg", sizes[2])
    high, deep = named.get("high", leg), named.get("deep", leg)
    if thick > 0.4 * min(wide, high, deep):
        return
    gone = {p.id for p in plan.pieces} | {c.id for c in holes}
    own = [sum(many(c) for c in holes if c.into == p.id) for p in plan.pieces]
    plan.pieces = [
        piece("floor_leg", "block", [wide, deep, thick]),
        piece("wall_leg", "block", [wide, thick, high - thick],
              on="floor_leg", side="top", place="back_edge"),
    ]  # fmt: skip
    plan.cuts = []
    if holes:
        first = holes[0]
        each = max(first.count, len(first.widths))
        each = each if len(holes) > 1 or _EACH.search(text) else max(1, each // 2)
        counts = own if len(own) == 2 and all(own) else [each, each]
        for name, side, each in (("floor_leg", "top", counts[0]), ("wall_leg", "front", counts[1])):
            cut = {"id": f"{name}_holes", "into": name, "side": side, "kind": first.kind,
                   "widths": first.widths[:1], "count": each,
                   "arrange": "row" if each > 1 else "middle"}  # fmt: skip
            plan.cuts.append(Cut.model_validate(cut))
    rename_needs(plan, gone, "floor_leg")


_WALL_BRACKET = re.compile(
    r"\b(?:wall|shelf|load)[- ]?brackets?\b|\bwandwinkel\b|\bregal(?:winkel|träger|halter)\b"
    r"|\bwandkonsole\b|זווית לקיר|תומך מדף",
    re.IGNORECASE,
)
LEAST_REACH = 40.0


def wall_bracket(plan: Plan, text: str) -> None:
    """A wall bracket has an upright plate at the wall and an arm that reaches away from it. Small
    models plan two small bars. A plan that has both, or sizes from the text, stays as it is."""
    if not _WALL_BRACKET.search(text) or len(plan.pieces) > 2:
        return
    if any(p.shape != "block" or p.inside != "solid" or p.count > 1 for p in plan.pieces):
        return
    screws = [c for c in plan.cuts if "hole" in c.kind]
    sizes = [size for p in plan.pieces for size in dims(p)]
    if len(screws) != len(plan.cuts) or any(said.said_length(s, text) for s in sizes):
        return
    if len(plan.pieces) == 2:
        wall, arm = plan.pieces
        upright = wall.depth < 0.4 * min(wall.width, wall.height)
        if upright and arm.side in {"front", "back"} and arm.depth >= LEAST_REACH:
            return
        # The same bracket, planned with the leg for the shelf first
        leg, plate = plan.pieces
        lies = leg.height < 0.4 * min(leg.width, leg.depth) and leg.depth >= LEAST_REACH
        stands = plate.depth < 0.4 * min(plate.width, plate.height)
        if lies and stands and (plate.place == "back_edge" or plate.side == "back"):
            return
    gone = {p.id for p in plan.pieces}
    thick = min(max(min(sizes), 5.0), 8.0)
    plan.pieces = [
        piece("wall_plate", "block", [60, thick, 80]),
        piece("arm", "block", [60, 60, thick], on="wall_plate", side="front", place="bottom_edge"),
        piece("rib", "rib", [thick, 30, 30], on="arm", side="top"),
    ]
    if len({cut.widths[0] for cut in screws}) == 1:
        # Screws that are named one by one stand in one row, and not on each other.
        first = screws[0]
        first.count, first.widths = sum(many(cut) for cut in screws), first.widths[:1]
        first.arrange = "row" if first.count > 1 else first.arrange
        plan.cuts = [first]
        rename_needs(plan, {cut.id for cut in screws[1:]}, first.id)
    for cut in plan.cuts:
        cut.into, cut.side, cut.depth = "wall_plate", "front", None
        cut.spacing = cut.from_edge = None
    rename_needs(plan, gone, "arm")


_EACH = re.compile(r"\b(?:each|every|per|je|jede[mnrs]?)\b|בכל", re.IGNORECASE)
_LEGS = re.compile(r"(?:^|_)(?:legs?|feet|beine?|füße)(?:_|$|\d)")


def legs_below(plan: Plan, text: str) -> bool:
    """Legs are under the thing that they carry, and nothing stands on them."""
    if re.search(r"\bup\b|upside|nach oben", text, re.IGNORECASE):
        return False
    turned = False
    for one in plan.pieces:
        alone = not any(p.on == one.id for p in plan.pieces)
        if _LEGS.search(one.id) and one.on and one.side == "top" and one.count > 2 and alone:
            one.side, turned = "bottom", True
    return turned
