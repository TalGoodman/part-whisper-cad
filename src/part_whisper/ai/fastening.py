"""How a part is fastened: with which screws, or with none at all."""

from __future__ import annotations

import re
from typing import Any

from part_whisper.ai import said
from part_whisper.ai.facts import SaidScrews, Understanding
from part_whisper.ai.finish import CLEARANCE
from part_whisper.recipe.schema import Boss, Hole

USUAL = "M4"
"""For things around the house, when nobody names a size"""
_ANY_SCREW = re.compile(
    r"screw|bolt|schraub|gewinde|thread|ברג|בורג|(?<![a-z])M ?\d", re.IGNORECASE
)
_NO_SCREWS = re.compile(
    r"\b(?:no|without|not|zero|never|avoid|don'?t (?:want|need|use))\s+(?:any |to |wall )?"
    r"(?:screws?|bolts?|drill\w*"
    r"|screw holes|holes in the wall)\b"
    r"|\bscrewless|\bdrill-?free|\bglued?\b(?! (?:gun|stick|bottle|tube)s?)|\bgluing\b|\badhesive"
    r"|\bsticky\b(?! notes?)|\bself-stick|\btaped\b|\bstick (?:it|this|on|to)\b|\bcommand strips?"
    r"|(?:\bwith|\bby|\busing|double[- ]sided|\bon)\s+(?:\w+ ){0,2}tape\b"
    r"|\b(?:ohne|kein\w*|nicht)\s+(?:zu )?(?:\w+ )?(?:\w*schrauben?|bohr\w*|löcher)\b"
    r"|\b(?:an|auf|fest)?(?:zu)?klebe[nt]?\b|\b(?:an|auf|fest)?geklebt\b|\bklebe(?:band|streifen|pad)s?\b"
    r"|\bselbstklebend"
    r"|(?:בלי|ללא)\s+(?:ברגים|בורג|קידוח\w*|לקדוח|חורים|הברגה)|(?<!\w)ב?ל?הדבק\w*|מודבק"
    r"|(?<!\w)[בע]ם? ?דבק|דו[- ]צדדי",
    re.IGNORECASE,
)
_FOR_GLUE = re.compile(
    r"\b(?:for|für|holds?|of)\s+(?:\w+ ){0,3}$|\b(?:my|mein\w*)\s+(?:\w+ )?$", re.IGNORECASE
)
_FOR_A_SCREW = re.compile(r"(?:^|_)(?:screws?|bolts?|mount\w*|schraub\w*)(?:_|$|\d)")


def no_screws(text: str) -> bool:
    """ "Without screws", "no drilling" and "glued on". A holder for a glue gun is no such wish."""
    return any(
        not (
            re.match(r"glue|sticky|adhesive|tape", match[0], re.IGNORECASE)
            and _FOR_GLUE.search(text, max(0, match.start() - 40), match.start())
        )
        for match in _NO_SCREWS.finditer(text)
    )


def without_negations(text: str) -> str:
    """The text without its words about glue and missing screws."""
    return _NO_SCREWS.sub(" ", text)


def hole_for(diameter: float) -> str | None:
    """The smallest screw size of our list whose hole lets a screw of this thickness through."""
    for size, (_, medium, _) in CLEARANCE.items():
        if diameter <= float(size[1:]) or diameter + 0.15 <= medium:
            return size
    return None


_DISTANCE = re.compile(
    r"lochabstand|\b(?:hole|screw)s?[ -](?:spacing|distance)"
    r"|distance between (?:the )?(?:holes|screws)"
    r"|\b(?:holes|screws) \d+(?:[.,]\d+)? ?(?:mm|cm) apart|(?:מרחק|בין) (?:בין )?ה?(?:חורים|ברגים)",
    re.IGNORECASE,
)
"""A distance between holes means at least two of them."""


def true_screws(facts: Understanding, text: str) -> list[SaidScrews]:
    """The screws that the text names. Size and count of the AI stay only where it names none."""
    if no_screws(text) or not _ANY_SCREW.search(text):
        return []  # "Three hooks" are no three screws.
    count = said.count_before(text, said.SCREWS)
    sizes = said.screw_sizes(text)
    known = [(size, hole) for size in sizes if (hole := hole_for(size.diameter))]
    screws = list(facts.screws)
    if len(known) > 1 or len(screws) > 1:
        return screws
    if not screws:
        if not count:
            return []
        screws = [SaidScrews(said="", size=USUAL, count=min(count, 100))]
    (wanted,) = screws
    if not count and wanted.count == 1 and _DISTANCE.search(text):
        count = 2
    change: dict[str, Any] = {"count": min(count, 100)} if count else {}
    if known:
        size, hole = known[0]
        change["size"] = hole
        if f"M{size.diameter:g}" != hole:
            change["said"] = size.name
    elif not sizes:
        change["size"] = USUAL
    return [SaidScrews.model_validate(wanted.model_dump() | change)]


def screw_notes(features: list[Any], text: str) -> list[str]:
    """What the user should know about the screws: a size that was chosen, or another one."""
    sizes = sorted({f.for_screw for f in features if isinstance(f, Hole) and f.for_screw})
    bossed = any(isinstance(f, Boss) and f.hole_diameter is not None for f in features)
    if no_screws(text):
        return ["It has no screw holes, because you want it without screws."]
    named = said.screw_sizes(text)
    notes = [
        f"The screws of {size.name} go through holes for {hole} "
        f"({CLEARANCE[hole][1]:g} mm), the next larger size."
        for size in named
        if (hole := hole_for(size.diameter)) in sizes and f"M{size.diameter:g}" != hole
    ]
    if sizes and not named and not bossed:
        why = "no size" if _ANY_SCREW.search(text) else "no screws"
        notes.append(f"The screw holes are for {' and '.join(sizes)}, because you named {why}.")
    return notes


def too_thick(text: str) -> list[str]:
    """Screws in the text that fit through no hole of our list."""
    return [size.name for size in said.screw_sizes(text) if hole_for(size.diameter) is None]


def without_screw_holes(features: list[Any], text: str) -> list[Any]:
    """Leave out the holes for screws when the user wants none."""
    if not no_screws(text):
        return features
    gone = {
        f.id for f in features if isinstance(f, Hole) and (f.for_screw or _FOR_A_SCREW.search(f.id))
    }
    kept: list[Any] = []
    for feature in features:
        if feature.id in gone or getattr(feature, "on", "").split(".", 1)[0] in gone:
            continue
        of = getattr(feature, "of", None)
        if of and gone & set(of):
            left = [name for name in of if name not in gone]
            if not left:
                gone.add(feature.id)
                continue
            feature = feature.model_copy(update={"of": left})
        kept.append(feature)
    return kept
