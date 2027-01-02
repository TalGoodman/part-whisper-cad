"""Rules for new parts that our own code can keep better than an AI.

Nothing that nobody asked for, and room around things that go into or over the part.
"""

from __future__ import annotations

import re
from typing import Any

from part_whisper.ai.facts import (
    SaidSize,
    Shape,
    Understanding,
    checked_sizes,
    largest_size,
)
from part_whisper.ai.fastening import no_screws, true_screws
from part_whisper.ai.said import area, named_sizes, screw_sizes, size_list, times_said, triple
from part_whisper.recipe.formula import FormulaError, evaluate
from part_whisper.recipe.schema import (
    Block,
    Boss,
    Chamfer,
    CircularPattern,
    Cylinder,
    EdgesBetween,
    Fillet,
    Hole,
    LinearPattern,
    Mirror,
    Slot,
)

_ROUNDED = re.compile(
    r"\bround(?:ed|ing)?\b[^.]{0,20}\b(?:corner|edge)|\b(?:corner|edge)s?\b[^.]{0,20}\bround"
    r"|fillet|chamfer|bevel|\bsmooth|\bsoft\b|no sharp|not sharp|comfortab|ergonom"
    r"|abgerundet|rundung|abrund|runde[nr]? (?:ecken|kanten)|\bfase|angefast|scharfe? kante"
    r"|glatte? kante|bequem|מעוגל|עיגול|פאזה|קצוות חדים|פינות חדות|פינות עגולות|נוח",
    re.IGNORECASE,
)
_SUNK = re.compile(
    r"counter ?-?(?:sunk|sink|bor)|\bsunk|\bflush|recessed|flat ?-?head|heads? (?:disappear|hidden)"
    r"|(?:hide|hidden) (?:the )?(?:screw|head)|versenk|senkkopf|senkschraub|bündig|eingelassen"
    r"|שקוע|משוקע|ראש שטוח|קוניי?ם?\b",
    re.IGNORECASE,
)
_WITH_HOLE = re.compile(
    r"\b(?:with|has|have|and|plus)\b(?:\W+\w+){0,4}?\W+(?:holes?|opening|slots?)\b"
    r"|\b(?:holes?|slots?|openings?)\b(?:\W+\w+){0,4}?\W+(?:in|through) (?:the|its) "
    r"(?:top|middle|cent|lid|bottom|floor|cap)|drain|so (?:that )?(?:the )?water"
    r"|\b(?:mit|und|hat)\b(?:\W+\w+){0,4}?\W+(?:loch|löcher\w*|öffnung\w*|schlitz\w*|bohrung\w*)\b"
    r"|abfluss|ablauf|abtropf|עם(?:\W+\w+){0,3}?\W+(?:חור|חורים|פתח|חריץ)|ניקוז",
    re.IGNORECASE,
)

LOADED_CORNER = "The inner corner is rounded, because it carries the load."
GAP, WALL = 0.4, 2.0
"""Room around a thing that goes in or over, and the wall around it, in mm"""


def asks_rounding(text: str) -> bool:
    return bool(_ROUNDED.search(text))


def asks_sunk(text: str) -> bool:
    return bool(_SUNK.search(text))


_SCREW_HOLES = re.compile(
    r"\bscrew[- ]?holes?\b|\bholes? for (?:\w+ ){0,2}?(?:M ?\d+\b|screws?)"
    r"|schraub\w*löcher\w*|\bM ?\d+[- ]löcher\w*"
    r"|(?:löcher\w*|loch|bohrung\w*) für (?:\w+ ){0,2}?(?:M ?\d+\b|schraub\w*)"
    r"|(?:חורים|חור) ל(?:ברגי|בורג|ברגים|[- ]?M ?\d)",
    re.IGNORECASE,
)


_NO_HOLES = re.compile(
    r"\b(?:no|without(?: any)?|ohne) (?:holes?|löcher)\b|(?:בלי|ללא) חורים", re.IGNORECASE
)


def asks_hole(text: str) -> bool:
    """A hole in the part itself. "A plug for a hole" does not ask for one, and screws are named."""
    rest = _NO_HOLES.sub(" ", _SCREW_HOLES.sub("screws", text))
    return bool(_WITH_HOLE.search(rest))


