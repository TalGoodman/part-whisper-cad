"""Finds out what the user really said.

An AI likes to claim that a value comes from the user. "You said so" locks a value and is shown to
the user, so it is checked here against the text, in English, German and Hebrew.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from functools import lru_cache
from itertools import groupby, pairwise
from typing import Literal

MM_PER = {"mm": 1.0, "cm": 10.0, "m": 1000.0, "in": 25.4, "ft": 304.8}

NUMBER = r"(?<!\d)\d{1,6}(?:[.,]\d{1,6})?(?!\d)"
"""A number for other patterns. With limits, because long rows of digits would be slow to read."""
_UNITS = {
    "mm": r"mm|millimet(?:er|re)s?|millimetern?|מ[\"״']?מ|מילימטר(?:ים)?",
    "cm": r"cm|centimet(?:er|re)s?|zentimetern?|ס[\"״']?מ|סנטימטר(?:ים)?",
    "in": r"inch(?:es)?|in\b(?! (?:the|a|an|my|it|der|den|dem|die|total|all|each|one)\b)"
    r"|zoll|[\"”″]|אינץ['׳]?|אינצ['׳]?(?:ים)?",
    "ft": r"f(?:oo|ee)?t\b|fuß",
    "m": r"m(?:et(?:er|re)s?)?\b(?!\d)|מטר(?:ים)?",
}
_UNIT = re.compile("|".join(f"(?P<{name}>{text})" for name, text in _UNITS.items()), re.IGNORECASE)
_NUMBER = re.compile(
    r"(?:(?<![\w.,/])|(?<=[Øø⌀]))(?P<sign>-)?(?:(?P<whole>\d+)[ -](?P<top>\d+)/(?P<bottom>\d+)"
    r"|(?P<top2>\d+)/(?P<bottom2>\d+)|(?P<plain>\d+(?:[.,]\d+)*|[.,]\d+))"
)
_WORDS = {
    0.25: "quarter viertel רבע",
    0.5: "half halbe halben halber halbes חצי",
    1: "one ein eine einen einem einer אחד אחת",
    2: "two zwei both beide beiden שני שתי שניים שתיים זוג pair",
    3: "three drei שלושה שלוש",
    4: "four vier ארבעה ארבע",
    5: "five fünf חמישה חמש",
    6: "six sechs שישה שש",
    7: "seven sieben שבעה שבע",
    8: "eight acht שמונה",
    9: "nine neun תשעה תשע",
    10: "ten zehn עשרה עשר",
    12: "twelve zwölf dozen",
    20: "twenty zwanzig עשרים",
}
_WORD_VALUES = {word: value for value, words in _WORDS.items() for word in words.split()}
_WORD = re.compile(r"[^\W\d_]+")


_MEASURES = {
    "kN": r"kn|kilo-?newtons?|קילו[ -]?ניוטון",
    "N": r"n|newtons?|ניוטון",
    "kg": r"kgs?|kilos?|kilogramm?e?[sn]?|ק[\"״']?ג|קילו(?:גרם)?",
    "g": r"g|gr|gramm?e?s?|גרם|גרמים",
    "lb": r"lbs?|pounds?",
    "oz": r"oz|ounces?",
    "pfund": r"pfund",
    "t": r"tonnes?|tons?|טון",
    "deg": r"°(?!\s?[cf]\b)|deg(?:rees?)?|grad|מעלות",
    "%": r"%|percent|prozent|אחוז(?:ים)?",
    "times": r"times|mal so|x as|-?fach",
    "other": r"°\s?[cf]|kilo\w+|screws?|bolts?|holes?|schrauben?|löcher\w*|pieces?|stück"
    r"|ברגים|חורים",
}
"""What a number can be followed by when it is no length"""
_MEASURE = re.compile(
    r"\s{0,3}-?\s{0,3}(?:an? )?(?:"
    + "|".join(f"(?P<m{i}>{text})" for i, text in enumerate(_MEASURES.values()))
    + r")(?!\w)",
    re.IGNORECASE,
)
_COUNTED = re.compile(
    r"\s+(?!(?:by|x|and|und|mal|to|bis|on|auf|in|from|at|for|the|wide|thick|long|high|tall|deep"
    r"|across|outside|inside|outer|inner|diameter|radius"
    r"|round(?! (?:[a-z]+ )?(?:feet|[a-z]{3,}s)\b)|hoch|breit|lang|dick|tief|stark"
    r"|außen|innen|rund|durchmesser|with|mit|please|bitte|instead|now|על|רוחב|גובה|אורך|קוטר"
    r"|עובי|עומק)\b)(?:[A-Z]{1,3}\s+)?[^\W\d_]{3,}",
    re.IGNORECASE,
)
_THREAD = re.compile(r"\s{0,3}M ?\d|\s+(?:\w+\s+)?(?:screws?|schrauben?|ברגי|בורג)", re.IGNORECASE)
_TO = re.compile(r"(?:\bto|\bauf|=|:|\bbe|\bis|ל-?)\s*$", re.IGNORECASE)
_FACTOR = re.compile(r"(?:\bfactor(?: of)?|\bfaktor|(?<!\w)פי)\s*$", re.IGNORECASE)
_JUST_BEFORE = 16
"""So many characters before a number decide how it is meant"""
_GAP = re.compile(r"[ -]*")
_LIST_GAP = re.compile(r"[\s,x×*·/+&-]*(?:by|and|und|mal|to|bis|על)?\s*")
_RANGE_GAP = re.compile(r"\s?(?:(?:up )?to|-|–|/|bis(?: zu)?|or|oder|עד|או)\s?", re.IGNORECASE)
_AND_GAP = re.compile(r"\s?(?:and|und|ל|ו)\s?-?", re.IGNORECASE)
_BETWEEN = re.compile(r"(?:\bbetween|\bzwischen|בין)\s*$", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class Mention:
    """A number in the text, and the unit that follows it."""

    value: float
    unit: str | None
    other: bool = False
    """True when it counts things or is no length: "4 screws", "1 kg", "ein Halter" """
    absolute: bool = False
    """True when it stands for a size on its own: with a unit, after "to", or at the end"""
    start: int = 0
    """Where it stands. "1.000" can be read in two ways, and both readings stand there."""
    end: int = 0
    """Where the number ends, and its unit when it is no length"""
    measure: str | None = None
    """What it measures when it is no length: a key of `_MEASURES`"""


_FEET_BELOW = re.compile(r"(?:with|and|on|mit|auf|und) \w+ (?:feet|fuß)$", re.IGNORECASE)
"""The feet of a thing, not a length: "with four feet" """
_LONG = re.compile(
    r"\s*(?:long|wide|high|tall|deep|apart|lang|breit|hoch|tief|of\b|(?:in )?(?:len|hei|wid))", re.I
)


@lru_cache(maxsize=32)
def mentions(text: str) -> tuple[Mention, ...]:
    """Every number in the text. A number without a unit takes the next one: "80 x 60 mm"."""
    found: list[tuple[int, int, list[float], bool]] = []
    for match in _NUMBER.finditer(text):
        if values := _values(match):
            found.append((match.start(), match.end(), values, False))
    for match in _WORD.finditer(text):
        value = _word_value(match.group())
        if value is not None:
            found.append((match.start(), match.end(), [value], True))
    found.sort()
    last_word = max((match.end() for match in re.finditer(r"\w+", text)), default=0)

    result: list[Mention] = []
    unit: str | None = None
    measure: str | None = None
    next_start = len(text)
    for start, end, values, is_word in reversed(found):
        gap = text[end:next_start] if next_start - end <= 20 else "?"
        next_start = start
        if is_word and result and gap.isspace():
            # "ein 60 mm Loch" names one hole, not one millimeter.
            result.extend(
                Mention(value, None, other=True, start=start, end=end) for value in values
            )
            continue
        own = _UNIT.match(text, _gap_end(text, end))
        if own and own.lastgroup == "ft" and not _LONG.match(text, own.end()):
            own = None if _FEET_BELOW.search(text[max(0, start - 6) : own.end()]) else own
        named = None if own else _MEASURE.match(text, end)
        before = max(0, start - _JUST_BEFORE)
        ends = end
        if own:
            unit, measure = own.lastgroup, None
        elif named:
            unit, measure = None, _measure_of(named)
            ends = named.end()
        elif _FACTOR.search(text, before, start):
            unit, measure = None, "times"
        else:
            if not _LIST_GAP.fullmatch(gap):
                unit = None
            if not is_range(text, start, end, end + len(gap)):
                measure = None
        other = unit is None and (
            is_word
            or measure is not None
            or (max(values) <= 20 and _COUNTED.match(text, end) is not None)
        )
        clear = unit is not None or (
            not other and (bool(_TO.search(text, before, start)) or last_word <= end)
        )
        result.extend(
            Mention(value, unit, other, clear, start, ends, measure) for value in reversed(values)
        )
    result.reverse()
    return tuple(result)


def is_range(text: str, start: int, end: int, next_start: int) -> bool:
    """Whether the number from `start` to `end` is the first of "3 to 8" or "between 3 and 8"."""
    gap = text[end:next_start] if next_start - end <= 12 else "?"
    if _RANGE_GAP.fullmatch(gap):
        return True
    between = _BETWEEN.search(text, max(0, start - _JUST_BEFORE), start)
    return bool(between and _AND_GAP.fullmatch(gap))


def _gap_end(text: str, start: int) -> int:
    match = _GAP.match(text, start)
    return match.end() if match else start


def _measure_of(match: re.Match[str]) -> str:
    index = next(i for i in range(len(_MEASURES)) if match[f"m{i}"] is not None)
    return list(_MEASURES)[index]


def _word_value(word: str) -> float | None:
    """Hebrew joins "and", "in" and "the" to the next word."""
    word = word.casefold()
    return _WORD_VALUES.get(word, _WORD_VALUES.get(word.lstrip("ובהלכ")))


def names_number(word: str) -> bool:
    return _word_value(word) is not None


def number_in(word: str) -> float | None:
    """The value of "4" or "four"."""
    return float(word) if word.isdecimal() else _word_value(word)


MOST_DIGITS = 9
_GROUPED = re.compile(r"\d{1,3}(?:[.,]\d{3})+")
_DECIMAL = re.compile(r"\d*[.,]\d+|\d+")


def _values(match: re.Match[str]) -> list[float]:
    """What the number can mean. Nothing for a date, a version or a number without end."""
    sign = -1.0 if match["sign"] else 1.0
    text = match["plain"]
    if text is None:
        whole, top, bottom = match["whole"], match["top"] or match["top2"], match["bottom"]
        value = _fraction(whole, top, bottom or match["bottom2"])
        return [] if value is None else [sign * value]
    if sum(c.isdigit() for c in text) > MOST_DIGITS:
        return []
    values: set[float] = set()
    if _DECIMAL.fullmatch(text):
        values.add(sign * float(text.replace(",", ".")))
    if _GROUPED.fullmatch(text) and not text.startswith("0"):
        values.add(sign * float(text.replace(",", "").replace(".", "")))
    # "1.234,5" and "1,234.5"
    whole, _, part = text.rpartition("." if text.rfind(".") > text.rfind(",") else ",")
    if part and _GROUPED.fullmatch(whole) and len({c for c in whole if c in ".,"}) == 1:
        mark = text[len(whole)]
        if mark not in whole:
            values.add(sign * float(f"{re.sub('[.,]', '', whole)}.{part}"))
    return sorted(values)


def _fraction(whole: str | None, top: str, bottom: str) -> float | None:
    if max(len(whole or ""), len(top), len(bottom)) > MOST_DIGITS or not int(bottom):
        return None
    return int(whole or 0) + int(top) / int(bottom)


_LIST = re.compile(
    r"(?<![\w.,])(\d{1,6}(?:[.,]\d{1,6})?)\s*[x×*]\s*(\d{1,6}(?:[.,]\d{1,6})?)\s*[x×*]\s*"
    r"(\d{1,6}(?:[.,]\d{1,6})?)(?!\d)"
    r"(?![\w]*[x×*]\s*\d)"
)


def size_list(text: str) -> tuple[float, float, float] | None:
    """Outside, inside and height in mm from a list such as 30x8.4x3, as it is usual for rings."""
    match = _LIST.search(text)
    if not match or _LIST.search(text, match.end()):
        return None
    rest = text[match.end() :]
    unit = _UNIT.match(rest.lstrip())
    factor = MM_PER[unit.lastgroup or "mm"] if unit else 1.0
    outer, inner, height = (round(float(n.replace(",", ".")) * factor, 4) for n in match.groups())
    return (outer, inner, height) if 0 < inner < outer and height > 0 else None


_THING_WITH = re.compile(
    r"\bfor (?:an?|the|my) (?:\w+ )?\w+ with an? (?:[\w.]+ ){0,4}$", re.IGNORECASE
)


def belongs_to_thing(before: str) -> bool:
    """ "A holder for a broom with a thick handle": the broom has the handle, not the part."""
    return _THING_WITH.search(before[-90:]) is not None


_ANY_UNIT = re.sub(r"\?P<\w+>", "?:", _UNIT.pattern)
_TIMES = r"(?:x|×|\*|by|mal|auf|על)"
_PART_OF_A_LIST = re.compile(rf"\d\s*(?:{_ANY_UNIT})?\s*{_TIMES}\s*$", re.IGNORECASE)
_AREA = re.compile(
    rf"(?<![\w.,/])(\d{{1,6}}(?:[.,]\d{{1,6}})?)\s*(?P<one>{_ANY_UNIT})?\s*(?:x|×|\*|by|mal|auf|על)\s*"
    rf"(\d{{1,6}}(?:[.,]\d{{1,6}})?)(?![\d.,]*\d)\s*(?P<two>{_ANY_UNIT})?(?!\s*(?:x|×|\*|by|mal|auf|על)\s*\d)",
    re.IGNORECASE,
)


def area(text: str) -> tuple[float, float] | None:
    """Length and width in mm from "12 x 9 cm" or "3 by 2 inches", when there is one such pair."""
    three = triple(text)
    found = [
        match
        for match in _AREA.finditer(text)
        if not _PART_OF_A_LIST.search(text, max(0, match.start() - 20), match.start())
        and not (three and three.start <= match.start() < three.end)
    ]
    if len(found) != 1:
        return None
    match = found[0]
    units = [_UNIT.fullmatch(u) if u else None for u in (match["one"], match["two"])]
    mm = [MM_PER[unit.lastgroup or "mm"] if unit else 0.0 for unit in units]
    one, two = (mm[0] or mm[1] or 1.0), (mm[1] or mm[0] or 1.0)
    numbers = [float(match[i].replace(",", ".")) for i in (1, 3)]
    return round(numbers[0] * one, 4), round(numbers[1] * two, 4)


_ONE_OF_THREE = rf"(\d{{1,6}}(?:[.,]\d{{1,6}})?)(?![\d])\s*({_ANY_UNIT})?"
_TRIPLE = re.compile(
    rf"(?<![\w.,/]){_ONE_OF_THREE}\s*{_TIMES}\s*{_ONE_OF_THREE}\s*{_TIMES}\s*{_ONE_OF_THREE}"
    rf"(?!\s*{_TIMES}\s*\d)",
    re.IGNORECASE,
)
_ORDER = re.compile(
    r"(?<![a-z])([lwhbdt])\s?[x×*/]\s?([lwhbdt])\s?[x×*/]\s?([lwhbdt])(?![a-z])", re.I
)


@dataclass(frozen=True, slots=True)
class Triple:
    """ "80 x 60 x 40 mm": width, depth and height in mm, in this order."""

    width: float
    depth: float
    height: float
    start: int
    end: int

    @property
    def sizes(self) -> tuple[float, float, float]:
        return self.width, self.depth, self.height


def triple(text: str) -> Triple | None:
    """The only list of three lengths in the text. "(H x W x D)" behind it gives its own order."""
    found = [
        match
        for match in _TRIPLE.finditer(text)
        if not _PART_OF_A_LIST.search(text, max(0, match.start() - 20), match.start())
    ]
    if len(found) != 1:
        return None
    match = found[0]
    units = [_UNIT.fullmatch(unit) if unit else None for unit in match.group(2, 4, 6)]
    last = next((unit for unit in reversed(units) if unit), None)
    factors = [MM_PER[(unit or last).lastgroup or "mm"] if unit or last else 1.0 for unit in units]  # type: ignore[union-attr]
    numbers = [
        round(float(number.replace(",", ".")) * factor, 4)
        for number, factor in zip(match.group(1, 3, 5), factors, strict=True)
    ]
    if not all(numbers):
        return None
    order = _ORDER.search(text)
    letters = [letter.casefold() for letter in order.groups()] if order else []
    if len(set(letters)) == 3 and "h" in letters:
        by = dict(zip(letters, numbers, strict=True))
        height = by.pop("h")
        # The length, or else the width, runs from left to right.
        first = next((letter for letter in "lwb" if letter in by), letters[0])
        width = by.pop(first)
        numbers = [width, next(iter(by.values())), height]
    return Triple(numbers[0], numbers[1], numbers[2], match.start(), match.end())


MOST_THINGS = 999
_NO_COUNT = re.compile(r"(?:\b(?:no|nr|number|size|größe)\b\.?|[x×])\s*$", re.IGNORECASE)


def count_before(text: str, things: str) -> int | None:
    """How many of these things the text names: "4 screws", "vier Schrauben". A number that is a
    size, such as "No. 8 screws", is no count."""
    pattern = rf"(?<![\w.,/#])(?=(\d{{1,3}}|[^\W\d_]+)(?:\s+|(?=[x×] ))(?:{things}))"
    for match in re.finditer(pattern, text, re.IGNORECASE):
        word = match.group(1)
        value = float(word) if word.isdecimal() else _word_value(word)
        if not value or not 1 <= value <= MOST_THINGS or value != int(value):
            continue
        if _NO_COUNT.search(text, max(0, match.start() - _JUST_BEFORE), match.start()):
            continue
        return int(value) * on_sides(text, match.end(), match.start())
    return None


def on_sides(text: str, start: int, place: int = 0) -> int:
    """2 for "two screws on each side" and for "pro Seite zwei Schrauben". In "4 screws, two on each
    side" that is the 2."""
    both = _EACH_SIDE.search(text[start : start + 60])
    words = re.findall(r"\w+", both[0]) if both else []
    counts = [word for word in words if (number_in(word) or 0) >= 1]
    if re.match(r"[^.;,]{0,30}?\b(?:in|at|on) (?:each|every) corner\b", text[start : start + 60]):
        return 4  # "two screws in each corner"
    if re.search(r"\b(?:pro|je) (?:seite|ende|schenkel|arm) $", text[:place][-20:], re.I):
        return 2  # "pro Seite zwei Löcher"
    return 2 if both and len(counts) <= 1 else 1  # the first one is the number of screws


