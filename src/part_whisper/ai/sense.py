"""Common sense for a plan, before anything is built.

`sensible` repairs slips that leave no doubt about what was meant: three holes that are all in the
middle form a row, and a socket that the user wants 20 mm deep does not go through. `plan_problems`
names what the plan leaves out. The AI gets these sentences once and plans again.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from itertools import islice
from typing import Literal

from part_whisper.ai import ends, forms, inner, inside, intent, said
from part_whisper.ai.draft import DraftProblem
from part_whisper.ai.facts import Understanding, checked_sizes
from part_whisper.ai.fastening import speaks_of_screws
from part_whisper.ai.guard import (
    CUT_THINGS,
    Guard,
    extent,
    missing_counts,
    numbers,
    wanted_parts,
    well_formed,
)
from part_whisper.ai.intent import letter_of
from part_whisper.ai.plan import MOST_CUTS, MOST_PIECES, Cut, Piece, Plan
from part_whisper.ai.room import (
    AXIS_OF,
    PLAY,
    along_of,
    dims,
    face_axes,
    is_flat,
    is_height_of_a_piece,
    set_dim,
)
from part_whisper.ai.standards import CAMERA, CAMERA_HOLE, Standard, standards_in
from part_whisper.ai.wishes import is_square

# --------------------------------------------------------------------------- letters and pictures

_LETTERS = re.compile(
    r"\b(?:letters?(?! (?:box|tray|holder|opener|rack|slot|stand|sorter|[LTUH]\b))|lettering|text"
    r"|(?<!other )words?|writing|written|engrav\w*|emboss\w*|inscription"
    r"|initials?|numbers? on|digits?|labell?ed|monogram"
    r"|schrift\w*|beschrift\w*|buchstaben?|gravur|graviert\w*|aufschrift|initialen"
    r")\b|\b(?:names?|namen?)\b(?! of|[- ](?:tags?|cards?|badges?|plates?) (?:holders?|stands?))"
    r"|(?:אותיות|כיתוב|חריטה|חרוט|טקסט|כתוב|(?<!\w)ה?שם(?!\w))",
    re.IGNORECASE,
)
_SAYS = re.compile(
    r"\b(?:says?|saying|reads?|reading|spells?|mit der aufschrift)\b\W{1,4}[\"'“„«A-Z]"
    r"|\b(?:with|mit)\b[^.]{0,20}[\"“„«][^\"”“»]{1,40}[\"”“»]",
)
_PICTURE = re.compile(
    r"\b(?:logos?|pictures?|photos?|images?|drawings?|icons?|emblems?|symbols?|silhouettes?|motifs?"
    r"|qr[- ]?codes?|bilde?r?|fotos?|motiv\w*|wappen)\b(?! (?:frame|ledge|rail|hook|hanger|shelf"
    r"|holder|stand|wire))"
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
    """The plan after all repairs. Each one works under a guard, see guard.py."""
    rule = Guard(plan, text)
    if cannot_do(text):
        rule(_without_writing, drops=True)
    rule(_without_hole_of_thing, text, drops=True)
    rule(_long_rounds, text)
    rule(inside.box_of_walls, facts, text)
    rule(inside.compartments, facts, text, drops=True)
    rule(inside.no_empty_plates, drops=True)
    rule(inside.rim_around, text, drops=True)
    rule(inside.solid_plate, text)
    rule(inside.hexagonal_holes, text)
    rule(inside.slots_at_both_ends)
    rule(inside.drains, text)
    rule(inside.open_to_the_front, text)
    rule(forms.both_sides, text)
    rule(forms.thick_as_said, text)
    rule(ends.on_board_edge, text, drops=True)
    rule(ends.pointed_strip, facts, text)
    rule(ends.ring_is_open, text, drops=True, spare=said.ball(text))
    rule(ends.cross_handle, text)
    rule(ends.square_socket, text)
    rule(ends.many_holes, text, drops=True)
    rule(ends.frame_around, text)
    rule(ends.round_ends, text, drops=True)
    rule(ends.hole_at_one_end, text)
    rule(forms.spacer, facts, text, drops=True)
    rule(forms.solid_around_bore)
    rule(forms.rod_in_its_own_sleeve, drops=True)
    rule(forms.groove_around, text, drops=True)
    rule(forms.dish, text)
    rule(forms.angle, facts, text)
    rule(forms.wall_bracket, text)
    rule(_legs, text)
    rule(inner.channel, facts, text, drops=True)
    rule(inner.inside_first, text)
    rule(inner.notch_at_the_rim, text)
    rule(inner.connector, text)
    rule(_round_as_said, text)
    rule(_one_plate_for_two, known)
    rule(_one_row)
    rule(_cuts_in_a_row)
    rule(_through_the_face, text)
    rule(_stairs, text)
    rule(intent.holes_in_large_faces)
    rule(_flat_shape, text)
    rule(intent.letter_from_plate, text)
    rule(intent.spout, text, drops=True)
    rule(intent.bushing, text)
    rule(intent.raised_edge, text)
    rule(intent.raised_edges)
    rule(intent.walls_on_floor)
    rule(intent.walls_along_edges)
    rule(intent.flat_base, text)
    rule(intent.holes_in_the_foot, text)
    rule(intent.corner_of_walls, text)
    rule(intent.arms_around)
    rule(intent.clasp, text)
    rule(intent.hook_tip, text)
    rule(intent.boards, text)
    rule(intent.wall_plate, text)
    rule(_lying_things, facts, text)
    rule(_stands_up)
    # A cover of a fan is flat, and air goes through it.
    if not ends.MANY_HOLES.search(text) and not any(thing.spacing for thing in known):
        rule(intent.cap, facts, text, is_square(text), drops=True)
    rule(_exact_openings, text)
    rule(_standard_sizes, facts, text, known, drops=True)
    rule(_right_kinds, text, {float(thing.screw[1:]) for thing in known if thing.screw})
    rule(_depths, facts, text)
    rule(_through_both, text)
    if not well_formed(rule.plan):
        raise DraftProblem(["each name may be used once, and a piece sits on an earlier piece"])
    return rule.plan


def _long_rounds(plan: Plan, text: str) -> None:
    for one in plan.pieces:
        inner.long_round(one, text)


def _right_kinds(plan: Plan, text: str, standard: set[float]) -> None:
    """`standard`: the screws of a motor or a screen in the text. Their holes stay as they are."""
    others = said.other_than_holes(text)
    for cut in plan.cuts:
        _right_kind(cut)
        width = cut.widths[0]
        if cut.kind == "round_hole" and said.is_hole_size(width, text):
            cut.for_thing = False  # no play is added to a width that the user gave to the hole
        if cut.kind != "screw_hole" or len(set(cut.widths)) > 1 or width in standard:
            continue
        # The 3 of "a plate, 3 mm thick" is no width of a hole.
        named = said.said_length(width, text)
        named = named and said.times_said(width, text) > others.count(width)
        if named and (width > 10.5 or not speaks_of_screws(text)):  # the largest screw is M10
            cut.kind = "round_hole"  # "a 5 mm hole" stays 5 mm wide, and is for no M5 screw


_PAIR = (
    r"(?:arms|sides|jaws|walls|legs|cheeks|ears|lugs|flanges|plates|ends|tabs|forks?|uprights|posts"
    r"|shelves|armen?|seiten|wänden?|backen|schenkeln?|wangen|laschen)"
)
_ONE_OF_PAIR = (
    r"(?:arm|side|jaw|wall|leg|cheek|ear|lug|flange|plate|tab|upright|post|seite|wand|backe"
    r"|schenkel|wange|lasche)"
)
_THROUGH_PAIR = re.compile(
    rf"\b(?:through|in|into|across|durch|in)\s+(?:the\s+|die\s+|den\s+)?"
    rf"(?:both|two|2|beiden?|zwei)\b(?:\s+(?:of\s+)?(?:the\s+)?(?:[\w-]+\s+)?{_PAIR}\b|(?=\s*(?:$|[,.;])))"
    rf"|\b(?:through|durch)\s+(?:the|its|die)\s+(?:[\w-]+\s+)?{_PAIR}\b|דרך (?:שני|שתי)"
    rf"|\b(?:through|in|into|durch) (?:each|every|jede[mnrs]?) (?:[\w-]+ )?{_ONE_OF_PAIR}\b",
    re.IGNORECASE,
)
_THING = r"(?:part|thing|piece|spacer|block|body|knob|bushing|tube|cylinder|handle|stack|teil)"
_THROUGH_ALL = re.compile(
    r"(?<!not )(?<!not go )(?<!not going )\b(?:all|right|straight|completely)"
    r" (?:the way )?through\b"
    r"(?! (?:the|an?|its|one|each|every|both)\b"
    rf"(?! (?:whole |entire )?{_THING}\b))"
    r"|\bthrough (?:everything|all of it|all (?:the )?(?:pieces|parts|layers|steps))\b"
    rf"|\bthrough the (?:whole|entire) {_THING}\b"
    r"|\bfrom (?:top to bottom|end to end|side to side|front to back)\b"
    rf"(?! of (?:the|an?|each|every|its) (?!(?:whole |entire )?{_THING}\b))"
    r"|\bdurch das ganze teil\b|\bvon oben bis unten\b",
    re.IGNORECASE,
)


def _through_both(plan: Plan, text: str) -> None:
    """ "A 10 mm hole for the rod through both arms" does not end with the first arm."""
    reaches: tuple[tuple[re.Pattern[str], Literal["pair", "all"]], ...]
    reaches = ((_THROUGH_PAIR, "pair"), (_THROUGH_ALL, "all"))
    for pattern, reach in reaches:
        for match in islice(pattern.finditer(text), 20):
            start = max(text.rfind(sign, 0, match.start()) for sign in (". ", "; ", "\n", ", ")) + 1
            clause = text[start : match.end()]
            sizes = [*said.lengths_mm(clause), *(s.diameter for s in said.screw_sizes(clause))]
            for cut in plan.cuts:
                if cut.kind not in {"round_hole", "screw_hole"} or cut.depth is not None:
                    continue
                if cut.widths[0] in sizes or (not sizes and cut.kind == "round_hole"):
                    cut.go_on(reach)


def _without_writing(plan: Plan) -> None:
    """Holes in the shape of nothing where the name should be are worse than an empty plate."""
    plan.cuts = [
        c for c in plan.cuts if "hole" in c.kind or "hole" in c.id or not _WRITTEN.search(c.id)
    ]
    used = {piece.on for piece in plan.pieces} | {cut.into for cut in plan.cuts}
    kept = [p for p in plan.pieces if p.on is None or p.id in used or not _WRITTEN.search(p.id)]
    plan.pieces = kept


_HOLE_OF_THING = re.compile(
    r"\b(?P<thing>[^\W\d_]{3,})\s+(?:has|have|hat|haben)\b[^.]{0,25}?"
    r"\b(?:hole|bore|opening|core|loch|bohrung|öffnung|kern)\b",
    re.IGNORECASE,
)
_HELD = r"\b(?:for|holds?|carries|für|hält)\s+(?:[^\W\d_]+\s+){0,5}?"


def hole_of_thing(text: str) -> float | None:
    """ "A stand for a roll. The roll has a 40 mm hole": this hole is in the roll. "The plate has a
    40 mm hole" is a wish for the part, so the thing must stand after "for" before."""
    for match in _HOLE_OF_THING.finditer(text):
        before = text[: match.start()]
        if not re.search(rf"{_HELD}{re.escape(match['thing'])}\b", before, re.IGNORECASE):
            continue
        sizes = list(said.lengths_mm(match[0]))
        if len(sizes) == 1:
            return sizes[0]
    return None


