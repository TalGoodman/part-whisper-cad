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


_NO_LENGTH = re.compile(
    r"\s*-?\s*(?:kg|kilo\w*|g|gramm?s?|lbs?|pounds?|n|newtons?|°|deg\w*|grad|%|percent|prozent"
    r"|times|mal so|x as|fach|screws?|bolts?|holes?|schrauben?|löcher\w*|pieces?|stück"
    r"|ק[\"״']?ג|גרם|קילו\w*|מעלות|אחוז\w*|ברגים|חורים)(?!\w)",
    re.IGNORECASE,
)
_COUNTED = re.compile(
    r"\s+(?!(?:by|x|and|und|mal|to|bis|on|auf|in|from|at|for|the|wide|thick|long|high|tall|deep"
    r"|across|outside|inside|outer|inner|diameter|radius|round|hoch|breit|lang|dick|tief|stark"
    r"|außen|innen|rund|durchmesser|with|mit|please|bitte|instead|now|על|רוחב|גובה|אורך|קוטר"
    r"|עובי|עומק)\b)(?:[A-Z]{1,3}\s+)?[^\W\d_]{3,}",
    re.IGNORECASE,
)
_THREAD = re.compile(r"\s*M ?\d|\s+(?:\w+\s+)?(?:screws?|schrauben?|ברגי|בורג)", re.IGNORECASE)
_TO = re.compile(r"(?:\bto|\bauf|=|:|\bbe|\bis|ל-?)\s*$", re.IGNORECASE)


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


def mentions(text: str) -> list[Mention]:
    """Every number in the text. A number without a unit takes the next one: "80 x 60 mm"."""
    found: list[tuple[int, int, list[float], bool]] = []
    for match in _NUMBER.finditer(text):
        found.append((match.start(), match.end(), _values(match), False))
    for match in _WORD.finditer(text.casefold()):
        # Hebrew joins "and", "in" and "the" to the next word.
        word = match.group()
        value = _WORD_VALUES.get(word, _WORD_VALUES.get(word.lstrip("ובהלכ")))
        if value is not None:
            found.append((match.start(), match.end(), [value], True))
    found.sort()

    result: list[Mention] = []
    unit: str | None = None
    next_start = len(text)
    for start, end, values, is_word in reversed(found):
        if is_word and result and re.fullmatch(r"\s+", text[end:next_start]):
            # "ein 60 mm Loch" names one hole, not one millimeter.
            next_start = start
            result.extend(Mention(value, None, other=True) for value in values)
            continue
        own = _UNIT.match(text, end + len(text[end:]) - len(text[end:].lstrip(" -")))
        if own:
            unit = own.lastgroup
        elif not re.fullmatch(
            r"[\s,x×*·/+&-]*(?:by|and|und|mal|to|bis|על)?\s*", text[end:next_start]
        ):
            unit = None
        next_start = start
        after = text[end:]
        other = unit is None and (
            is_word
            or _NO_LENGTH.match(after) is not None
            or (max(values, default=0) <= 20 and _COUNTED.match(after) is not None)
        )
        clear = unit is not None or (
            not other and bool(_TO.search(text[:start]) or not re.search(r"\w", after))
        )
        result.extend(Mention(value, unit, other, clear, start) for value in reversed(values))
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


_ANY_UNIT = re.sub(r"\?P<\w+>", "?:", _UNIT.pattern)
_AREA = re.compile(
    rf"(?<![\w.,/])(\d+(?:[.,]\d+)?)\s*(?P<one>{_ANY_UNIT})?\s*(?:x|×|\*|by|mal|auf|על)\s*"
    rf"(\d+(?:[.,]\d+)?)(?![\d.,]*\d)\s*(?P<two>{_ANY_UNIT})?(?!\s*(?:x|×|\*|by|mal|auf|על)\s*\d)",
    re.IGNORECASE,
)


def area(text: str) -> tuple[float, float] | None:
    """Length and width in mm from "12 x 9 cm" or "3 by 2 inches", when there is one such pair."""
    found = list(_AREA.finditer(text))
    if len(found) != 1:
        return None
    match = found[0]
    units = [_UNIT.fullmatch(u) if u else None for u in (match["one"], match["two"])]
    mm = [MM_PER[unit.lastgroup or "mm"] if unit else 0.0 for unit in units]
    one, two = (mm[0] or mm[1] or 1.0), (mm[1] or mm[0] or 1.0)
    numbers = [float(match[i].replace(",", ".")) for i in (1, 3)]
    return round(numbers[0] * one, 4), round(numbers[1] * two, 4)


def count_before(text: str, things: str) -> int | None:
    """How many of these things the text names: "4 screws", "vier Schrauben"."""
    pattern = rf"(?<![\w.,])(?=(\d{{1,2}}|[^\W\d_]+)\s+(?:{things}))"
    for match in re.finditer(pattern, text, re.IGNORECASE):
        word = match.group(1).casefold()
        value = float(word) if word.isdigit() else _WORD_VALUES.get(word.lstrip("וב"))
        if value and 1 <= value <= 20 and value == int(value):
            both = _EACH_SIDE.search(text[match.end() : match.end() + 60])
            return int(value) * (2 if both else 1)
    return None


SCREWS = r"(?:\w+ )?(?:screws?|bolts?|schrauben?)\b|ברגים|בורג"
_EACH_SIDE = re.compile(
    r"^[^.;,]*\b(?:(?:each|both|either) (?:sides?|ends?)|(?:jeder|beiden) seiten?)"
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
    if re.fullmatch(r"\d+(?:[.,]\d+)?", text):
        return float(text.replace(",", "."))
    if "/" in text:
        *whole, fraction = re.split(r"[ -]", text)
        top, bottom = (int(part) for part in fraction.split("/"))
        return sum(map(int, whole)) + top / bottom if bottom else None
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
        after = text[match.end() :]
        value = float(match["plain"].replace(",", ".")) if match["plain"] else 0.0
        is_count = value == int(value) and 1 <= value <= 50 and not _UNIT.match(after.lstrip())
        if is_count and not _NO_LENGTH.match(after) and _COUNTED.match(after):
            return int(value)
    for match in _WORD.finditer(text.casefold()):
        value = _WORD_VALUES.get(match.group(), _WORD_VALUES.get(match.group().lstrip("ובהלכ")))
        after = text[match.end() :]
        if value and value >= 2 and not _NO_LENGTH.match(after) and not _THREAD.match(after):
            return int(value)
    return None


def lengths_mm(text: str) -> set[float]:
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
    return result


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= max(0.051, abs(b) * 0.004)


def said_length(value_mm: float, text: str) -> bool:
    return any(_close(value_mm, length) for length in lengths_mm(text))


def said_number(value: float, text: str) -> bool:
    return any(abs(value - mention.value) < 1e-6 for mention in mentions(text))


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