_SCREW_SIZE = (
    r"(?:M ?\d{1,2}(?:[.,]\d)?|(?:\#|no\.?|nr\.?|number) ?\d{1,2}"
    r"|\d{1,2}(?:[.,]\d{1,2})?(?: ?[x×] ?\d{1,3})? ?-?(?:mm|מ[\"״']?מ)"
    r"|(?:\d ?-?)?\d{1,2}/\d{1,2}(?:-\d\d)?(?: ?-?(?:inch(?:es)?|in|zoll)\b| ?[\"”″])?)"
)
_SCREW = (
    r"(?<![^\W\d_])(?!(?:an|fest|ver|ein|zu|auf)schrauben)[^\W\d_]*(?:screws?|bolts?|schrauben?)\b"
    r"|ברגים|ברגי|בורג"
)
_ANY_WORD = (
    r"(?:(?!(?:mm|cm|inch|inches|in|zoll|by|x|with|mit|for|für|and|und|or|oder|to|zu|zum|zur|an|am"
    r"|on|the|a|die|der|das|from|von)\b)[^\W\d_]+ )"
)
SCREWS = (
    rf"(?:[x×] ?)?(?:holes? for |[^\W\d_]*löcher\w* für |bohrungen für |חורים ל)?{_ANY_WORD}?"
    rf"(?:{_SCREW_SIZE}[ -])?{_ANY_WORD}?(?:{_SCREW})"
    rf"|(?:[x×] ?)?{_ANY_WORD}?M ?\d\S* (?:holes?|[^\W\d_]*(?:löcher\w*|bohrung\w*))\b"
)
_SIZED_SCREW = re.compile(
    rf"(?<![\w.,/#])(?P<before>{_SCREW_SIZE})[ -]?{_ANY_WORD}?(?:{_SCREW})(?![ -](?:hole )?circle)"
    rf"|(?:{_SCREW}),? ?\(?(?:of |von |size |größe |in )?(?P<after>{_SCREW_SIZE})"
    r"(?!\)?,? ?(?:apart|distance|abstand|entfernt|auseinander|long|lang|from|vom|von|between))",
    re.IGNORECASE,
)
MM_PER_INCH = 25.4


@dataclass(frozen=True, slots=True)
class ScrewSize:
    """The thickness of a screw as the text names it."""

    name: str
    diameter: float


def screw_sizes(text: str) -> list[ScrewSize]:
    """Every screw size in the text: "M4", "5 mm screws", "1/4 inch bolts" and "No. 8 screws"."""
    found = [
        ScrewSize(" ".join(name.split()).strip("-"), diameter)
        for match in _SIZED_SCREW.finditer(text)
        if (name := match["before"] or match["after"]) and (diameter := _thickness(name))
    ]
    known = {round(size.diameter, 2) for size in found}
    for match in re.finditer(r"(?<![a-z\d])M ?(\d{1,2}(?:[.,]\d)?)(?!\d)", text, re.IGNORECASE):
        diameter = float(match[1].replace(",", "."))
        if diameter and round(diameter, 2) not in known:
            known.add(round(diameter, 2))
            found.append(ScrewSize(f"M{diameter:g}", diameter))
    return found