def _legs(plan: Plan, text: str) -> None:
    if forms.legs_below(plan, text):
        _height_from_legs(plan, text)


def _height_from_legs(plan: Plan, text: str) -> None:
    """ "45 mm high" is the height of the whole table, so the legs take what is left."""
    heights = {mm for name, mm in said.named_sizes(text) if name == "height"}
    legs = [p for p in plan.pieces if p.side == "bottom" and p.count > 2]
    if len(heights) != 1 or len(legs) != 1:
        return
    more = heights.pop() - extent(plan)[2]
    if more and legs[0].height + more >= 2 and not said.said_length(legs[0].height, text):
        legs[0].height = round(legs[0].height + more, 2)


_ROUND_ONES = re.compile(r"\bholes?\b|\blöcher\b|\bloch\b|\bbohrung(?:en)?\b|חורים?", re.I)
_LONG_ONES = re.compile(
    r"slot|slit|notch|groove|\bopen\b|cut-?out|comb|\brest\b|schlitz|nut\b|kerbe|חריץ|square|rectang|oval"
    r"|\blong\b",
    re.IGNORECASE,
)


def _round_as_said(plan: Plan, text: str) -> None:
    """ "Eight holes of 8 mm" are round, when nothing in the text speaks of slots."""
    if not _ROUND_ONES.search(text) or _LONG_ONES.search(text):
        return
    for cut in plan.cuts:
        if cut.length and re.search(rf"\b{cut.length:g} ?mm deep|\b{cut.length:g} ?mm tief", text):
            cut.depth, cut.length = cut.depth or cut.length, None
        short = not cut.length or cut.length < 1.3 * cut.widths[0]
        if cut.kind in {"slot", "rectangle"} and short and cut.widths[0] < 60:
            cut.kind, cut.length = "round_hole", None
            if cut.open_at != "none" and AXIS_OF[cut.open_at] != 2 and cut.open_at == cut.side:
                cut.side = "top"
            cut.open_at = "none"


