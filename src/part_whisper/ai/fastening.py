"""How a part is fastened: with which screws, or with none at all."""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Any

from part_whisper.ai import said
from part_whisper.ai.facts import SaidScrews, Understanding, said_count
from part_whisper.ai.finish import CLEARANCE
from part_whisper.ai.standards import standards_in
from part_whisper.recipe.schema import Boss, Hole

PILOT = 0.85
"""Hole for a screw that cuts its own thread, as a share of its diameter. See geometry/screws.py"""
USUAL = "M4"
"""For things around the house, when nobody names a size"""
_ANY_SCREW = re.compile(
    r"screw|bolt|schraub|gewinde|thread|ברג|בורג|(?<![a-z])M ?\d", re.IGNORECASE
)
_SCREW_WORDS = (
    r"(?:screws?|bolts?|screwed|bolted|screwing)\b"
    r"(?![ -]+(?:heads?|caps?|threads?|tips?|drivers?)\b)"
)
_NO_SCREWS = re.compile(
    r"\b(?:no|without|not|zero|never|avoid|don'?t (?:want|need|use)|instead of)\s+"
    r"(?:any |to |be |wall |using )*(?:(?:\w+ )?" + _SCREW_WORDS + r"|drill\w*"
    r"|screw holes?\b|holes in the wall\b)"
    r"|\bno need (?:for|of) (?:any )?"
    + _SCREW_WORDS
    + r"|\b"
    + _SCREW_WORDS
    + r" (?:are|is) (?:not|n't|never) (?:allowed|needed|wanted|necessary|possible"
    r"|permitted|an option)"
    r"|\bschrauben? (?:sind|ist|werden) (?:nicht|unnötig|verboten)"
    r"(?: (?:erlaubt|nötig|gewünscht|möglich|erwünscht|gebraucht))?"
    r"|\bscrewless|\b(?:drill|screw)[- ]?free|\bno[- ]drill\b"
    r"|\b(?:ohne|kein\w*|nicht|statt)\s+(?:zu |an|fest)?(?:\w+ )?"
    r"(?:\w*schrauben?|\w*geschraubt|bohr\w*|löcher)\b"
    r"|(?:בלי|ללא|לא|במקום)\s+(?:ברגים|בורג|קידוח\w*|לקדוח|חורים|הברגה|להבריג)",
    re.IGNORECASE,
)
_GLUE = re.compile(
    r"\bglu(?:ed?|ing)\b(?! (?:gun|stick|bottle|tube)s?)|\badhesive"
    r"|\bsticky\b(?! notes?)|\bself-stick|\btaped\b|\bstick (?:it|this|on|to)\b|\bcommand strips?"
    r"|(?:\bwith|\bby|\busing|double[- ]sided|\bon)\s+(?:\w+ ){0,2}tape\b"
    r"|\b(?:an|auf|fest)?(?:zu)?klebe[nt]?\b|\b(?:an|auf|fest)?geklebt\b|\bkleber\b"
    r"|\bklebe(?:band|streifen|pad)s?\b|\bselbstklebend"
    r"|(?<!\w)[בל]*הדב[יקק]\w*|מודבק|(?<!\w)[בע]ם? ?דבק|דו[- ]צדדי",
    re.IGNORECASE,
)
_FOR_GLUE = re.compile(
    r"\b(?:for|für|holds?|of)\s+(?:\w+ ){0,3}$|\b(?:my|mein\w*)\s+(?:\w+ )?$", re.IGNORECASE
)
_NOT_THIS = re.compile(
    r"(?:\b(?:no|not|never|without|don'?t|doesn'?t|isn'?t|nicht|kein\w*|ohne|nie)|(?<!\w)(?:לא|בלי|ללא|אין))"
    r"\s+(?:(?!(?:but|only|just|sondern|nur|אלא|רק|\w*screw\w*|\w*bolt\w*|drill\w*|\w*schraub\w*|bohr\w*)"
    r"\b)[^\W\d_]+\s+){0,3}$",
    re.IGNORECASE,
)
"""Before a word about glue: "not glued", "nicht zu kleben" """
_WITH_SCREWS = re.compile(
    rf"\b{_SCREW_WORDS}|(?:schrauben?|geschraubt)\b|בורג|ברגים|ברגי|מוברג|להבריג|הברגה",
    re.IGNORECASE,
)
_FOR_A_SCREW = re.compile(r"(?:^|_)(?:screws?|bolts?|mount\w*|schraub\w*)(?:_|$|\d)")