def _thickness(name: str) -> float | None:
    """In mm. Numbered screws follow ASME B18.6: 0.060 inch and 0.013 inch more per number."""
    numbers = re.findall(r"\d+(?:[.,]\d+)?", name)
    lowered = name.casefold()
    if "/" in name:
        fraction = re.search(r"(?:(\d) ?-?)?(\d{1,2})/(\d{1,2})", name)
        value = _fraction(fraction[1], fraction[2], fraction[3]) if fraction else None
        return value * MM_PER_INCH if value else None
    value = float(numbers[0].replace(",", "."))
    if lowered.startswith(("#", "no", "nr", "number")):
        return (0.060 + 0.013 * value) * MM_PER_INCH
    return value or None


_SIDE = (
    r"(?:top|bottom|left|right|front|back|upper|lower|long|short|oben|unten|links|rechts|vorne"
    r"|hinten|למעלה|למטה|ימין|שמאל)"
)
_AGAIN = re.compile(
    r"\b(?:same|also|again|another|both|pairs?|each|every|per|twice|double|ebenso|genauso|auch|noch"
    r"|nochmals?|jeweils|je|jede[rmns]?|beide[nr]?|doppelt|zweimal)\b"
    r"|(?<!\w)(?:גם|עוד|שוב|לכל|בכל|כל|כפול|פעמיים)(?!\w)"
    rf"|\b{_SIDE}\b[^.;]{{0,20}}?(?:\b(?:and|und)\b|[ ,]ו)[^.;]{{0,20}}?{_SIDE}\b",
    re.IGNORECASE,
)


def said_again(text: str) -> bool:
    """Words with which one number can stand for several groups: "the same at the bottom"."""
    return bool(_AGAIN.search(text))


_PLACE = re.compile(
    r"(?<![\w.,])(?<!M )(?P<count>\d{1,3}|[^\W\d_]+)"
    r"(?: more| others?| further| weitere\w*| of them| נוספים)?"
    r" (?:M ?\d{1,2} )?(?:"
    r"(?:at|on|in|into|below|above|near|under|along|across|over|next to|an|am|auf|im|ins|ans|neben"
    r"|über|entlang) (?!(?:each|every|all|both"
    r"|either|jede\w*|beiden"
    r"|a row|one row|einer reihe|total|all)\b)"
    r"(?:(?:the |der |dem |den |die )?[^\W\d_]{3,}|it\b)"
    r"|(?:oben|unten|links|rechts|vorne|hinten)\b|(?:למעלה|למטה|בצד|מימין|משמאל|ב[^\W\d_]{3,}))",
    re.IGNORECASE,
)
"""A second group of the same things: "and two at the bottom" """


@dataclass(frozen=True, slots=True)
class ScrewGroup:
    """ "Two M4 screws" in the text. The size is None when the text names none there."""

    count: int
    diameter: float | None
    again: bool = False
    """More of the same can be meant: "two at the top and the same at the bottom" """
    joined: bool = False
    """An "and" stands before it: "two into the wall and one into the shelf" """
    placed: bool = False
    """It has a place of its own: "two M4 screws at the top" """


_AT_A_PLACE = re.compile(
    rf"^[^.;,]{{0,40}}?(?:{_SCREW}|holes?|löcher\w*|bohrungen|M ?\d+)"
    r" (?:at|in|into|on|above|below|along|across|over|next to|an|am|ins|oben|unten|links|rechts"
    r"|neben|über|entlang)"
    r" ?(?!(?:each|every|all|both|a row)\b)",
    re.IGNORECASE,
)
_AND_BEFORE = re.compile(r"\b(?:and|plus|und|sowie)\s+(?:another |noch )?$", re.IGNORECASE)


@lru_cache(maxsize=32)
def screw_groups(text: str) -> tuple[ScrewGroup, ...]:
    """Every number of screws in the text with its own size: "two M4 screws and one M6 bolt"."""
    counted: dict[int, int] = {}
    pattern = (
        rf"(?<![\w.,/#])(?=(\d{{1,3}}|[^\W\d_]+)(?:\s+|(?=[x×] ))(?:{SCREWS}|(?:[x×] )?M ?\d"
        r"|(?:holes?|[^\W\d_]*löcher\w*|bohrungen) (?:for|für) (?:[^\W\d_]+ )?M ?\d"
        r"|חורים (?:של |עבור |ל-?)M ?\d))"
    )
    for match in re.finditer(pattern, text, re.IGNORECASE):
        value = number_in(match[1])
        before = text[max(0, match.start() - _JUST_BEFORE) : match.start()]
        whole = value and 1 <= value <= MOST_THINGS and value == int(value)
        if value and whole and not _NO_COUNT.search(before):
            counted[match.start()] = int(value) * on_sides(text, match.end(), match.start())
    if not counted:
        return ()
    first = min(counted)
    for match in _PLACE.finditer(text, first):
        value = number_in(match["count"].removeprefix("ו"))
        known = any(match.start() <= start < match.end() for start in counted)
        if value and value == int(value) and not known:
            counted[match.start()] = int(value)
    starts = [*sorted(counted), len(text)]
    groups: list[ScrewGroup] = []
    for start, end in pairwise(starts):
        sizes = screw_sizes(text[start:end])
        again = said_again(text[max(0, start - 40) : start + 100])
        joined = bool(_AND_BEFORE.search(text[max(0, start - 20) : start])) or text[start] == "ו"
        size = sizes[0].diameter if sizes else None
        placed = bool(_AT_A_PLACE.search(text[start : start + 60]))
        groups.append(ScrewGroup(counted[start], size, again, joined, placed))
    return tuple(groups)


_NO_HOLE_SIZE = re.compile(
    rf"(?P<a>{NUMBER}) ?(?:mm)?[ -]?(?:thick|thin|strong|apart|deep|high|tall|long|dick|stark|tief"
    rf"|hoch|lang|from (?:the|each)|above|below|walls?|plate|sheet)\b"
    rf"|(?:(?<![^\W\d_])[x×]|\bby|\bmal) ?(?P<b>{NUMBER}) ?mm\b"
    rf"|\b(?:thickness|thick|walls?|spacing|distance|depth|height|length|radius|fillets?|dicke|stärke"
    rf"|abstand|tiefe|höhe|länge)(?: (?:of|is|are|be|von|must be|should be))? (?P<c>{NUMBER}) ?mm"
    rf"|(?:עובי|גובה|אורך|עומק|מרחק|דופן) (?:של )?(?P<d>{NUMBER}) ?(?:mm|מ[\"״']?מ|מילימטר)",
    re.IGNORECASE,
)


def other_than_holes(text: str) -> list[float]:
    """Sizes that the text gives to something else than a hole: a thickness, or the last number of
    "80 x 60 x 4 mm". One entry for each place."""
    return [
        float(next(group for group in match.groups() if group).replace(",", "."))
        for match in _NO_HOLE_SIZE.finditer(text)
    ]


_N = r"(?:\d{1,2}|[^\W\d_]+)"
_ROW = r"(?:rows?|columns?|lines|reihen?|spalten?|שורות|טורים)"
_OF = r"(?: (?:of|with|zu|von|mit|à|je|jeweils|של|עם)){1,2}"
_ROWS_OF = re.compile(
    rf"(?:(?<![\w.,])(?P<first>{_N}) )?(?<![\w.,])(?P<n>{_N}) (?:{_ROW}|pairs|paare?){_OF} $",
    re.IGNORECASE,
)


def _count_in(match: re.Match[str] | None) -> int:
    value = number_in(match["n"]) or number_in(match["first"] or "") if match else None
    return int(value) if value and 2 <= value <= 40 and value == int(value) else 1


def rows_before(text: str, start: int) -> int:
    """3 in "three rows of five pegs", right before the "five"."""
    return _count_in(_ROWS_OF.search(text[max(0, start - 50) : start]))


_A_SCREW_HOLE = (
    rf"(?:[x×] ?)?(?:(?:small|countersunk|wood|machine|mounting|{NUMBER} ?mm) )?"
    rf"(?:{SCREWS}|M ?\d|(?:[^\W\d_]+ )?(?:holes?|bores?|löchern?|bohrungen)[, ]{{1,2}}\(?"
    r"(?:for |für |each )?(?:[^\W\d_]+ )?M ?\d)"
)
_ROWS_OF_SCREWS = re.compile(
    rf"(?:(?<![\w.,])(?P<first>{_N}) )?(?<![\w.,])(?P<n>{_N}) {_ROW}{_OF} (?P<m>{_N})"
    rf"(?:(?P<named> {_A_SCREW_HOLE})"
    r"|(?P<alone>(?: (?:each|holes?|löchern?|bohrungen))?\s*(?=$|[,.;:)]"
    r"| (?:on|at|in|along|and|for|with|an|auf|im|und|für|mit|apart)\b)))",
    re.IGNORECASE,
)
_IN_EACH_ROW = re.compile(
    rf"(?:(?<![\w.,])(?P<first>{_N}) )?(?<![\w.,])(?P<n>{_N}) {_ROW}\b(?P<between>[^.;]{{0,45}}?)"
    rf"(?<![\w.,])(?P<m>{_N})(?: (?:holes|screws|löcher|schrauben))?"
    rf" (?:(?:in|per|on|pro) (?:each |every |jeder )?{_ROW}|each\b)"
    rf"|(?<![\w.,])(?P<n3>{_N}) {_ROW},? each (?:with|of|has|having) (?P<m3>{_N}) "
    rf"|(?<![\w.,])(?P<m2>{_N})(?: M ?\d+)?(?: (?:holes|screws))? (?:in|per) (?:each|every) of "
    rf"(?:the )?(?P<n2>{_N}) {_ROW}",
    re.IGNORECASE,
)
_PAIRS_OF_SCREWS = re.compile(
    rf"(?<![\w.,])(?P<n>{_N}) (?:pairs?|paare?) (?:of |von )?(?:{_A_SCREW_HOLE})", re.IGNORECASE
)
_IN_THE_CORNERS = re.compile(
    rf"(?:{_SCREW}|\bholes?|löcher\w*|bohrungen|חורים) (?:in|at|on|near|an|ב)[- ]?"
    r"(?:(?:(?:the|all|all four|den|allen|כל) ?)?(?:corners|ecken|ה?פינות)"
    r"|(?:every|each|jeder|כל) (?:corner|ecke|פינה))\b"
    rf"|\bcorner (?:holes|{_SCREW})",
    re.IGNORECASE,
)


_NOT_FOUR_CORNERS = re.compile(r"triang|hexag|octag|dreieck|sechseck|achteck|משולש|משושה", re.I)