def _one_plate_for_two(plan: Plan, known: list[Standard]) -> None:
    """An adapter from one hole pattern to another is one plate with both patterns."""
    patterns = {t.spacing: t for t in known if t.spacing}
    blocks = all(p.shape == "block" and p.inside == "solid" for p in plan.pieces)
    if len(patterns) != 2 or not blocks or len(plan.pieces) < 2:
        return
    small, large = sorted(patterns.values(), key=lambda t: t.spacing)
    if (large.spacing - small.spacing) * 0.7 < float(small.screw[1:]) + 4:
        return
    thick = min(min(dims(p)) for p in plan.pieces)
    gone = {p.id for p in plan.pieces} | {c.id for c in plan.cuts}
    plan.pieces = [intent.piece("plate", "block", [large.face, large.face, thick])]
    plan.cuts = [
        Cut.model_validate(
            {"id": f"{name}_holes", "into": "plate", "side": "top", "kind": "screw_hole",
             "widths": [float(t.screw[1:])], "count": 4, "arrange": "corners", "spacing": t.spacing}
        )
        for name, t in (("outer", large), ("inner", small))
    ]  # fmt: skip
    intent.rename_needs(plan, gone, "plate")


def _without_hole_of_thing(plan: Plan, text: str) -> None:
    hole = hole_of_thing(text)
    if hole is None:
        return
    gone = {c.id for c in plan.cuts if len(c.widths) == 1 and abs(c.widths[0] - hole) < 0.6}
    plan.cuts = [cut for cut in plan.cuts if cut.id not in gone]
    posts = [p for p in plan.pieces if p.shape == "round" and p.on and p.inside == "solid"
             and 0.6 * hole <= max(p.width, p.depth) < hole]  # fmt: skip
    if posts:
        posts[0].goes_into = hole
        intent.rename_needs(plan, gone, posts[0].id)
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


_IN_THE_EDGE = re.compile(
    r"\b(?:in|into|along|on) (?:the |its |one |each )?(?:\w+ )?edges?\b", re.I
)


