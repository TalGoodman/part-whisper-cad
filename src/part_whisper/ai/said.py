"""Finds out what the user really said.

An AI likes to claim that a value comes from the user. "You said so" locks a value and is shown to
the user, so it is checked here against the text, in English, German and Hebrew.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

MM_PER = {"mm": 1.0, "cm": 10.0, "m": 1000.0, "in": 25.4, "ft": 304.8}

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
    r"(?<![\w.,/])(?P<sign>-)?(?:(?P<whole>\d+)[ -](?P<top>\d+)/(?P<bottom>\d+)"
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


@dataclass(frozen=True, slots=True)
class Mention:
    """A number in the text, and the unit that follows it."""

    value: float
    unit: str | None


def mentions(text: str) -> list[Mention]:
    """Every number in the text. A number without a unit takes the next one: "80 x 60 mm"."""
    found: list[tuple[int, int, list[float]]] = []
    for match in _NUMBER.finditer(text):
        found.append((match.start(), match.end(), _values(match)))
    for match in _WORD.finditer(text.casefold()):
        # Hebrew joins "and", "in" and "the" to the next word.
        word = match.group()
        value = _WORD_VALUES.get(word, _WORD_VALUES.get(word.lstrip("ובהלכ")))
        if value is not None:
            found.append((match.start(), match.end(), [value]))
    found.sort()

    result: list[Mention] = []
    unit: str | None = None
    next_start = len(text)
    for start, end, values in reversed(found):
        own = _UNIT.match(text, end + len(text[end:]) - len(text[end:].lstrip(" -")))
        if own:
            unit = own.lastgroup
        elif not re.fullmatch(
            r"[\s,x×*·/+&-]*(?:by|and|und|mal|to|bis|על)?\s*", text[end:next_start]
        ):
            unit = None
        next_start = start
        result.extend(Mention(value, unit) for value in values)
    result.reverse()
    return result


def _values(match: re.Match[str]) -> list[float]:
    sign = -1.0 if match["sign"] else 1.0
    if match["whole"]:
        bottom = float(match["bottom"])
        return [sign * (float(match["whole"]) + float(match["top"]) / bottom)] if bottom else []
    if match["top2"]:
        bottom = float(match["bottom2"])
        return [sign * float(match["top2"]) / bottom] if bottom else []
    text = match["plain"]
    readings = {
        text.replace(",", "."),
        text.replace(",", ""),
        text.replace(".", "").replace(",", "."),
    }
    values = set()
    for reading in readings:
        if reading.count(".") <= 1 and re.search(r"\d", reading):
            values.add(sign * float(reading))
    return sorted(values)


_LIST = re.compile(
    r"(?<![\w.,])(\d+(?:[.,]\d+)?)\s*[x×*]\s*(\d+(?:[.,]\d+)?)\s*[x×*]\s*(\d+(?:[.,]\d+)?)"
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


def only_a_list(text: str) -> bool:
    """True when there is hardly more than the name of the part and its list of sizes."""
    return len(_WORD.findall(_LIST.sub(" ", text))) <= 4


def count_before(text: str, things: str) -> int | None:
    """How many of these things the text names: "4 screws", "vier Schrauben"."""
    match = re.search(rf"(?<![\w.,])(\d{{1,2}}|[^\W\d_]+)\s+(?:{things})", text, re.IGNORECASE)
    if not match:
        return None
    word = match.group(1).casefold()
    value = float(word) if word.isdigit() else _WORD_VALUES.get(word.lstrip("וב"))
    return int(value) if value and 1 <= value <= 20 and value == int(value) else None


def lengths_mm(text: str) -> set[float]:
    """Every length the text can mean, in millimeters."""
    found = mentions(text)
    other = {mention.unit for mention in found if mention.unit} - {"mm", "m"}
    result: set[float] = set()
    for mention in found:
        if mention.unit:
            result.add(mention.value * MM_PER[mention.unit])
        else:
            result.add(mention.value)
            result.update(mention.value * MM_PER[unit] for unit in other)
    return result


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= max(0.051, abs(b) * 0.004)


def said_length(value_mm: float, text: str) -> bool:
    return any(_close(value_mm, length) for length in lengths_mm(text))


def said_number(value: float, text: str) -> bool:
    return any(abs(value - mention.value) < 1e-6 for mention in mentions(text))


def said_change(old_mm: float, new_mm: float, text: str) -> bool:
    """True when a number in the text leads from the old value to the new one.

    Covers "make it 80 mm", "10 mm wider", "twice as wide" and "20 % longer".
    """
    if said_length(new_mm, text):
        return True
    if any(length and _close(abs(new_mm - old_mm), abs(length)) for length in lengths_mm(text)):
        return True
    if not old_mm:
        return False
    factors: list[float] = []
    for mention in mentions(text):
        if mention.unit is None and mention.value > 0:
            factors += [mention.value, 1 / mention.value]
            factors += [1 + mention.value / 100, 1 - mention.value / 100]
    lowered = text.casefold()
    if any(
        word in lowered for word in ("twice", "double", "doppelt", "verdopp", "כפול", "פי שתיים")
    ):
        factors.append(2)
    if any(word in lowered for word in ("half", "halb", "halbier", "חצי")):
        factors.append(0.5)
    return any(_close(new_mm, old_mm * factor) for factor in factors)


# Words for a size in the three languages, so that "make it wider" may change a locked width.
_TOPICS: dict[str, str] = {
    "width": "wid narrow broad breit schmal רחב צר רוחב",
    "height": "high height tall low short hoch höh höher niedrig גבוה גובה נמוך",
    "length": "long length short lang läng länger kurz kürzer ארוך אורך קצר",
    "depth": "deep depth shallow tief flach shelf עמוק עומק מדף",
    "thickness": "thick thin dick dünn stark עובי עבה דק",
    "wall": "wall thick thin wand dick dünn דופן קיר עבה דק",
    "diameter": "diameter wide big small large durchmesser groß klein kleiner קוטר גדול קטן",
    "hole": "hole bore loch löcher bohrung חור קדח",
    "bore": "bore hole loch bohrung חור קדח",
    "radius": "radius round fillet rund radius רדיוס עיגול",
    "angle": "angle steep flat winkel steil flach זווית",
    "count": "more fewer number mehr weniger anzahl עוד יותר פחות",
    "spacing": "spacing apart closer distance abstand auseinander מרחק מרווח",
}
_ALL = (
    "bigger",
    "smaller",
    "larger",
    "scale",
    "größer",
    "kleiner",
    "גדול",
    "קטן",
    "everything",
    "alles",
)


def names_it(text: str, *names: str) -> bool:
    """True when the text speaks about a size with one of these names."""
    lowered = text.casefold()
    if any(word in lowered for word in _ALL):
        return True
    words = {
        word for name in names for word in re.split(r"[^\w]+|_", name.casefold()) if len(word) > 2
    }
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


def quote(text: str, candidates: Iterable[str | None]) -> str | None:
    """The first candidate that really stands in the text, or None."""
    squeezed = " ".join(text.split()).casefold()
    for candidate in candidates:
        if candidate and " ".join(candidate.split()).casefold() in squeezed:
            return " ".join(candidate.split())[:300]
    return None