def in_the_corners(text: str) -> bool:
    """ "Holes in the corners for M5" are four, although no number stands there."""
    return bool(_IN_THE_CORNERS.search(text)) and not _NOT_FOUR_CORNERS.search(text)


_GRID_OF_SCREWS = re.compile(
    rf"(?<![\w.,x×])(\d{{1,2}}) ?[x×] ?(\d{{1,2}}) (?:{_A_SCREW_HOLE})", re.IGNORECASE
)
_SCREW_BEFORE = re.compile(
    rf"(?:{_SCREW}|(?<![^\W\d_])M ?\d{{1,2}})\b[^.;]{{0,40}}$", re.IGNORECASE
)


def rows_of_screws(text: str) -> tuple[int, int] | None:
    """(3, 6) for "2 rows of 3 M4 screws" and for "M4 screws in 2 rows of 3": how many are in a row,
    and how many there are. Nothing for rows of pegs and for pairs of shoes."""
    for match in _ROWS_OF_SCREWS.finditer(text):
        each, rows = number_in(match["m"]), _count_in(match)
        near = match["named"] or _SCREW_BEFORE.search(text[: match.start()])
        if each and rows > 1 and near:
            return int(each), int(each) * rows
    for match in _IN_EACH_ROW.finditer(text):
        each = number_in(match["m"] or match["m2"] or match["m3"])
        rows = _count_in(match) if match["n"] else int(number_in(match["n2"] or match["n3"]) or 1)
        around = f"{match['between'] or ''} {match[0]} {text[match.end() : match.end() + 12]}"
        near = re.search(rf"{_SCREW}|\bM ?\d", around, re.IGNORECASE)
        if each and rows > 1 and (near or _SCREW_BEFORE.search(text[: match.start()])):
            return int(each), int(each) * rows
    if match := _GRID_OF_SCREWS.search(text):
        return int(match[1]), int(match[1]) * int(match[2])
    if match := _PAIRS_OF_SCREWS.search(text):
        pairs = 1 if match["n"].lower() in {"a", "one", "ein"} else number_in(match["n"])
        return (2, 2 * int(pairs)) if pairs and pairs <= 20 else None
    return None


_SAME_THERE = re.compile(
    rf"\b(?:the same|as many|ebenso viele|genauso)\b[^.;]{{0,20}}?\b{_SIDE}\b", re.IGNORECASE
)


def the_same_there(text: str) -> bool:
    """ "Two screws at the top and the same at the bottom" """
    return bool(_SAME_THERE.search(text))


def more_of_them(text: str, count: int, end: int) -> int:
    """2 in "two 5 mm holes at the top and two at the bottom": what comes after the first two."""
    stop = re.search(r"[.;](?=\s|$)", text[end:])
    rest = text[end : end + stop.start() if stop else len(text)]
    more = sum(int(number_in(m["count"]) or 0) for m in _PLACE.finditer(rest))
    return more or (count if _SAME_THERE.search(rest) else 0)


_EACH_SIDE = re.compile(
    r"^[^.;,]*\b(?:(?:each|both|either) (?:sides?|ends?)|(?:jeder|beiden) (?:seiten?|enden?))"
    r"|^[^.;,]*(?:בכל|משני) צד",
    re.IGNORECASE,
)
_NAMES_OF_SIZES = {
    "height": r"high|height|tall|hoch|höhe|גבוה|גובה",
    "width": r"wide|width|breit|breite|רחב|רוחב",
    "length": r"long|length|lang|länge|ארוך|אורך",
    "thickness": r"thick|thickness|dick|stark|stärke|עבה|עובי",
    "depth": r"deep|depth|tief|tiefe|עמוק|עומק",
    "diameter": r"diameter|durchmesser|קוטר",
}


def _amount(text: str) -> float | None:
    """ "2,5", "1/4", "1 1/2" or "quarter" as a number."""
    if re.fullmatch(r"\d{1,9}(?:[.,]\d{1,9})?", text):
        return float(text.replace(",", "."))
    if "/" in text:
        whole, _, fraction = text.rpartition(" " if " " in text else "-")
        top, bottom = fraction.split("/")
        return _fraction(whole or None, top, bottom)
    return _WORD_VALUES.get(text.casefold())


def named_sizes(text: str) -> list[tuple[str, float]]:
    """Lengths right beside the word for a size: "a quarter inch thick", "Höhe 2 cm"."""
    found: list[tuple[str, float]] = []
    number = r"(?<![\w.,/])((?:\d+[ -])?\d+/\d+|\d+(?:[.,]\d+)?|[^\W\d_]+)\s*-?\s*(?:(?:of )?an? )?"
    for name, words in _NAMES_OF_SIZES.items():
        after = rf"{number}(?:{_UNIT.pattern})\s*-?\s*(?:{words})\b"
        before = rf"(?:{words})\s*(?:of|von|is|ist|:|=|של)?\s*{number}(?:{_UNIT.pattern})"
        for pattern in (after, before):
            for match in re.finditer(pattern, text, re.IGNORECASE):
                amount = _amount(match[1])
                if amount:
                    kind = next(k for k in MM_PER if match[k])
                    found.append((name, amount * MM_PER[kind]))
    return found


def count_things(text: str) -> int | None:
    """The first number in the text that counts things which are no screws: "6 AA batteries"."""
    for match in _NUMBER.finditer(text):
        end = match.end()
        value = next(iter(_values(match)), 0.0)
        is_count = value == int(value) and 1 <= value <= MOST_THINGS
        if not is_count or _UNIT.match(text, _gap_end(text, end)):
            continue
        if not _MEASURE.match(text, end) and _COUNTED.match(text, end):
            return int(value)
    for match in _WORD.finditer(text):
        value, end = _word_value(match.group()), match.end()
        if value and value >= 2 and not _MEASURE.match(text, end) and not _THREAD.match(text, end):
            return int(value)
    return None


@lru_cache(maxsize=32)
def lengths_mm(text: str) -> frozenset[float]:
    """Every length the text can mean, in millimeters."""
    found = mentions(text)
    other = {mention.unit for mention in found if mention.unit} - {"mm", "m"}
    result: set[float] = set()
    for mention in found:
        if mention.other:
            continue
        if mention.unit:
            result.add(mention.value * MM_PER[mention.unit])
        else:
            result.add(mention.value)
            result.update(mention.value * MM_PER[unit] for unit in other)
    return frozenset(result)


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= max(0.051, abs(b) * 0.004)


def times_said(value_mm: float, text: str) -> int:
    """How often the text names this length."""
    spots = {
        mention.start
        for mention in mentions(text)
        for unit in ([mention.unit] if mention.unit else ["mm", *_other_units(text)])
        if not mention.other and _close(mention.value * MM_PER[unit], value_mm)
    }
    return len(spots)


def _other_units(text: str) -> set[str]:
    return {m.unit for m in mentions(text) if m.unit} - {"mm", "m"}


_THE_HOLE = re.compile(
    rf"\s?-?(?:{_UNIT.pattern})[ -]?"
    r"(?:(?:wide|round|through|large|big|small|deep|vertical|horizontal|runde[sn]?"
    r"|große[sn]?) ?){0,2}"
    r"(?:holes?|bores?|loch|löchern?|bohrung(?:en)?)\b",
    re.IGNORECASE,
)


def is_hole_size(value_mm: float, text: str) -> bool:
    """ "A 1/4 inch hole for a rod": the hole itself has this width, and not only the rod."""
    return any(
        mention.unit
        and _close(mention.value * MM_PER[mention.unit], value_mm)
        and _THE_HOLE.match(text, mention.end)
        for mention in mentions(text)
    )


def said_length(value_mm: float, text: str) -> bool:
    return any(_close(value_mm, length) for length in lengths_mm(text))


def said_angle(value: float, text: str) -> bool:
    """A number of degrees, or a number that says nothing about its unit."""
    return any(abs(value - angle) < 1e-6 for angle in _numbers(text, "deg"))


def said_plain(value: float, text: str) -> bool:
    """A number without a unit. "4 mm" and "4 kg" say nothing about how many screws there are."""
    return any(abs(value - number) < 1e-6 for number in _numbers(text, "count"))


Unit = Literal["mm", "deg", "count"]


def _numbers(text: str, unit: Unit) -> Iterable[float]:
    """The numbers in the text that can be a value of this kind."""
    if unit == "mm":
        return lengths_mm(text)
    if unit == "deg":
        return [
            m.value
            for m in mentions(text)
            if m.measure == "deg" or not (m.unit or m.measure or m.other)
        ]
    return [m.value for m in mentions(text) if m.unit is None and m.measure in {None, "other"}]


# --------------------------------------------------------------------------- weights and forces

GRAVITY = 9.81
_NEWTONS = {
    "kN": 1000.0,
    "N": 1.0,
    "kg": GRAVITY,
    "g": GRAVITY / 1000,
    "lb": GRAVITY * 0.45359237,
    "oz": GRAVITY * 0.028349523,
    "pfund": GRAVITY / 2,
    "t": GRAVITY * 1000,
}


@dataclass(frozen=True, slots=True)
class Weight:
    """A weight or a force that stands in the text."""

    value: float
    unit: str
    quote: str
    start: int = 0
    end: int = 0

    @property
    def newtons(self) -> float:
        return self.value * _NEWTONS[self.unit]

    @property
    def mass_kg(self) -> float | None:
        """None for a force."""
        return None if self.unit in {"N", "kN"} else round(self.newtons / GRAVITY, 6)

    def same(self, other: Weight) -> bool:
        """ "5 kg (11 lb)" and "50 N, so about 5 kg" name one load in two ways."""
        return abs(self.newtons - other.newtons) <= 0.03 * max(self.newtons, other.newtons)

    def __str__(self) -> str:
        names = {"pfund": "Pfund"}
        return f"{self.value:g} {names.get(self.unit, self.unit)}"


# Who weighs it? "The bracket must weigh less than 50 g" is about the part, and "a hook for a bag
# that weighs up to 5 kg" is about the load. A load that is taken for the weight of the part would
# be lost, and a weight limit that is taken for the load would be wrong. So the two are told apart
# only by clear words. Everything else is "open": then the user gets a question, or a sentence in
# the answer. Nobody knows what a part weighs that is not made yet. So "X weighs 5 kg" alone is
# never a limit.