def _through_the_face(plan: Plan, text: str) -> None:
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
        if _IN_THE_EDGE.search(text):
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
    """Blocks of the same size in a row, or on top of each other, are no stairs. For steps, each
    lower one is deeper by the depth of one step."""
    if not _STEPS.search(text):
        return
    named = [p for p in plan.pieces if re.search(r"step|stair|stufe|tier|level", p.id)]
    steps = named if sum(p.count for p in named) > 1 else list(plan.pieces)
    first = steps[0]
    blocks = all(p.shape == "block" and p.inside == "solid" for p in steps)
    alike = all(abs(a - b) < 0.5 for p in steps for a, b in zip(dims(p), dims(first), strict=True))
    number = sum(p.count for p in steps)
    if not blocks or not alike or not 2 <= number <= MOST_PIECES - len(plan.pieces) + len(steps):
        return
    if any(p.on not in {None, *(s.id for s in steps)} for p in steps):
        return
    gone = {p.id for p in steps}
    rest = [p for p in plan.pieces if p.id not in gone]
    stairs = [
        intent.piece(
            f"step_{index + 1}", "block",
            [first.width, first.depth * (number - index), first.height],
            on=f"step_{index}" if index else None, side="top",
            place="back_edge" if index else "middle",
        )
        for index in range(number)
    ]  # fmt: skip
    plan.pieces = [*stairs, *rest]
    for other in [*rest, *plan.cuts]:
        place = "on" if isinstance(other, Piece) else "into"
        if getattr(other, place) in gone:
            setattr(other, place, "step_1")
    intent.rename_needs(plan, gone, "step_1")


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
        if lies and dims(parent)[along] < 0.5 * sizes[along]:
            continue  # a bar across the end of a post
        if lies and dims(parent)[3 - along - normal] >= across and sizes[along] > across:
            sizes[along], sizes[normal] = sizes[normal], sizes[along]
            for axis in range(3):
                set_dim(piece, axis, sizes[axis])


_FLAT = re.compile(r"\bflat\b|\bplate\b|flach|platte|שטוח|פלטה", re.IGNORECASE)


def _flat_shape(plan: Plan, text: str) -> None:
    """The bars of a flat T lie beside each other, not one on top of the other."""
    if not letter_of(text) or not _FLAT.search(text):
        return
    pieces = {piece.id: piece for piece in plan.pieces}
    for piece in plan.pieces:
        parent = pieces.get(piece.on or "")
        if parent is None or piece.shape != "block" or parent.shape != "block":
            continue
        normal = AXIS_OF.get(piece.side, 2)
        own, its = dims(piece), dims(parent)
        flat = own[normal] == min(own) and its[normal] == min(its)
        if not flat or abs(own[normal] - its[normal]) > 0.01 or piece.side == "center":
            continue
        a, b = (i for i in range(3) if i != normal)
        if letter_of(text) == "+":
            piece.side, piece.place = "center", "middle"
            continue
        across = a if own[a] < own[b] else b
        sides = (("left", "right"), ("front", "back"), ("bottom", "top"))[across]
        piece.side = sides[0] if piece.place == f"{sides[0]}_edge" else sides[1]  # type: ignore
        piece.place = "middle"


_LIES = re.compile(r"\b(?:lies?|lay|lying|flat|side by side|next to each other)\b|liegen"
                   r"|nebeneinander"
                   r"|שוכב|זה לצד זה", re.IGNORECASE)  # fmt: skip


def _lying_things(plan: Plan, facts: Understanding, text: str) -> None:
    """Things that lie in a tray are put in from above, each into a place as long as it is."""
    if not _LIES.search(text) or not re.search(r"\btray\b|\bbox\b|ablage|schale|מגש", text, re.I):
        return
    lengths = [s.mm for s in checked_sizes(facts, text) if re.search(r"length|long|läng", s.of)]
    lengths += [thing.length for thing in standards_in(text) if thing.length]
    for cut in plan.cuts:
        if cut.kind in {"groove", "screw_hole"} or len(set(cut.widths)) > 1:
            continue
        sides = sorted([cut.widths[0], cut.length or cut.widths[0]])
        long = next((v for v in lengths if v > 1.3 * sides[0]), None)
        if long is None or (cut.length and abs(sides[1] - long) > 0.15 * long):
            continue
        cut.widths, cut.length = [sides[0]], long
        cut.side, cut.open_at, cut.kind, cut.depth = "top", "none", "rectangle", None
        cut.for_thing = True
        base = max((p for p in plan.pieces if p.shape == "block"),
                   key=lambda p: p.width * p.depth, default=None)  # fmt: skip
        if base is None:
            return
        cut.into = base.id
        # What stands on the places for the things would be in their way.
        walls = re.compile(r"wall|divider|side|rim|edge")
        gone = {
            p.id for p in plan.pieces
            if p.on == base.id and p.side == "top" and walls.search(p.id)
        }  # fmt: skip
        if not any(p.on in gone for p in plan.pieces) and len(plan.cuts) == 1:
            plan.pieces = [p for p in plan.pieces if p.id not in gone]
            intent.rename_needs(plan, gone, base.id)


_OPENING = (
    r"(?:holes?|bores?|openings?|slots?|slits?|sockets?|notch(?:es)?|grooves?|cutouts?|bohrung(?:en)?"
    r"|l(?:o|ö)ch(?:er)?|öffnung(?:en)?|schlitze?)"
)