def _not_glued(text: str) -> list[re.Match[str]]:
    """ "Not glued" and "nicht kleben", from the "not" on."""
    found = (
        _NOT_THIS.search(text, max(0, match.start() - 60), match.start())
        for match in _GLUE.finditer(text)
    )
    return [match for match in found if match]


def speaks_of_screws(text: str) -> bool:
    return bool(_ANY_SCREW.search(text))


_BITES = re.compile(
    r"(?<!sewing )(?<!cotton )(?<!of )\bthread(?:s|ed|ing)?\b"
    r"(?! (?:rods?|spools?|reels?|bobbins?|holder))"
    r"|\btapp(?:ed|ing)\b|\bself[- ]?tapping|\bcore holes?\b|\bpilot holes?\b"
    r"|\bscrew\w*\b[^.;]{0,30}\b(?:bites?|cuts?|holds?|grips?|goes|go|directly)\b[^.;]{0,15}"
    r"\b(?:in|into)\b[^.;]{0,12}\b(?:plastic|print|part)\b"
    r"|gewinde|selbstschneidend\w*|kernloch\w*|הברגה",
    re.IGNORECASE,
)


_ONTO = re.compile(
    r"\bwalls?\b|\bceiling\b|\bbrackets?\b|\bmount\w*|\bscrew\w* (?:on|onto|to|down)\b"
    r"|\bunder (?:a|the|my)\b"
    r"|\bwand|\bdecke\b|winkel\b|befestig\w*|קיר|תקרה|תושבת",
    re.IGNORECASE,
)


def screwed_on(text: str) -> bool:
    """The part is fixed to something with its screws."""
    return bool(_ONTO.search(text))


def bites(text: str) -> bool:
    """The screw holds in the plastic itself. Any other one goes through a wider hole."""
    return bool(_BITES.search(text))


@lru_cache(maxsize=32)
def no_screws(text: str) -> bool:
    """ "Without screws", "no drilling" and "glued on".

    Never for a text that names screws with a count or a size. A word about glue alone is weaker: it
    does not count after "not", for a thing that is held ("a holder for a glue gun"), or beside a
    word for screws.
    """
    rest = _NO_SCREWS.sub(" ", text)
    if said.screw_groups(rest) or said.screw_sizes(rest):
        return False
    if _NO_SCREWS.search(text):
        return True
    if _WITH_SCREWS.search(text):
        return False
    return any(
        not _NOT_THIS.search(text, max(0, match.start() - 60), match.start())
        and not _FOR_GLUE.search(text, max(0, match.start() - 40), match.start())
        for match in _GLUE.finditer(text)
    )


def without_negations(text: str) -> str:
    """The text without its words about missing screws and about glue that holds the part."""
    if no_screws(text):
        return _GLUE.sub(" ", _NO_SCREWS.sub(" ", text))
    for match in reversed(_not_glued(text)):
        glue = _GLUE.search(text, match.end())
        text = f"{text[: match.start()]} {text[glue.end() if glue else match.end() :]}"
    for match in reversed(list(_GLUE.finditer(text))):
        if not _FOR_GLUE.search(text, max(0, match.start() - 40), match.start()):
            text = f"{text[: match.start()]} {text[match.end() :]}"
    return text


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


def _one_per_size(screws: list[SaidScrews]) -> list[SaidScrews]:
    """Two groups of the same size become one with all of its screws."""
    found: dict[str, SaidScrews] = {}
    for item in screws:
        if other := found.get(item.size):
            count = min(other.count + item.count, 100)
            item = other.model_copy(update={"count": count})
        found[item.size] = item
    return list(found.values())


def true_screws(facts: Understanding, text: str) -> list[SaidScrews]:
    """The screws that the text names.

    The text overrules the AI only where it is clear: one number of screws, or one size. With
    several groups, such as "two at the top and two at the bottom", the answer of the AI stays.
    """
    if no_screws(text) or not _ANY_SCREW.search(text):
        return []  # "Three hooks" are no three screws.
    groups = said.screw_groups(text)
    sizes = said.screw_sizes(text)
    known = [(size, hole) for size in sizes if (hole := hole_for(size.diameter))]
    screws = _one_per_size(facts.screws)
    if len(known) > 1 or len(screws) > 1:
        return screws
    if not screws:
        if not groups:
            return []
        total = min(sum(group.count for group in groups), 100)
        screws = [SaidScrews(said="", size=USUAL, count=total)]
    (wanted,) = screws
    count = said_count(wanted, text) if len(groups) == 1 else None
    if not groups and wanted.count == 1 and _DISTANCE.search(text):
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
    known = {thing.screw for thing in standards_in(text) if thing.screw}
    if sizes and not named and not bossed and not known >= set(sizes):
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