_LESS = (
    r"(?:no more than|not more than|less than|at most|under|below|up to|max\w*\.?|weniger als|unter"
    r"|höchstens|nicht mehr als|bis zu)"
)
_WEIGHS = re.compile(
    r"(?:(?P<verb>\bweigh(?:s|ed|ing)?|\bwieg(?:t|en|e|end))"
    rf"(?:\s+(?:(?P<limit>{_LESS})|(?P<more>more than|over|mehr als|über)))?"
    rf"|\b(?:be|stays?|remains?|keep) (?:(?P<limit2>{_LESS})|(?P<more2>more than|over))"
    r"|(?P<than>\b(?:lighter than|leichter als))|(?P<more3>\b(?:heavier than|schwerer als)))"
    r"(?:\s+(?:only|just|about|around|exactly|nur|etwa|ungefähr|genau))?\s*-?\s*$",
    re.IGNORECASE,
)
_LESS_AT_END = re.compile(rf"\b{_LESS}\s*$", re.IGNORECASE)
_WEIGHS_AFTER = re.compile(
    r"[\d.,/]+ ?[^\W\d_]+\s+(?:wiegt|wiegen|wiege|schwer|bleiben|bleibt)\b", re.IGNORECASE
)
""" "Der Halter soll höchstens 50 g wiegen" has its verb behind the number"""
_LESS_AFTER = re.compile(r"[\d.,/]+ ?[^\W\d_]+\s+(?:at most|max\w*|or less|höchstens)\b", re.I)
_FULL_AFTER = re.compile(
    r"[\d.,/]+ ?[^\W\d_]+\s+(?:when|if|with|fully|loaded|full|filled|in total|wenn|mit|voll)\b",
    re.I,
)
""" "It should weigh about 8 kg when full": a bracket is never full"""
_WEIGHT_OF = re.compile(
    rf"\b(?:weight|gewicht)\s+(?:of|for|von|der|des)\s+(?!(?:{_LESS})\b)(?P<who>[^,.;:]{{2,40}}?)"
    rf"(?:\s*:|\s+(?:is|are|ist|must be|should be|to|auf))?(?:\s+(?P<limit>{_LESS}))?\s*$",
    re.IGNORECASE,
)
_ITSELF_AFTER = re.compile(r"\S+(?:\s+\S+)?\s+(?:itself|selbst)\b", re.IGNORECASE)
_HEBREW = re.compile(
    r"(?P<who>[^\W\d_]*)\s*(?P<itself>(?<=\s)עצמ[והם]\s+)?"
    r"(?:(?P<must>צרי[ךכ]ה?|חייבת?|אמורה?|מותר|אסור)|יכולה?|עשויה?|(?P<no>לא))?\s*"
    r"(?<![^\W\d_])(?P<verb>ו?ש?ו?[לית]?שקול|ו?ש?שוקלת?|ב?משקל)\s+"
    r"(?P<limit>עד|פחות מ|מתחת ל|לכל היותר|(?P<more>יותר מ)|(?P<fact>))\s*-?\s*$"
)
_HEBREW_PART = re.compile(
    r"[הלש]{0,2}(?:תושבת|וו|מתלה|מחזיק|מעמד|חלק|ידית|קולב|זווית|מדף|הוא|היא)$"
)
_TAIL = re.compile(
    r"(?:\b(?:(?P<must>must|should|shall|has to|have to|needs? to|ought to|soll(?:te)?|muss|darf)"
    r"|(?P<mustnt>(?:must|should|ca|wo|sha)n['’]?t|may not|cannot)"
    r"|(?P<no>no|not|never|nicht|(?:is|are|does|do)n['’]?t)"
    r"|(?P<which>that|which|who|(?<=, )(?:der|die|das))"
    r"|(?P<itself>itself|themselves|selbst)|will|would|can|could|may|might|to|be|is|are|only|just|also"
    r"|now|then|always|kann|wird|auch|jetzt|nur)|,(?=\s*$))\s*$",
    re.IGNORECASE,
)
_SIZES_AT_END = re.compile(
    r"[, ]+(?:(?:for|with|of|holding|für|mit)\s+)?\d[\d.,]*(?:\s*[x×]\s*[\d.,]+)*\s*"
    r"(?:mm|cm|kg|g|lbs?|inch(?:es)?|in)?(?:\s+(?:wide|long|high|thick|tall|deep|breit|hoch|lang|dick"
    r"|walls?|wall thickness))?\s*$",
    re.IGNORECASE,
)
_PART_WORD = (
    r"(?:brackets?|hooks?|holders?|parts?|mounts?|clips?|stand|handles?|hangers?|print|piece|design"
    r"|(?:whole|complete|entire) thing|ganze|teil"
    r"|[^\W\d_]*(?:halter|haken|halterung|konsole|winkel|ständer|griff))"
)
_ARTICLE = (
    r"(?:the|an?|this|that|these|my|your|its|our|his|her|each|every|one|two|dem|den|der|die|das|ein\w*"
    r"|mein\w*|sein\w*|ihr\w*|jede\w*)"
)
_WORDS = r"(?:(?!(?:with|of|and|that|mm|mit|von|und)\b)[^\W\d][\w-]*\s+){0,3}[^\W\d][\w-]*$"
_HELD = re.compile(
    r"\b(?:for|on|in|at|from|under|onto|inside|behind|hold\w*|carr(?:y|ies|ying)|supports?|hangs?"
    r"|and|plus|für|auf|an|am|im|unter|hält|halten|trägt|tragen|und|sowie)\s+"
    rf"(?:{_ARTICLE}\s+)?{_WORDS}",
    re.IGNORECASE,
)
_MAYBE_HELD = re.compile(
    rf"\b(?:for|of|with|für|von|mit)\s+(?:{_ARTICLE}\s+)?{_WORDS}", re.IGNORECASE
)
_THE_PART = re.compile(rf"\b{_PART_WORD}$", re.IGNORECASE)
_ONLY_PART = re.compile(rf"(?:{_ARTICLE}\s+)?(?:[\w-]+\s+)?{_PART_WORD}$", re.IGNORECASE)
_HEAD = re.compile(
    rf"(?:the|this|that|der|die|das|diese\w*)\s+(?:[\w-]+\s+)?{_PART_WORD}\s+(?:for|with|of|to|für|mit)\b",
    re.IGNORECASE,
)
_LOAD_WORD = re.compile(r"\b(?:loads?|contents?|cargo|payload|last|inhalt)$", re.IGNORECASE)
_MINE = re.compile(r"(?:my|our|his|her|their|mein\w*|unser\w*)\b", re.IGNORECASE)
_WHATEVER = re.compile(
    r"(?:^|[,;]\s*)(?:was|what|whatever|everything|anything|alles)\b[^,;]*,?$", re.IGNORECASE
)
_SHORT_SUBJECT = re.compile(
    rf"(?:{_ARTICLE}|they|these|those|sie|alle?)\b(?:\s+[\w-]+){{0,3}}$", re.I
)
_IT = re.compile(
    r"(?:\b(?P<place>on|in|into|at|under|from|inside|of|with|for|an|auf|in)\s+"
    r"|\b(?P<asked>make|want|need|keep|get|let|have)\s+)?\b(?:it|this|es|er|sie)$",
    re.IGNORECASE,
)
_A_SENTENCE = re.compile(r"[.!?](?=\s)|[;\n]")
_NO_NAME = (
    r"(?!(?:for|with|that|which|to|on|of|made|the|my|our|für|mit|der|die|das|aus|it|this|i|we|ich"
    r"|make|is)\b)"
)
_NAME = re.compile(
    # Words end only at spaces, and nothing is tried twice. One long word would take minutes.
    rf"^\s*+(?:(?:an?|ein\w*+)\s++)?(?P<words>{_NO_NAME}[^\W\d][\w-]*+"
    rf"(?:\s++{_NO_NAME}[^\W\d][\w-]*+){{0,3}})\s*+"
    r"(?=$|[,.;:(\d]|(?:for|with|that|which|to|on|of|made|für|mit|der|die|das|aus)\b)",
    re.IGNORECASE,
)

Who = Literal["part", "thing", "open", ""]


def _named_first(who: str, text: str) -> bool:
    """ "Tablet tray for the wall. The tray must weigh less than 300 g": the tray is the part."""
    name = _NAME.match(text)
    last = who.split()[-1].lower() if who.split() else ""
    return name is not None and bool(last) and name["words"].split()[-1].lower() == last


def who_weighs(text: str, start: int) -> Who:
    """Whether the weight at this place is a limit for the part itself, or belongs to a thing that
    the part holds. "open" when both can be meant, and nothing without a word for weighing."""
    who = _who(text, start)
    if who not in {"open", ""} or not _limited(text, start):
        return who
    clause = _clause(text, start)
    if not (_CARRIES.search(clause) or _SHARED.search(clause)):
        about_weight = who or _WEIGHT_WORD.search(clause) or _ITSELF_AFTER.match(text, start)
        if about_weight and _much_lighter(text, start):
            return "part"  # "holds 5 kg and weighs less than 50 g"
        begin = max(0, start - 200)
        begin = max((m.end() for m in _A_SENTENCE.finditer(text, begin, start)), default=begin)
        limit = _LESS_AT_END.search(text[begin:start])
        if (
            limit
            and _heaviness(text).get(start, 0.0) < GRAVITY
            and _LIGHT.search(text[begin:start])
        ):
            return "part"  # "as light as possible, under 40 grams"
    return who


_LIGHT = re.compile(
    r"\bas (?:light|lightweight) as possible\b|\bso leicht wie möglich\b|\bmöglichst leicht\b"
    r"|קלה? ככל האפשר|הכי קלה?",
    re.IGNORECASE,
)


_CLAUSE_ENDS = re.compile(
    r"[,.;:](?=\s|$)|\n|\b(?:and|but|und|aber|sowie|plus)\b|(?<=\s)ו(?=[^\W\d_])", re.IGNORECASE
)
_SHARED = re.compile(r"\b(?:per|each|every|pro|je|jede\w*)\b|לכל|כל אחד", re.IGNORECASE)


def _clause(text: str, start: int) -> str:
    """The words around this place, up to the next comma or "and"."""
    first = max(0, start - 200)
    begin = max((m.end() for m in _CLAUSE_ENDS.finditer(text, first, start)), default=first)
    number = re.compile(r"[\d.,/ ]+").match(text, start)
    end = _CLAUSE_ENDS.search(text, number.end() if number else start, start + 200)
    return text[begin : end.start() if end else start + 200]


@lru_cache(maxsize=32)
def _heaviness(text: str) -> dict[int, float]:
    """The weights of the text in newtons, by their place."""
    found: dict[int, float] = {}
    for mention in mentions(text):
        if mention.measure in _NEWTONS:
            value = abs(mention.value) * _NEWTONS[mention.measure]
            found[mention.start] = max(value, found.get(mention.start, 0.0))
    return found


def _limited(text: str, start: int) -> bool:
    """Whether the words right before or after a weight make it a limit or what something weighs."""
    before = text[max(0, start - 60) : start]
    return bool(
        _LESS_AT_END.search(before)
        or _LESS_AFTER.match(text, start)
        or _WEIGHS.search(before)
        or (not before.isascii() and _HEBREW.search(before))
    )


_HEBREW_LIMIT = re.compile(r"(?:עד|פחות מ|יותר מ|מתחת ל|לכל היותר)\s*-?\s*$")