def _exact_openings(plan: Plan, text: str) -> None:
    """ "Holes of 4, 5 and 6 mm" are as wide as that. "For 6 mm cables" needs a little more."""
    wide: set[float] = set()
    for pattern in (
        rf"\b{_OPENING}\s+(?:of|with|measuring|von|mit|à)\s+(?:a diameter of )?"
        rf"(?:{said.NUMBER}(?:\s?(?:mm|cm))?(?:\s?,\s?|\s(?:and|und|or)\s)?){{1,12}}"
        r"(?:\s?(?:mm|cm))?",
        rf"{said.NUMBER}\s?(?:mm|cm)[ -](?:[a-z]+ ){{0,2}}{_OPENING}\b",
    ):
        for match in re.finditer(pattern, text, re.IGNORECASE):
            wide |= said.lengths_mm(match[0])
    for cut in plan.cuts:
        if cut.for_thing and all(width in wide for width in cut.widths):
            cut.for_thing = False


def _standard_sizes(plan: Plan, facts: Understanding, text: str, known: list[Standard]) -> None:
    """Hole patterns of motors, fans and screens, and the widths of bearings and batteries.

    A size that the user names always wins over the standard.
    """
    both = {c.spacing for c in plan.cuts} >= {t.spacing for t in known if t.spacing}
    for thing in known:
        if thing.spacing and both and not thing.opening:
            continue
        if thing.spacing:
            _pattern(plan, facts, text, thing)
        elif thing is CAMERA:
            for cut in plan.cuts:
                if cut.kind in {"round_hole", "screw_hole"} and 5.5 < cut.widths[0] < 7:
                    cut.kind, cut.widths, cut.for_thing = "round_hole", [CAMERA_HOLE], False
        else:
            _room_for(plan, text, thing)


_SCREWED_ON = re.compile(
    r"\bmount|\bplate\b|\bbracket|\badapt|\bguard\b|\bgrill|\bscrew|\battach|\bfix|halter|platte"
    r"|befestig|schraub|תושבת|פלטה|מתאם",
    re.IGNORECASE,
)
_ELSEWHERE = re.compile(r"wall|frame|desk|table|base|foot|rail|ceiling|side")


def _pattern(plan: Plan, facts: Understanding, text: str, thing: Standard) -> None:
    pieces = {piece.id: piece for piece in plan.pieces}
    fours = [c for c in plan.cuts if max(c.count, len(c.widths)) == 4 and "hole" in c.kind]
    words = re.compile(r"motor|nema|fan|vesa|monitor|screen|mount")
    # Four holes for the wall or the frame are no holes for the motor.
    fours = [c for c in fours if words.search(c.id) or not _ELSEWHERE.search(c.id)]
    fours.sort(key=lambda c: (not words.search(c.id), c.kind != "screw_hole"))
    width = float(thing.screw[1:])
    if fours and fours[0].spacing and said.said_length(fours[0].spacing, text):
        return
    named = [float(s.size[1:]) for s in facts.screws if said.names_screw(text, s.size)]
    if fours and len(named) == 1 and abs(fours[0].widths[0] - named[0]) < 0.6:
        width = named[0]
    if not fours and not _SCREWED_ON.search(text):
        return
    disc = pieces[fours[0].into] if fours else plan.pieces[0]
    wide = 1.4143 * thing.spacing + width + 3
    if disc.shape == "round" and disc.width < wide:
        if said.said_length(disc.width, text) and not facts.screws:
            # A round part of this width ends before the corners of the pattern.
            plan.cuts = [cut for cut in plan.cuts if not fours or cut is not fours[0]]
            return
        disc.width = disc.depth = float(round(wide + 1))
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
    if not thing.opening or ends.MANY_HOLES.search(text):
        return
    around = [c for c in plan.cuts if c.into == cut.into and c is not cut
              and AXIS_OF[c.side] == AXIS_OF[cut.side] and max(c.count, len(c.widths)) == 1
              and c.kind == "round_hole"]  # fmt: skip
    if around and said.said_length(around[0].widths[0], text):
        return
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


def _room_for(plan: Plan, text: str, thing: Standard) -> None:
    """A hole that is nearly as wide as the bearing or battery gets its true width."""
    for cut in plan.cuts:
        if cut.kind not in {"round_hole", "rectangle", "slot"}:
            continue
        for index, width in enumerate(cut.widths):
            if 0 <= width - thing.diameter <= 1.0 or abs(width - thing.diameter) < 0.3:
                cut.widths[index] = thing.diameter
                cut.for_thing = True
    fits = any(thing.diameter in cut.widths for cut in plan.cuts)
    inside = any(p.thing_inside == thing.diameter for p in plan.pieces)
    if thing.bore and not fits and not inside:
        # The AI has made a hole for the shaft. The bearing itself needs a place, too.
        for cut in plan.cuts:
            single = cut.kind == "round_hole" and cut.count == 1 and len(cut.widths) == 1
            if single and not said.said_length(cut.widths[0], text):
                cut.widths, cut.for_thing, cut.depth = [thing.diameter], True, None
                break
        else:
            _add_seat(plan, thing)
    for cut in plan.cuts:
        if thing.bore and cut.for_thing and thing.diameter in cut.widths:
            cut.kind = "round_hole"
            cut.depth = thing.length if cut.depth is None or cut.depth < thing.length else cut.depth