def without_decoration(
    features: list[Any], facts: Understanding, text: str
) -> tuple[list[Any], list[str]]:
    """Leave out roundings and bevels that nobody asked for, and sunk screw heads.

    The rounded inner corner of a part that carries weight has a purpose. It stays, and the
    sentence that names the purpose comes back with the features.
    """
    reasons: list[str] = []
    gone: set[str] = set()
    kept: list[Any] = []
    rounding = asks_rounding(text)
    carries = facts.load is not None or facts.shape in {"bracket", "hook"}
    sunk = asks_sunk(text) or facts.shape == "foot"
    for feature in features:
        if isinstance(feature, Fillet | Chamfer) and not rounding:
            inner = all(
                isinstance(e, EdgesBetween) and _is_inner(e.faces, features) for e in feature.edges
            )
            if not (isinstance(feature, Fillet) and inner and carries):
                gone.add(feature.id)
                continue
            reasons = [LOADED_CORNER]
        if isinstance(feature, LinearPattern | CircularPattern | Mirror) and gone & set(feature.of):
            left = [name for name in feature.of if name not in gone]
            if not left:
                gone.add(feature.id)
                continue
            feature = feature.model_copy(update={"of": left})
        if isinstance(feature, Hole) and feature.style != "plain" and not sunk:
            plain = {"style": "plain", "head_diameter": None, "head_depth": None}
            feature = feature.model_copy(update=plain)
        kept.append(feature)
    return kept, reasons


_FOR_HOLES = re.compile(
    r"hole|screw|bolt|bore|drill|mount|attach|fasten|fix|hang|wall|hook|shaft|axle|rod\b|pin\b|pipe"
    r"|tube|cable|drain|vent|through|open|slot|loch|löcher|schraub|bohr|montage|befestig|wand|welle"
    r"|achse|rohr|kabel|durch|öffnung|חור|בורג|ברגים|קיר|ציר|צינור|כבל|פתח|הרכבה|לתלות",
    re.IGNORECASE,
)


def without_stray_holes(features: list[Any], text: str) -> list[Any]:
    """A plain block or plate has no holes when nothing in the text could need one."""
    if _FOR_HOLES.search(text):
        return features
    stray = {f.id for f in features if isinstance(f, Hole | Slot)}
    return [
        f
        for f in features
        if f.id not in stray and not (stray & set(getattr(f, "of", []))) and f.type != "boss"
    ]


def _is_inner(faces: list[str], features: list[Any]) -> bool:
    """Between a wall and something that sticks out of it."""
    names = [name.split(".", 1) for name in faces]
    if any("inner" in side or side.startswith(("wall_", "floor_")) for _, side in names):
        return True
    owners = {owner for owner, _ in names}
    bodies = {f.id for f in features if isinstance(f, Block | Cylinder | Boss)}
    return len(owners) == 2 and owners <= bodies


def honest_summary(summary: str, features: list[Any], text: str = "") -> str:
    """The summary without the decoration and the screw holes that were left out."""
    if no_screws(text):
        pattern = r",? (?:with|and|for) (?:[^\W\d_]+ ){0,3}?screws?\b[^,.]*"
        summary = re.sub(pattern, "", summary, flags=re.IGNORECASE)
    if not any(isinstance(f, Fillet) for f in features):
        pattern = r",? (?:with|and) (?:\w+ )?(?:rounded|filleted) (?:\w+ )?(?:corners?|edges?)"
        summary = re.sub(pattern, "", summary)
        summary = re.sub(r"\brounded (?=corner|edge)", "", summary, flags=re.IGNORECASE)
    if not any(isinstance(f, Chamfer) for f in features):
        pattern = r",? (?:with|and) (?:\w+ )?(?:beveled|bevelled|chamfered) (?:corners?|edges?)"
        summary = re.sub(pattern, "", summary)
    if not any(getattr(f, "style", "plain") == "countersunk" for f in features):
        summary = re.sub(r"\bcountersunk\s+", "", summary, flags=re.IGNORECASE)
    return summary


# --------------------------------------------------------------------------- facts

_OWN = re.compile(r"\b(?:cap|lid|cover|plug|part|own|stopper|wall|height|depth|rim|length)\b", re.I)


