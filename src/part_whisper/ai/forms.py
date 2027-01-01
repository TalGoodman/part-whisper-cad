"""Forms that small models describe almost right: discs with a bore, pulleys, dishes, angles, legs.

Each rule acts only when the plan can not be meant as it stands, or when the text is clear.
"""

from __future__ import annotations

import re

from part_whisper.ai import said
from part_whisper.ai.facts import Understanding, checked_sizes
from part_whisper.ai.inner import NAMES_OF_SIZES
from part_whisper.ai.intent import piece, rename_needs
from part_whisper.ai.plan import Cut, Plan
from part_whisper.ai.room import AXIS_OF, along_of, dims, set_dim


def solid_around_bore(plan: Plan) -> None:
    """A small hole in the middle of a wide opening would be a hole in the air, so the piece is
    solid and has only the small hole."""
    for one in plan.pieces:
        if one.inside != "open_both" or one.shape not in {"round", "block"}:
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
        middle = piece("groove_core", "round", [size - 2 * deep] * 2 + [wide],
                       on=disc.id, side="top")  # fmt: skip
        upper = piece("upper_disc", "round", [size, size, rim], on=middle.id, side="top")
        plan.pieces += [middle, upper]
        plan.cuts.remove(cut)
        for other in plan.cuts:
            if other.into == disc.id and "hole" in other.kind:
                # From the top through all three discs.
                other.into, other.side, other.depth = upper.id, "top", None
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
    r"|\b(?:corner|angle|right[- ]angle|L)[- ]bracket|\bangle (?:iron|plate)|זוויתן",
    re.IGNORECASE,
)
_LEG = re.compile(r"\blegs?\b|\barms?\b|schenkel|\bsides?\b|length|long|länge|lang", re.IGNORECASE)


def angle(plan: Plan, facts: Understanding, text: str) -> None:
    """A corner bracket whose two legs lie flat beside each other: the second leg stands up."""
    if not _ANGLE.search(text) or re.search(r"\bflat\b|\bflach", text, re.IGNORECASE):
        return
    if len(plan.pieces) > 2 or any(p.shape != "block" for p in plan.pieces):
        return
    thin = {min(range(3), key=lambda i, p=p: dims(p)[i]) for p in plan.pieces}
    holes = [c for c in plan.cuts if "hole" in c.kind]
    if len(thin) != 1 or len(holes) != len(plan.cuts):
        return
    named: dict[str, float] = {}
    for size in checked_sizes(facts, text):
        for key, words in {"leg": _LEG, **NAMES_OF_SIZES}.items():
            if words.search(size.of) and key not in named:
                named[key] = size.mm
                break
    sizes = sorted(dims(plan.pieces[0]))
    thick = named.get("wall", sizes[0])
    wide = named.get("width", sizes[1])
    leg = named.get("leg", named.get("height", sizes[2]))
    if thick > 0.4 * min(wide, leg):
        return
    gone = {p.id for p in plan.pieces} | {c.id for c in holes}
    plan.pieces = [
        piece("floor_leg", "block", [wide, leg, thick]),
        piece("wall_leg", "block", [wide, thick, leg - thick],
              on="floor_leg", side="top", place="back_edge"),
    ]  # fmt: skip
    plan.cuts = []
    if holes:
        first = holes[0]
        each = max(first.count, len(first.widths))
        each = each if len(holes) > 1 or _EACH.search(text) else max(1, each // 2)
        for name, side in (("floor_leg", "top"), ("wall_leg", "front")):
            cut = {"id": f"{name}_holes", "into": name, "side": side, "kind": first.kind,
                   "widths": first.widths[:1], "count": each,
                   "arrange": "row" if each > 1 else "middle"}  # fmt: skip
            plan.cuts.append(Cut.model_validate(cut))
    rename_needs(plan, gone, "floor_leg")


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