def _add_seat(plan: Plan, thing: Standard) -> None:
    """The place for a bearing that the AI has only written about."""
    solid = [p for p in plan.pieces if p.shape in {"block", "round"} and p.inside == "solid"]
    named = [p for p in solid if re.search(r"bearing|seat|holder|hub|lager", p.id)]
    upper = named or [p for p in solid if p.on and not intent.lies(p)] or solid
    if not upper or len(plan.cuts) >= MOST_CUTS:
        return
    host = upper[0]
    side = "front" if host.on and host.shape == "block" and not intent.lies(host) else "top"
    seat = {"id": "bearing_seat", "into": host.id, "side": side, "kind": "round_hole",
            "widths": [thing.diameter], "depth": thing.length, "for_thing": True}  # fmt: skip
    if all(one.id != "bearing_seat" for one in [*plan.pieces, *plan.cuts]):
        plan.cuts.append(Cut.model_validate(seat))


def _right_kind(cut: Cut) -> None:
    """A round hole with a length is a long one. A thing that lies in it needs four corners."""
    if cut.kind == "round_hole" and cut.length and len(cut.widths) == 1:
        if cut.length > 1.2 * cut.widths[0] and cut.length != cut.depth:
            cut.kind = "rectangle" if cut.for_thing and cut.open_at == "none" else "slot"
        else:
            cut.length = None


_GOES_DEEP = re.compile(
    r"\b(?:go|push|insert|sit|reach|plug|hole|socket|bore|slide|steck|loch|bohrung)\w*\b[^.]{0,40}"
    r"\b(?:deep|tief)\b|\bdeep (?:holes?|sockets?)|עומק",
    re.IGNORECASE,
)
""" "Each rod goes 20 mm deep" is about a hole, "a shelf 50 mm deep" is not"""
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
        if cut.kind == "round_hole" and deep and for_things and _GOES_DEEP.search(text):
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
                if thick < cut.depth + 2 and not said.said_length(thick, text):
                    # A tray needs a floor below the things.
                    thick = float(round(cut.depth + 3))
                    set_dim(piece, normal, thick)
            elif cut.for_thing and _KEEPS.search(text) and piece.on is None and narrow < 60:
                cut.depth = round(max(thick - 3.0, min(1.2 * narrow, 25.0)), 1)
        if _cuts_in_two(piece, cut):
            least = 12.0 if normal == 2 else 6.0
            if thick < least and not said.said_length(thick, text):
                set_dim(piece, normal, least + 3)
                thick = least + 3
            cut.depth = round(0.6 * thick, 1)
            if cut.open_at == "none" and cut.length is None and cut.count == 1:
                # A card needs the whole length, and a short slit holds nothing.
                cut.length = dims(piece)[_long_axis(piece, cut)]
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
    r"|\bsigns?\b|\blabels?\b|\btags?\b|\bbadges?\b|schild|plakette|שלט|תג"
    r"|würfel|scheibe|platte|klotz|keil|zylinder|פלטה|קוביה|דיסק",
    re.IGNORECASE,
)
_WALL = re.compile(r"(?:^|_)(?:wall|plate|board|panel|shelf|floor|base|foot|side)(?:_|$|\d)")


def plan_problems(plan: Plan, facts: Understanding, text: str, known: list[Standard]) -> list[Gap]:
    """What the plan leaves out, each in one sentence for the AI."""
    gaps: list[Gap] = []
    gaps += _unmade_needs(plan, bool(cannot_do(text)))
    gaps += _unused_sizes(plan, facts, text, known)
    gaps += _letter_shape(plan, text)
    gaps += _counted(plan, text)
    gaps += _unnamed_pieces(plan, text)
    first = plan.pieces[0]
    lonely = len(plan.pieces) == 1 and not plan.cuts and first.inside == "solid"
    if lonely and first.shape in {"block", "round"} and not _PLAIN.search(text):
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
                    f"{piece.id} is only a thin bar of {w:g} x {d:g} x {h:g} mm. A wall or plate "
                    "is large in two directions and thin in one"
                )
            )
    size = said.hole_to_fill(text)
    if size and not any(w == size for cut in plan.cuts for w in cut.widths):
        gaps += _fits_a_hole(plan, size, text)
    gaps += _places_for(plan, known)
    board = said.board_edge(text)
    if board and not ends.holds_board(plan, board, text):
        gaps.append(
            Gap(
                f"nothing holds on to the board. Cut a slot into a block from its side, {board:g} "
                "mm wide and open at the back",
                f"a slot for the edge of the {board:g} mm board",
            )
        )  # fmt: skip
    pointed = any(c.kind in {"slot", "groove", "rectangle"} for c in plan.cuts)
    if _V_SHAPE.search(text) and pointed:
        # Nothing that the AI could do better: our cuts have straight sides.
        gaps.append(Gap("", "the V shape of the notch (its sides are straight)"))
    if _TILT.search(text) and all(p.shape not in {"wedge", "cone", "point"} for p in plan.pieces):
        gaps.append(Gap("", "the tilt (everything in it is upright)"))
    if ends.POINTED.search(text) and all(
        p.shape not in {"wedge", "cone", "point"} for p in plan.pieces
    ):
        gaps.append(
            Gap("the text wants a pointed end. Use a piece of shape point", "a pointed end")
        )
    if ends.ROUND_ENDS.search(text) and not any(
        p.has_round_ends or p.shape == "round" for p in plan.pieces
    ):
        gaps.append(Gap("", "round ends"))
    bent = any(c.kind == "round_hole" for c in plan.cuts) or any(
        p.inside != "solid" and p.shape == "round" for p in plan.pieces
    )
    if _HALF_ROUND.search(text) and not bent:
        gaps.append(Gap("", "the half round shape"))
    gaps += _too_high(plan, text)
    gaps += [
        Gap(f"nothing takes the {size:g} mm {thing}. Plan an opening or a hollow piece for each of "
            f"them, {size:g} mm wide, with for_thing or thing_inside",
            f"a place for the {size:g} mm {thing}")
        for size, thing in inner.things_to_take(text) if not inner.takes(plan, size)
    ]  # fmt: skip
    if thick := intent.goes_around(plan, text):
        gaps.append(
            Gap(f"nothing leaves room for the {thick:g} mm. Plan a bridge that is "
                f"{thick + 1:g} mm deep, a plate that hangs down behind it and one in front of it",
                f"room for the {thick:g} mm")
        )  # fmt: skip
    if (hole := hole_of_thing(text)) and not any(
        min(dims(p)[i] for i in range(3) if i != along_of(p)) < hole for p in plan.pieces
        if p.on and p.shape in {"round", "block", "hexagon"}
    ):  # fmt: skip
        gaps.append(Gap(f"the thing has a hole of {hole:g} mm. Plan a round upright post that goes "
                        f"into it, with goes_into {hole:g}"))  # fmt: skip
    return gaps


