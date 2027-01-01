"""Rules for new parts that our own code can keep better than an AI.

Nothing that nobody asked for, and room around things that go into or over the part.
"""

from __future__ import annotations

import re
from typing import Any

from part_whisper.ai.facts import SaidScrews, SaidSize, Shape, Understanding, checked_sizes
from part_whisper.ai.said import count_before, size_list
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


def asks_hole(text: str) -> bool:
    """A hole in the part itself. "A plug for a hole" does not ask for one."""
    return bool(_WITH_HOLE.search(text))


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


def _is_inner(faces: list[str], features: list[Any]) -> bool:
    """Between a wall and something that sticks out of it."""
    names = [name.split(".", 1) for name in faces]
    if any("inner" in side or side.startswith(("wall_", "floor_")) for _, side in names):
        return True
    owners = {owner for owner, _ in names}
    bodies = {f.id for f in features if isinstance(f, Block | Cylinder | Boss)}
    return len(owners) == 2 and owners <= bodies


def honest_summary(summary: str, features: list[Any]) -> str:
    """The summary without the decoration that was left out."""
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


def sharper_facts(facts: Understanding, text: str) -> Understanding:
    """What plain rules read more surely than an AI: lists of sizes, and how many screws."""
    changes: dict[str, Any] = {}
    sizes = size_list(text)
    if sizes and facts.shape == "round":
        outer, inner, height = sizes
        names = zip(("outer diameter", "inner diameter", "height"), sizes, strict=True)
        changes["sizes"] = [SaidSize(said=text[:80], of=n, value=v, unit="mm") for n, v in names]
        changes["task"] = (
            f"{facts.task.rstrip('.')}. The outer diameter is {outer:g} mm, the inner diameter "
            f"{inner:g} mm and the height {height:g} mm."
        )
    if not facts.screws and (count := count_before(text, _SCREWS)):
        changes["screws"] = [SaidScrews(said="", size="M4", count=count)]
    return facts.model_copy(update=changes) if changes else facts


_SCREWS = r"(?:\w+ )?(?:screws?|bolts?|schrauben?)\b|ברגים|בורג"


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