def has_limit(text: str, start: int) -> bool:
    """ "Under 120 g" or "120 g at most"."""
    before = text[max(0, start - 60) : start]
    words = _LESS_AT_END.search(before) or _LESS_AFTER.match(text, start)
    return bool(words or _HEBREW_LIMIT.search(before))


def _much_lighter(text: str, start: int) -> bool:
    """The text has another weight that is at least three times as large: "4 kg speaker, the stand
    weighs under 500 g"."""
    found = _heaviness(text)
    own = found.get(start, 0.0)
    return own > 0 and max(found.values()) >= 3 * own


_A_LATER_IT = re.compile(r"^(?:\W*|(?:it|this|es|er|sie))$", re.IGNORECASE)


_PER_PART = re.compile(r"\b(?:per|pro)\s+[^\W\d_]+\s*$", re.IGNORECASE)
""" "20 kg, at most 2 kg per hook": each hook carries that much"""


def _who(text: str, start: int) -> Who:
    before = text[max(0, start - 200) : start]
    before = before[max((m.end() for m in _A_SENTENCE.finditer(before)), default=0) :]
    if not before.isascii() and (hebrew := _HEBREW.search(before)):
        return _hebrew_subject(hebrew, before)
    limit = more = False
    near = max(0, len(before) - 80)  # these patterns end at the weight, so they start near it
    if match := _WEIGHS.search(before, near):
        who = before[: match.start()]
        limit = bool(match["limit"] or match["limit2"] or match["than"])
        limit = limit or bool(_LESS_AFTER.match(text, start))
        more = bool(match["more"] or match["more2"] or match["more3"])
    elif match := _WEIGHT_OF.search(before, max(0, near - 60)):
        who = match["who"]
        limit = bool(match["limit"] or _LIMIT.search(before))
    else:
        # "soll höchstens 50 g wiegen", "a mount under 15 g" and "under 50 g itself"
        less = _LESS_AT_END.search(before, near)
        who, limit = before[: less.start()] if less else before, less is not None
        short = limit and (_THE_PART.search(who.rstrip()) or _ITSELF_AFTER.match(text, start))
        if (not short and not _WEIGHS_AFTER.match(text, start)) or _PER_PART.search(who):
            return ""
    must = which = no = False
    itself = bool(_ITSELF_AFTER.match(text, start))
    full = bool(_FULL_AFTER.match(text, start))
    small = _heaviness(text).get(start, 0.0) < GRAVITY
    who = who.strip()
    for _ in range(12):  # "a bracket, 80 mm wide, that must not"
        tail = _TAIL.search(who) or _SIZES_AT_END.search(who)
        if tail is None:
            break
        if tail.re is _TAIL:
            must = must or bool(tail["must"] or tail["mustnt"])
            which = which or bool(tail["which"])
            no = no or bool(tail["no"] or tail["mustnt"])
            itself = itself or bool(tail["itself"])
            if tail[0].startswith(",") and not which:
                break
        who = who[: tail.start()].rstrip()
    limit = limit or (more and no)
    found = _subject(who, text, limit=limit, must=must, which=which, itself=itself)
    if found == "part" and not itself and not small and _A_LATER_IT.search(who):
        return "open"  # "A hook for my bag. It must weigh less than 5 kg"
    return "thing" if full and found == "open" else found


def _hebrew_subject(match: re.Match[str], before: str) -> Who:
    """The noun stands right before the verb: "התיק שוקל עד 5 ק"ג" is about the bag."""
    no = match["no"] or match["who"].endswith("לא")
    if match["more"] and not no:
        return "thing"  # "more than 5 kg" is no limit
    if "משקל" in match["verb"] and _CARRIES.search(before):
        return "thing"
    if match["itself"] and _HEBREW_PART.match(match["who"]) and not match["more"]:
        return "part"  # "the shelf itself may weigh at most 200 g"
    who = "" if match["verb"].startswith("ו") else match["who"]  # "and weighs"
    if who in {"לא", "שלא"}:
        return "part"  # "that it will not weigh more than 50 g"
    if _HEBREW_PART.match(who):
        return "part" if match["fact"] is None else "open"
    return "thing" if who else "open"


def _subject(who: str, text: str, *, limit: bool, must: bool, which: bool, itself: bool) -> Who:
    """What the words before "weighs" are: the part, a thing, or one of the two."""
    wish = limit or must
    if _WHATEVER.search(who) or _LOAD_WORD.search(who):
        return "thing"
    if not who or re.search(r"(?:[,:(-]|\b(?:and|but|or|und|aber|oder))$", who, re.IGNORECASE):
        if limit and (must or itself):
            return "part"
        return "open" if wish else ""
    if who.lower() == "sie" and not must:
        return "thing"  # "eine Lampe. Sie wiegt bis zu 2 kg"
    if it := _IT.search(who):
        if it["place"]:
            return "thing"  # "the books on it"
        if limit and (must or itself or it["asked"]):
            return "part"
        return "open" if wish or itself else ""
    who = re.sub(r"^(?:and|but|und|aber)\s+", "", who.rsplit(",", 1)[-1].strip(), flags=re.I) or who
    if _HEAD.match(who):
        return "part" if limit else "open"  # "the bracket for my lamp"
    if _THE_PART.search(who) or _named_first(who, text):
        if _HELD.search(who):
            # "A mount for a wall bracket that weighs less than 50 g" can be both.
            # "The camera is 120 g and the mount should be under 25 g" is about the mount.
            return "open" if limit and (must or _MAYBE_HELD.search(who)) else "thing"
        if limit:
            return "part"
        alone = _ONLY_PART.match(who) or _named_first(who, text)
        # "A stand for a sculpture. The piece weighs 3 kg": here the piece is the sculpture.
        return "open" if must or (alone and not who.lower().endswith("piece")) else "thing"
    if not wish:
        return "thing"
    if _HELD.search(who):
        return "open" if must else "thing"
    if which or not _SHORT_SUBJECT.match(who):
        return "open"
    # "The knob must weigh less than 20 g" says nothing else. "A hook for a coat. The coat should
    # weigh less than 3 kg" names the part with another word.
    other = re.search(rf"\b{_PART_WORD}\b", text, re.IGNORECASE) or _NAME.match(text)
    return "thing" if not must or _MINE.match(who) or other else "open"


_ONE = re.compile(
    r"(?<!half )\b(?P<a>an?) (?=kilo\w*|pound\b|newton\b|ton(?:ne)?\b)", re.IGNORECASE
)


_HALF_BEFORE = re.compile(r"\b(?:and|und) (?:an? |one |ein\w* )?$", re.IGNORECASE)
_HALF_AFTER = re.compile(r"\s+(?:and a half|und ein(?:e|en)? halb\w*|וחצי)\b(?!-)", re.IGNORECASE)
""" "Two and a half kg" and "a kilo and a half": our code reads only one of the two numbers, so the
number of the AI stays."""


_Spot = tuple[int, int, float, str]


def _with_a_half(text: str, spot: _Spot) -> bool:
    """ "Two and a half kg", but not "a 3 kg board and a 0.5 kg lamp"."""
    start, end, value, _ = spot
    in_words = value == 0.5 and not text[start].isdigit()
    before = in_words and _HALF_BEFORE.search(text[max(0, start - 20) : start])
    return bool(before or _HALF_AFTER.match(text, end))


def _spots(text: str) -> list[_Spot]:
    spots = [(m.start, m.end, m.value, m.measure) for m in mentions(text) if m.measure in _NEWTONS]
    for match in _ONE.finditer(text):
        if named := _MEASURE.match(text, match.end()):
            spots.append((match.start(), named.end(), 1.0, _measure_of(named)))
    return spots


def has_half_a_weight(text: str) -> bool:
    """Whether the text has a weight such as "two and a half kg", which `weights` leaves out."""
    return any(_with_a_half(text, spot) for spot in _spots(text))


@lru_cache(maxsize=32)
def weights(text: str) -> tuple[Weight, ...]:
    """Every weight and force that the text names, each one once. Of a range such as "3 to 8 kg"
    only the highest one counts. What the part itself may weigh is no load."""
    spots = sorted((s for s in _spots(text) if not _with_a_half(text, s)), key=lambda s: s[:2])
    grams = {s: max(v for _, v in pairs) for s, pairs in groupby(
        ((s, v) for s, _, v, u in spots if u == "g"), key=lambda pair: pair[0])}  # fmt: skip
    found: list[Weight] = []
    for index, (start, end, value, unit) in enumerate(spots):
        if unit not in _NEWTONS or not value or who_weighs(text, start) == "part":
            continue
        if unit == "g" and grams.get(start, value) > value:
            continue  # "1,200 g" are 1200 g, and nobody means 1.2 g
        weight = Weight(abs(value), unit, " ".join(text[start:end].split()), start, end)
        following = spots[index + 1] if index + 1 < len(spots) else None
        if following and is_range(text, start, end, following[0]):
            other = Weight(abs(following[2]), str(following[3]), "", *following[:2])
            if other.newtons >= weight.newtons:
                continue  # the next one is the highest
            spots[index + 1] = (start, following[1], value, unit)
            continue
        if not any(weight.same(other) for other in found):
            found.append(weight)
    return tuple(found)


def own_weight(text: str) -> str:
    """ "It must weigh less than 50 g": what the part itself may weigh, or what it weighs."""
    for mention in mentions(text):
        start = mention.start
        if mention.measure in _NEWTONS and who_weighs(text, start) == "part":
            return " ".join(text[start : mention.end].split())
    return ""


_LIMIT = re.compile(
    r"\bmax\w*|\bhighest\b|\bat most\b|\b(?:no|not) more than\b|\bup to\b|\bunder\b|\bbelow\b"
    r"|\bless than\b|\blimit|\bhöchst\w*|\bunter\b|\bnicht mehr als\b|\bbis zu\b"
    r"|\bweniger als\b|\blighter than\b|\bleichter als\b|\bheavier than\b|\bschwerer als\b"
    r"|\b(?:reduc|lower|decreas|cut|bring|get|reduzier|senk|verringer)\w*\b[^.;]{0,20}"
    r"\b(?:weight|gewicht)\b[^.;]{0,30}\b(?:to|auf)\b"
    r"|לכל היותר|מקסימ|עד",
    re.IGNORECASE,
)
_WEIGHT_WORD = re.compile(
    r"\bweigh\w*|\bweights?\b|\bas light as\b|\blightweight\b|\bvery light\b|\bheavy\b|\bschwer\b"
    r"|\bwieg\w*|\w*gewicht\b|משקל|שוקל|לשקול",
    re.IGNORECASE,
)
_A_THING = re.compile(
    r"\b(?:for|hang\w*|hung|put|stands|standing|on it|hold|holds|holding|capacity|für|häng\w*"
    r"|stell\w*|darauf|daran|trag\w*)\b"
    r"|לתלות|תלוי|לשים",
    re.IGNORECASE,
)