_PIECE_WORD = re.compile(
    r"(?:^|_)(?:wall|plate|foot|base|arm|tip|lip|rim|post|rod|hook|peg|pegs|shelf|bar|spout|collar"
    r"|flange|hole|holes|slot|slots|notch|notches|groove|grooves|socket|sockets)$"
)


_TILT = re.compile(
    r"\btilt|\binclined?\b|\bsloped?\b|\bslanted\b|\bleans?\b|\bat an angle\b"
    r"|\bgeneigt|\bschräg|נוטה|בשיפוע",
    re.IGNORECASE,
)
_HALF_ROUND = re.compile(
    r"\bhalf[- ]?(?:round|circle)|\bsemi-?circ|\bhalbrund|\bhalbkreis", re.IGNORECASE
)
_V_SHAPE = re.compile(
    r"\bv[- ]?(?:shaped?|form\w*|förmig\w*|notch\w*|grooves?|cuts?|slots?|nut|kerbe)\b",
    re.IGNORECASE,
)


def _too_high(plan: Plan, text: str) -> list[Gap]:
    """ "A bookend, 120 mm high" is 120 mm high as a whole."""
    heights = {mm for name, mm in said.named_sizes(text) if name == "height"}
    if len(heights) != 1 or is_height_of_a_piece(text) or len(plan.pieces) < 2:
        return []
    if _STEPS.search(text) or re.search(
        r"\b(?:each|je|every|jeweils)\b|כל אחת?", text, re.IGNORECASE
    ):
        return []
    high, whole = next(iter(heights)), extent(plan)[2]
    if whole <= 1.2 * high:
        return []
    return [Gap(f"the whole part is {whole:.0f} mm high, but the text says {high:g} mm. The "
                "heights of pieces that stand on each other add up")]  # fmt: skip


def _places_for(plan: Plan, known: list[Standard]) -> list[Gap]:
    """A bearing or a battery needs an opening of its own width."""
    gaps = []
    for thing in known:
        if thing.spacing or thing is CAMERA:
            continue
        sizes = [w for cut in plan.cuts for w in cut.widths]
        sizes += [v for p in plan.pieces for v in (p.thing_inside, p.goes_into) if v]
        wanted = [v for v in (thing.diameter, thing.bore) if v]
        if not any(abs(size - value) < 0.6 for size in sizes for value in wanted):
            gaps.append(
                Gap(f"there is no place for it: {thing.sentence}. Cut an opening of "
                    f"{thing.diameter:g} mm with for_thing true", f"a place for the {thing.name}")
            )  # fmt: skip
    return gaps


def _unmade_needs(plan: Plan, letters: bool) -> list[Gap]:
    """A need that is made by a "back_wall" although there is no wall. Other names, such as "shape"
    or "top_surface", only say what the piece is for."""
    names = [piece.id for piece in plan.pieces] + [cut.id for cut in plan.cuts]
    used = {need.by for need in plan.must_have}
    spare = [p.id for p in plan.pieces if p.id not in used]
    gaps = []
    for need in plan.must_have:
        if any(need.by in name or name in need.by for name in names):
            continue
        if not _PIECE_WORD.search(need.by):
            continue
        if letters and (_WRITTEN.search(need.by) or _LETTERS.search(need.what)):
            continue
        last = need.by.rsplit("_", 1)[-1].rstrip("s")
        if any(last in name for name in names):
            continue
        if spare and not CUT_THINGS.search(need.by):
            spare.pop(0)  # the same piece under another name
            continue
        gaps.append(
            Gap(f'"{need.what}" is made by {need.by}, but there is no piece or cut with this name. '
                "Add it")
        )  # fmt: skip
    return gaps