def _right_name(size: SaidSize, found: list[tuple[str, float]]) -> SaidSize:
    """ "10 mm thick" is a thickness, also when the AI called it a height."""
    names = {name for name, mm in found if abs(mm - size.mm) < 1e-3}
    if len(names) != 1 or "diam" in size.of.casefold():
        return size
    (name,) = names
    others = ("height", "width", "length", "depth", "thickness")
    if name in size.of.casefold() or size.of.casefold().strip() not in others:
        return size
    return size.model_copy(update={"of": name})


_LIST_NAMES = ("width", "depth", "height")


def _box_names(facts: Understanding, text: str) -> Understanding:
    """ "80 x 60 x 40" and "3 by 2 inches and 1.5 deep" are a width, a depth and a height, in this
    order, whatever the AI says."""
    three = triple(text)
    flat = area(text)
    if three and facts.shape in {"box", "lid", "block"}:
        # The lid of a box needs no height of the box.
        listed = list(three.sizes[:2] if facts.shape == "lid" else three.sizes)
        left = list(facts.sizes)
        for mm in three.sizes:
            same = next((s for s in left if abs(s.mm - mm) < 1e-3), None)
            if same:
                left.remove(same)
        named = [
            SaidSize(said="", of=name, value=mm, unit="mm")
            for name, mm in zip(_LIST_NAMES, listed, strict=False)
        ]
        return facts.model_copy(update={"sizes": [*named, *left]})
    if facts.shape not in {"box", "lid"} or flat is None:
        return facts
    left = list(facts.sizes)
    named = []
    for name, mm in zip(_LIST_NAMES, flat, strict=False):
        size = next((s for s in left if abs(s.mm - mm) < 1e-3), None)
        if size is None:
            size = SaidSize(said="", of=name, value=mm, unit="mm")
        else:
            left.remove(size)
        named.append(size.model_copy(update={"of": name}))
    plain = re.compile(r"^(?:inner |inside |outer )?(?:depth|width|length|height)$", re.IGNORECASE)
    others = [s for s in left if plain.match(s.of.replace("_", " "))]
    if len(others) == 1:
        left = [s.model_copy(update={"of": "height"}) if s is others[0] else s for s in left]
    return facts.model_copy(update={"sizes": [*named, *left]})


_HOLE_SIZE = re.compile(r"(?:hole|bore|opening)(?!.*(?:spac|dist|edge|depth|deep|length))", re.I)


def hole_larger_than_part(facts: Understanding, text: str) -> str | None:
    """ "A plate 40 x 40 mm with a hole of 60 mm": one sentence about it, for the user."""
    three = triple(text)
    sides = (three.width, three.depth) if three else area(text)
    if facts.shape not in {"plate", "block"} or sides is None:
        return None
    holes = [size.mm for size in facts.sizes if _HOLE_SIZE.search(size.of)]
    if not holes or max(holes) < min(sides):
        return None
    one, two = sides
    return f"A hole of {max(holes):g} mm does not fit into a part of {one:g} x {two:g} mm."


def sharper_facts(facts: Understanding, text: str) -> Understanding:
    """What plain rules read more surely than an AI: lists of sizes, and how many screws."""
    changes: dict[str, Any] = {}
    if facts.wish == "part" and _FIGURE.search(text) and not facts.sizes and not facts.screws:
        return facts.model_copy(update={"wish": "organic_shape"})
    if limits := largest_size(facts.max_size, text):
        # "At most 35 x 35 x 20 mm" is a limit, no size of the part.
        rest = [size for size in facts.sizes if size.mm not in limits]
        facts = facts.model_copy(update={"sizes": rest})
    thick = [screw.diameter for screw in screw_sizes(text)]
    if thick:
        # "5 mm screws" names the screw, no size of the part.
        rest = [
            size
            for size in facts.sizes
            if times_said(size.mm, text) != 1 or all(abs(size.mm - mm) > 0.01 for mm in thick)
        ]
        facts = facts.model_copy(update={"sizes": rest})
    sizes = size_list(text)
    if sizes and facts.shape == "round":
        outer, inner, height = sizes
        names = zip(("outer diameter", "inner diameter", "height"), sizes, strict=True)
        changes["sizes"] = [SaidSize(said=text[:80], of=n, value=v, unit="mm") for n, v in names]
        changes["task"] = (
            f"{facts.task.rstrip('.')}. The outer diameter is {outer:g} mm, the inner diameter "
            f"{inner:g} mm and the height {height:g} mm."
        )
    elif facts.wish == "part" and (facts.sizes or triple(text)):
        # Small models overlook one of three sizes.
        facts = _box_names(facts, text)
        listed = facts.shape in {"box", "lid", "block"} and (area(text) or triple(text))
        found = [] if listed else named_sizes(text)
        known = {round(size.mm, 4) for size in facts.sizes}
        new = [(name, mm) for name, mm in named_sizes(text) if round(mm, 4) not in known]
        renamed = [_right_name(size, found) for size in facts.sizes]
        if renamed != facts.sizes:
            changes["sizes"] = renamed
        if new:
            more = [SaidSize(said="", of=n, value=round(mm, 4), unit="mm") for n, mm in new]
            changes["sizes"] = [*renamed, *more]
        sizes_now = [(s.of, s.value, s.unit) for s in changes.get("sizes", facts.sizes)]
        changes.setdefault("sizes", facts.sizes)
        if triple(text) and facts.shape in {"box", "block"}:
            listed = " x ".join(f"{value:g}" for _, value, _ in sizes_now[:3])
            changes["task"] = (
                f"{facts.task.rstrip('.')}. Width, depth and height are {listed} mm in this order."
            )
    changes["screws"] = true_screws(facts, text)
    return facts.model_copy(update=changes)