_NO_SUPPORTS = re.compile(
    r"\b(?:without|no|avoid\w*|with|ohne|keine?|mit)\s+(?:[^\W\d_]+\s+){0,2}?supports?\b"
    r"(?!\s+(?:an?\b|up to|at least|about|max|\d))",
    re.IGNORECASE,
)
"""Supports of a print, which carry no load"""
_SHORT = re.compile(r"\b(max|min|approx|ca|abs|no|nr)\.(?=\s)", re.IGNORECASE)


def without_supports(text: str) -> str:
    """The text without the supports of a print, which carry no load."""
    return _NO_SUPPORTS.sub(" ", text)


def names_a_carried_thing(text: str) -> bool:
    """ "It holds", "I hang a picture on it", "for a bag": words about what the part carries."""
    return carries(text) or bool(_A_THING.search(text))


def is_carried(text: str) -> bool:
    """Whether the words right around a weight say that the part carries it. "It holds fine, use
    200 g of plastic" does not."""
    text = without_supports(text)
    return any(names_a_carried_thing(_clause(text, weight.start)) for weight in weights(text))


def unclear_weight(text: str) -> bool:
    """ "Max weight 200 g" can be what the part carries, or what it may weigh itself. Only the user
    knows, when no word of the sentence is about carrying or holding."""
    text = without_supports(_SHORT.sub(r"\1", text))
    begin = 0
    for weight in weights(text):
        who = who_weighs(text, weight.start)
        if who == "open":
            return True
        stop = re.search(r"[.;!?](?=\s|$)|\n", text[weight.end :])
        begin = max([begin, *(m.end() for m in _A_SENTENCE.finditer(text, begin, weight.start))])
        part = text[begin : weight.end + stop.start() if stop else len(text)]
        begin = weight.end
        # Few parts carry less than a kilogram, and most weigh less.
        limit, light = _LIMIT.search(part), weight.newtons < GRAVITY
        heavy = _WEIGHT_WORD.search(part)
        if who != "thing" and ((limit and light) or (heavy and (limit or light))):
            return not names_a_carried_thing(part)
    return False


_CARRIES = re.compile(
    r"\b(?:holds?|holding|carr(?:y|ies|ying)|lifts|(?:can|to|must|will|should) lift|lifting"
    r"|rated|supports?|supporting|bears?|withstands?|load(?:ed)?(?![- ]bearing)"
    r"|trägt|tragen|hält|halten|last|belast\w*|aushalten)\b"
    r"|מחזיק|להחזיק|יחזיק|לשאת|נושא|עומס|לסחוב",
    re.IGNORECASE,
)
_EACH_AFTER = re.compile(
    r"[^.,;]{0,12}?\b(?:each|every|per|apiece|pro|je|jede[nmrs]?)\b"
    r"(?:\s+(?:single )?(?P<thing>[^\W\d_]{3,}))?"
    r"|[^.,;]{0,12}?(?<!\w)לכל (?:אחד|אחת)?(?P<thing2>[^\W\d_]{2,})?",
    re.IGNORECASE,
)
_EACH_BEFORE = re.compile(
    r"(?:\b(?:each|every|per|je|jeweils|pro|jede[nmrs]?)|(?<!\w)[הלוב]?כל)\b"
    r"(?:\s+(?!kilo)(?P<thing>[^\W\d_]{3,}))?[^.,;]{0,25}$",
    re.IGNORECASE,
)


def carries(text: str) -> bool:
    return bool(_CARRIES.search(text))


_ABOUT_A_LOAD = re.compile(
    r"\b(?:weigh\w*|weights?|forces?|heavy|heavier|hang\w*|press\w*|pull\w*|push\w*|strong\w*"
    r"|kraft|gewicht|wieg\w*|schwer\w*"
    r"|häng\w*|zieh\w*|zug|drück\w*|stell\w*|stark)\b|משקל|כוח|לתלות|תלוי|לשים|למשוך|לוחץ|כבד|שוקל",
    re.IGNORECASE,
)


_PUT_ON = re.compile(
    r"\b(?:put|place|stand|rest|lean|sit|set)s?\b.{0,60}\b(?:on|onto|there)\b", re.IGNORECASE
)
_OTHER_USE = re.compile(
    r"\b(?:labels?|stickers?|signs?|text|names?|logos?|holes?|room|space)\b", re.IGNORECASE
)
"""In "put a label for a 3 kg bag on it", the bag is no load."""


def about_a_load(text: str) -> bool:
    """A message about what the part carries, and not only one with a number of kilograms."""
    text = without_supports(text)
    if carries(text) or _ABOUT_A_LOAD.search(text):
        return True
    return bool(_PUT_ON.search(text)) and not _OTHER_USE.search(text)


def for_each(weight: Weight, text: str) -> int | None:
    """How many times the weight hangs on the part: 4 for "4 hooks, 5 kg each". 1 when it is not
    for each of several things, and None when the text does not say how many there are."""
    after = _EACH_AFTER.match(text, weight.end)
    before = _EACH_BEFORE.search(text, max(0, weight.start - 45), weight.start)
    each = after or before
    if each is None:
        return 1
    things = {"thing": each["thing"]} | each.groupdict()
    thing = next((word for word in things.values() if word), None)
    if thing:
        stem = re.escape(thing[: max(3, len(thing) - 2)])
        if count := count_before(text, rf"(?:[^\W\d_]+ )?[^\W\d_]{{0,3}}{stem}[^\W\d_]*"):
            return count
    return count_things(text)


_CLAUSE = re.compile(
    r"[,.;:!?]|\b(?:and|but|so|for|that|which|who|und|aber|für|damit|dass|sondern)\b"
    r"|(?<!\w)(?:אבל|כדי)(?!\w)",
    re.IGNORECASE,
)
_ABSOLUTE = re.compile(
    r"(?:\b(?:to|auf|now|jetzt|is|ist"
    r"|at least|at most|up to|than|als|mindestens|höchstens|bis(?: zu)?)"
    r"|\b(?:heavier|lighter|higher|lower) [^\W\d_]+ of"  # "a heavier load of 8 kg"
    r"|=|עכשיו|לפחות|עד|יותר מ-?|(?<!\w)ל-?)"
    r"(?:\s+(?:about|around|approximately|roughly|etwa|ungefähr|circa|ca\.?|בערך))?\s*$",
    re.IGNORECASE,
)
_BY = re.compile(r"\b(?:by|um)\s*(?:another |weitere )?$|(?<!\w)ב-?\s*$", re.IGNORECASE)
_UP = re.compile(
    r"\b(?:more|higher|heavier|increas\w*|rais\w*|add(?:ed|itional\w*)?|extra|another|plus|further|mehr"
    r"|höher\w*|schwerer|erhöh\w*|steiger\w*|zusätzlich\w*|weitere\w*|dazu)\b"
    r"|יותר|(?<!\w)עוד(?!\w)|נוס[פף]\w*|הוס[פף]\w*|תוסי[פף]\w*|הגד[יל]\w*|תגדיל\w*|להגדיל|להעלות|תעלה",
    re.IGNORECASE,
)
_DOWN = re.compile(
    r"\b(?:less|lower\w*|lighter|decreas\w*|reduc\w*|minus|fewer|weniger|niedriger\w*|leichter"
    r"|verringer\w*|reduzier\w*|senk\w*)\b|פחות|הקט[ינן]\w*|תקטין\w*|להקטין|הורד\w*|להוריד|תוריד",
    re.IGNORECASE,
)


_MORE_OF_IT = re.compile(
    r"\s*(?:more|less|extra|additional|higher|lower|heavier|lighter|mehr|weniger|zusätzlich|יותר|פחות"
    r"|נוספים)(?!\w)",
    re.IGNORECASE,
)
_OR = re.compile(r"\s*(?:or|and|oder|und|או)(?!\w)", re.IGNORECASE)
""" "8 kg or more" is no difference."""


def steps(weight: Weight, text: str) -> tuple[int, ...]:
    """Whether the weight is a difference: 1 for "3 kg more", -1 for "3 kg less", both when only
    "by 3 kg" stands there, and nothing for "increase it to 8 kg"."""
    before = text[max(0, weight.start - 60) : weight.start]
    after = text[weight.end : weight.end + 40]
    # "At least 3 kg more", but not "at least 3 kg, more is better"
    if _ABSOLUTE.search(before) and not _MORE_OF_IT.match(after):
        return ()
    by = _BY.search(before)
    near = before if by else _CLAUSE.split(before)[-1]
    near = " ".join(near.split()[-5:]) + " | "
    if not _OR.match(after):
        near += " ".join(_CLAUSE.split(after)[0].split()[:3])
    found = [sign for sign, words in ((1, _UP), (-1, _DOWN)) if words.search(near)]
    return tuple(found) if len(found) == 1 else (1, -1) if by or found else ()


_INSTEAD = re.compile(
    r"(?:\b(?:instead of|rather than|not|no longer|statt|anstatt|anstelle von|nicht(?: mehr)?)"
    r"|במקום|ולא)\s*$",
    re.IGNORECASE,
)
_FROM = re.compile(r"(?:\b(?:from|von)|(?<!\w)מ-?)\s*$", re.IGNORECASE)
_ALONE = re.compile(
    r"(\d(?:[.,]\d+)?)\s*(?:instead of|rather than|statt|anstatt|במקום)\s*$", re.IGNORECASE
)
_TO_NEXT = re.compile(rf"\s*(?:to|auf|ל-?)\s*(?:{_LESS}\s*)?", re.IGNORECASE)


def without_old_weights(text: str) -> tuple[str, str]:
    """ "8 kg instead of 5 kg" and "from 5 to 8 kg" name the new load and the old one. Returns the
    text without the old one, and the old one."""
    spots = [m for m in mentions(text) if m.measure in _NEWTONS]
    for index, spot in enumerate(spots):
        before = text[max(0, spot.start - 30) : spot.start]
        following = spots[index + 1] if index + 1 < len(spots) else None
        changes = following and _TO_NEXT.fullmatch(text, spot.end, following.start)
        if _INSTEAD.search(before) or (changes and _FROM.search(before)):
            cut, rest = text[spot.start : spot.end], text[spot.end :]
            if _ALONE.search(before):  # "8 instead of 5 kg": the unit belongs to both.
                rest = f"{spot.measure} {rest}"
                number = _ALONE.search(text, 0, spot.start)
                text = f"{text[: number.end(1)]} " if number else text
                return f"{text}{rest}", f"{cut} {spot.measure}"
            return f"{text[: spot.start]} {rest}", f"{cut} {spot.measure}"
    return text, ""


_RELATIVE = re.compile(
    r"\w(?:er|der)\b|\bby\b|\bum\b|\bmore|\bless|\badd|\bplus|\bminus|\btimes|\btwice|doubl|\bhal[fv]"
    r"|%|percent|prozent|doppelt|mehr|weniger|grow|shrink|reduc|increas|decreas|extend|shorten"
    r"|widen|apart|closer|יותר|פחות|הוסף|תוסיף|הגדל|הקטן|תגדיל|תקטין|כפול|פי |חצי|אחוז",
    re.IGNORECASE,
)