def _unused_sizes(plan: Plan, facts: Understanding, text: str, known: list[Standard]) -> list[Gap]:
    shown = [*numbers(plan), *extent(plan)]
    bounds = {facts.max_size.x, facts.max_size.y, facts.max_size.z} if facts.max_size else set()
    standard = {thing.face for thing in known} | {CAMERA.diameter if CAMERA in known else 0}
    gaps = []
    for size in checked_sizes(facts, text):
        if size.unit == "deg" or size.mm in bounds or size.mm in standard:
            continue
        upright = re.search(r"^(?:total |overall |whole )?height$", size.of.strip(), re.IGNORECASE)
        # "A wall plate 80 x 80 mm" can also be planned lying on its back.
        if upright and any(name == "height" for name, _ in said.named_sizes(text)):
            numbers_here = [*(p.height for p in plan.pieces), extent(plan)[2],
                            *(v for cut in plan.cuts for v in (cut.length, cut.depth)
                              if v)]  # fmt: skip
        else:
            numbers_here = shown
        if said.is_frame_width(size.mm, text, shown):
            continue
        near = (size.mm, size.mm * 2, size.mm / 2 if "radius" in size.of else size.mm)
        if any(-0.6 <= number - value <= 1.1 for number in numbers_here for value in near[:2]):
            continue
        gaps.append(
            Gap(
                f"the size {size.mm:g} mm ({size.of}) of the text is in no piece and no cut. Use it"
            )
        )
    return gaps


def _letter_shape(plan: Plan, text: str) -> list[Gap]:
    letter = letter_of(text)
    if not letter:
        return []
    joined = len([p for p in plan.pieces if p.shape == "block" and p.count == 1])
    if letter == "+":
        if joined >= 2:
            return []
        return [
            Gap("the text wants a cross. Plan two bars that cross, the second with side center")
        ]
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


_PIECES = {
    "spout": "spout|tube|neck|nozzle|outlet|pipe",
    "rod": "rod|post|pole|bar|pin|stem|shaft|mandrel|column|cylinder",
    "post": "rod|post|pole|bar|stem|column|upright",
    "lip": "lip|rim|edge|ledge|flange|border|wall|stop|front|ridge",
    "rim": "lip|rim|edge|ledge|flange|border|wall|ring",
    "edge": "lip|rim|edge|ledge|flange|border|wall|stop|front|ridge",
    "hook": "hook|arm|tip|peg|finger",
    "foot": "foot|base|plate|stand|feet",
    "base": "foot|base|plate|stand|feet|bottom|floor",
    "handle": "handle|grip|bail",
    "stem": "stem|rod|post|pin|shaft|neck",
    "collar": "collar|ring|rim|flange|sleeve",
    "flange": "flange|rim|collar|plate|disc|ring",
    "sleeve": "sleeve|tube|socket|ring|collar",
    "peg": "peg|pin|rod|hook|stud",
    "arm": "arm|hook|bar|peg|bracket|shelf",
}
"""Pieces that a text can ask for, and the names under which a plan may have them"""
_ASKED_PIECE = re.compile(
    r"(?:\bwith\b|\band\b|\bhas\b|[,:])\s+(?:an?|one)\s+(?:(?!\b(?:for|of|hole|opening)\b)[\w.,-]+\s+){0,6}?"
    rf"(?P<piece>{'|'.join(_PIECES)})\b(?!\s+(?:of|hole|thick|length|width|is)\b)",
    re.IGNORECASE,
)


def _unnamed_pieces(plan: Plan, text: str) -> list[Gap]:
    """ "With a 10 mm wide spout": a piece has to be this spout, and a hole is none."""
    names = [piece.id for piece in plan.pieces]
    gaps = []
    for match in _ASKED_PIECE.finditer(text):
        piece = match["piece"].lower()
        # "A groove around its edge" wants no further edge.
        before = text[: match.start("piece")]
        own = re.search(r"\b(?:its|the|ihren|den) \w*$", before, re.IGNORECASE)
        own = own or said.belongs_to_thing(before)
        if own or any(re.search(_PIECES[piece], name) for name in names):
            continue
        gaps.append(
            Gap(
                f"the text wants a {piece}. Plan a piece for it and call it {piece}",
                f"{'an' if piece[0] in 'aeiou' else 'a'} {piece}",
            )
        )
    return gaps


def _counted(plan: Plan, text: str) -> list[Gap]:
    return [
        Gap(f"the text wants {number} {thing}, but the plan does not have {number} of them",
            f"{number} {thing}")
        for number, thing in missing_counts(plan, text)
    ]  # fmt: skip


def _fits_a_hole(plan: Plan, size: float, text: str) -> list[Gap]:
    """A bushing for a hole needs a body that goes in, and a rim that stays out."""
    if intent.fits_hole(plan, size, needs_body=bool(intent.GOES_IN.search(text))):
        return []
    return [
        Gap(
            f"the part goes into a hole of {size:g} mm. Plan a round flat rim that is about "
            f"{size + 12:.0f} mm wide and stays outside, and under it a round body with goes_into "
            f"{size:g}. An opening through both has to go through both pieces"
        )
    ]


__all__ = ["PLAY", "Gap", "cannot_do", "plan_problems", "sensible", "wanted_parts"]