_FIGURE = re.compile(
    r"\b(?:figures?|figurines?|statues?|statuettes?|sculptures?|figur(?:en)?|skulptur(?:en)?|statuen?)\b"
    r"(?! (?:stand|holder|base)|ständer|halter)|(?:^| )(?:פסל|פסלון|בובה|בובת)(?= |$)",
    re.IGNORECASE,
)


def object_size(facts: Understanding, text: str) -> float | None:
    """The width of the thing that the part goes over or into."""
    if facts.shape not in {"cap", "plug"}:
        return None
    lengths = [s for s in checked_sizes(facts, text) if s.unit != "deg"]
    others = [s for s in lengths if not _OWN.search(s.of.replace("_", " "))]
    return max(s.mm for s in others) if others else None


def give_room(
    features: list[Any], sizes: dict[str, float], facts: Understanding, text: str
) -> tuple[list[Any], dict[str, tuple[str, float]]]:
    """A cap for a 25 mm tube is wider than 25 mm inside, a plug for a 25 mm hole narrower.

    Small models often give the part itself the size of the thing. Only a body whose width is
    exactly that size is changed. Returns new parameters as {id: (label, value)}.
    """
    thing = object_size(facts, text)
    name = next((n for n, v in sizes.items() if thing and abs(v - thing) < 1e-3), None)
    if thing is None or name is None:
        return features, {}
    added: dict[str, tuple[str, float]] = {}

    def need(wanted: str, label: str, value: float) -> str:
        known = next((n for n in sizes if n == wanted or n.startswith(f"{wanted}_")), None)
        if known and 0 < sizes[known] <= 4 * value:
            return known
        added[wanted] = (label, value)
        return wanted

    result: list[Any] = []
    for index, feature in enumerate(features):
        exact = str(getattr(feature, "diameter", "")).strip() == name
        if facts.shape == "cap" and isinstance(feature, Hole) and index > 0:
            try:
                inside = evaluate(feature.diameter, sizes)
            except FormulaError:
                inside = 0.0
            # The thing itself must fit in. A small hole is something else.
            exact = exact or 0.6 * thing < inside < thing
        if exact and facts.shape == "cap":
            gap = need("gap", "Room around it", GAP)
            if isinstance(feature, Cylinder) and index == 0:
                wall = need("wall", "Wall thickness", WALL)
                feature = feature.model_copy(update={"diameter": f"{name} + {gap} + 2 * {wall}"})
            elif isinstance(feature, Hole):
                feature = feature.model_copy(update={"diameter": f"{name} + {gap}"})
        elif exact and facts.shape == "plug" and isinstance(feature, Cylinder | Boss):
            gap = need("gap", "Room in the hole", GAP)
            feature = feature.model_copy(update={"diameter": f"{name} - {gap}"})
        result.append(feature)
    return result, added


CLOSED: dict[Shape, str] = {"cap": "bottom", "lid": "bottom", "cup": "top", "box": "top"}
"""Shapes that are hollow with one closed end, and the side where they are open"""