def other_size_said(new_mm: float, text: str) -> float | None:
    """A size that the text gives in clear words, when the new value is not it.

    "Make the width 80 mm" leaves no room for 50. "10 mm wider" or "a bit wider" do, so these
    return None.
    """
    if _RELATIVE.search(text) or said_length(new_mm, text):
        return None
    clear = [m for m in mentions(text) if m.absolute]
    if not clear:
        return None
    return round(clear[0].value * MM_PER[clear[0].unit or "mm"], 4)


def said_change(old: float, new: float, text: str, *names: str, unit: Unit = "mm") -> bool:
    """True when a number in the text leads from the old value to the new one.

    Covers "make it 80 mm", "10 mm wider", "twice as wide" and "20 % longer". Only numbers of the
    same kind count. A difference or a factor counts only in words about this size, so "round the
    corners by 2 mm" changes no width.
    """
    numbers = _numbers(text, unit)
    if any(_close(new, number) for number in numbers):
        return True
    if not _RELATIVE.search(text) or not names_it(text, *names):
        return False
    if any(number and _close(abs(new - old), abs(number)) for number in numbers):
        return True
    if not old:
        return False
    factors: list[float] = []
    for mention in mentions(text):
        if mention.measure == "%":
            factors += [1 + mention.value / 100, 1 - mention.value / 100]
        elif mention.measure == "times" and mention.value > 0:
            factors += [mention.value, 1 / mention.value]
    lowered = text.casefold()
    if any(
        word in lowered for word in ("twice", "double", "doppelt", "verdopp", "כפול", "פי שתיים")
    ):
        factors.append(2)
    if any(word in lowered for word in ("half", "halb", "halbier", "חצי")):
        factors.append(0.5)
    return any(_close(new, old * factor) for factor in factors)


# Words for a size in the three languages, so that "make it wider" may change a locked width.
_TOPICS: dict[str, str] = {
    "width": "wid narrow broad breit schmal רחב צר רוחב",
    "height": "high height tall low short hoch höh höher niedrig גבוה גובה נמוך",
    "length": "long length short lang läng länger kurz kürzer ארוך אורך קצר",
    "depth": "deep depth shallow tief flach shelf עמוק עומק מדף",
    "thickness": "thick thinn dick dünn stark עובי עבה דק",
    "wall": "wall thick thinn wand dick dünn דופן קיר עבה דק",
    "diameter": "diameter wide durchmesser קוטר",
    "hole": "hole bore loch löcher bohrung חור קדח",
    "bore": "bore hole loch bohrung חור קדח",
    "radius": "radius round fillet rund radius רדיוס עיגול",
    "angle": "angle steep flat winkel steil flach זווית",
    "count": "more fewer number mehr weniger anzahl עוד יותר פחות",
    "spacing": "spacing apart closer distance abstand auseinander מרחק מרווח",
}
_ALL = re.compile(
    r"\bscale (?:it|this|that|everything|all|up|down|(?:the |this )?(?:whole |entire )?part)\b"
    r"|\b(?:bigger|smaller|larger|größer|kleiner|everything|alles)\b|גדול|קטן|הכול|הכל",
    re.IGNORECASE,
)
_ONE_DETAIL = re.compile(
    r"\b(?:holes?|bores?|walls?|corners?|edges?|ribs?|radius|fillets?|chamfers?|angles?|slots?"
    r"|pockets?|screws?|spacing|gaps?|rims?|lips?|tips?|widths?|heights?|lengths?|depths?"
    r"|thickness|diameters?|loch|löcher|bohrung\w*|wand|wände|ecken?|kanten?|rippen?|winkel"
    r"|schlitz\w*|breite|höhe|länge|tiefe|dicke|abstand|durchmesser)\b"
    r"|חור|קיר|דופן|פינ|קצה|קצוות|צלע|זווית|חריץ|רוחב|גובה|אורך|עומק|עובי|קוטר|מרווח",
    re.IGNORECASE,
)
_SMALL_WORDS = frozenset({"the", "for", "and", "with", "from", "part", "its"})


def names_it(text: str, *names: str) -> bool:
    """True when the text speaks about a size with one of these names."""
    lowered = text.casefold()
    if _ALL.search(text) and not _ONE_DETAIL.search(text):
        return True  # "bigger", but not "a bigger hole"
    words = {
        word for name in names for word in re.split(r"[^\w]+|_", name.casefold()) if len(word) > 2
    } - _SMALL_WORDS
    stems: set[str] = set(words)
    for word in words:
        stems.update(_TOPICS.get(word, "").split())
    return any(re.search(rf"(?<!\w)[ובהלכמש]?{re.escape(stem)}", lowered) for stem in stems)


_REMOVAL = re.compile(
    r"\b(?:remove|delete|without|drop|no|take (?:away|off|out)|get rid|fewer|less|replace|instead|"
    r"entfern\w*|lösch\w*|ohne|weg|kein\w*|weniger|statt|ersetz\w*)\b"
    r"|הסר|הסירי|תסיר|תוריד|הורד|בלי|ללא|מחק|תמחק|במקום|פחות",
    re.IGNORECASE,
)


def asks_to_remove(text: str) -> bool:
    return bool(_REMOVAL.search(text))


def names_screw(text: str, size: str) -> bool:
    """ "M3", but not the "M3" in "M30" or the "M2" in "M2.5"."""
    return bool(re.search(rf"(?<![a-z]){re.escape(size)}(?!\d|[.,]\d)", text, re.IGNORECASE))


def quote(text: str, candidates: Iterable[str | None]) -> str | None:
    """The first candidate that really stands in the text, or None."""
    squeezed = " ".join(text.split()).casefold()
    for candidate in candidates:
        if candidate and " ".join(candidate.split()).casefold() in squeezed:
            return " ".join(candidate.split())[:300]
    return None


# --------------------------------------------------------------------------- over an edge

_OVER = re.compile(
    r"\b(?:hangs?|hooks?|hanging|clips?|fits?|sits?|slides?|goes|hung)\b[^.]{0,20}\b(?:over|around|onto)\b"
    rf"[^.]{{0,40}}?\b(?P<size>{NUMBER} ?(?:mm|cm))[ -]thick"
    rf"|\b(?:über|auf) (?:ein\w*|d\w+) (?P<dick>{NUMBER} ?(?:mm|cm)) dick",
    re.IGNORECASE,
)


def goes_over(text: str) -> float | None:
    """The thickness of a thing that the part hangs or sits on: "over a 40 mm thick door"."""
    match = _OVER.search(text)
    return next(iter(lengths_mm(match["size"] or match["dick"])), None) if match else None


_MM = rf"({NUMBER})"
_BOARD_EDGE = re.compile(
    rf"\b(?:push\w*|slides?|slid|clips?|clamp\w*|fits?|goes|pressed|sits|snaps?)\b[^.;]{{0,25}}?"
    rf"\b(?:on ?to|on|over|to) (?:the )?(?:front |side |outer )?(?:edge|rim|border)[^.;]{{0,15}}?"
    rf"{_MM} ?mm[- ]thick (?:\w+ )?(?:board|shelf|table|desk|plate|worktop|plank|panel)"
    rf"|\bauf (?:die|eine) (?:\w+ )?kante[^.;]{{0,15}}?{_MM} ?mm (?:dick|stark)",
    re.IGNORECASE,
)


def board_edge(text: str) -> float | None:
    """The thickness of a board whose edge the part is pushed onto."""
    match = _BOARD_EDGE.search(text)
    found = next((group for group in match.groups() if group), None) if match else None
    return float(found.replace(",", ".")) if found else None


FOR_A_HOLE = re.compile(
    r"\b(?:for|into|in|covers?|fits?)\b (?:an? |the |my )?(?:[\w.,]+ ?)?(?:mm|cm|inch|\")"
    r"[\w ]{0,12} (?:hole|opening)\b|\bfür ein\w* [\w.,]+ ?mm[\w ]{0,8} ?(?:loch|öffnung)",
    re.IGNORECASE,
)


def hole_to_fill(text: str) -> float | None:
    """ "For a 60 mm hole in a desk": the part goes into it."""
    match = FOR_A_HOLE.search(text)
    return next(iter(lengths_mm(match[0])), None) if match else None


_COVER = re.compile(r"\b(?:cover|lid|cap)|abdeck|deckel|מכסה", re.IGNORECASE)


def covered_hole(text: str) -> float | None:
    """ "A cover for a 100 mm hole" is wider than the hole, and has no such size itself."""
    return hole_to_fill(text) if _COVER.search(text) else None


_ROUND_THING = re.compile(
    rf"\b(?:round flask|flask|ball|sphere|globe|bulb|egg|kugel|rundkolben|ei|כדור)\b"
    rf"[^.;]{{0,20}}?{_MM} ?mm"
    rf"|{_MM} ?mm (?:wide |thick )?(?:round )?(?:flask|ball|sphere|globe|bulb"
    r"|kugel|rundkolben)",
    re.IGNORECASE,
)


def ball(text: str) -> float | None:
    """The width of a ball or a flask that the part holds."""
    match = _ROUND_THING.search(text)
    found = next((group for group in match.groups() if group), None) if match else None
    return float(found.replace(",", ".")) if found else None


_CLAMPS = re.compile(r"\bclamp\w*|\bvi[sc]e\b|zwinge|klemm", re.IGNORECASE)


_CLAMP_SCREW = re.compile(rf"{_SCREW}|\bM ?\d|\bthumb|\bknebel", re.IGNORECASE)
_NO_SCREW = re.compile(
    r"\b(?:without|no|ohne|keine?)\s+(?:[^\W\d_]+\s+)?(?:screw|bolt|schraube)", re.I
)


def play_of_jaws(text: str) -> float:
    """How much wider than the board the jaws may be. A clamp has room for its screw."""
    clamp = _CLAMPS.search(text) and _CLAMP_SCREW.search(text) and not _NO_SCREW.search(text)
    return 40.0 if clamp else 2.5


_FRAME = re.compile(
    rf"\b(?:frame|border|bezel)\b[^.;]{{0,45}}?{_MM} ?mm wide all (?:a)?round"
    rf"|\b{_MM} ?mm wide (?:frame|border|bezel)\b",
    re.IGNORECASE,
)


def frame_width(text: str) -> float | None:
    """The width of a frame all around its opening."""
    match = _FRAME.search(text)
    found = next((group for group in match.groups() if group), None) if match else None
    return float(found.replace(",", ".")) if found else None


def is_frame_width(size: float, text: str, lengths: Collection[float]) -> bool:
    """A frame has no size of its own width: its outside is twice that wider than its opening."""
    if frame_width(text) != size:
        return False
    return any(abs(a - b - 2 * size) < 0.06 for a in lengths for b in lengths)
