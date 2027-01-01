"""Finds the entry for an English text and writes it in another language."""

from __future__ import annotations

import re
from collections.abc import Iterable
from functools import cache, lru_cache

from part_whisper.i18n.catalog import (
    ALONE,
    AMOUNT,
    LABEL,
    NUMBER,
    Entry,
    Hole,
    Language,
    catalog,
)

PIECE = "piece"
"""Words for the pieces of a part. They are labels too: "Arm thickness" """
LONGEST = 6000
"""Characters. Longer texts are not ours, and searching them would take long."""
_LTR, _AUTO, _END = "\u2066", "\u2068", "\u2069"
_MARKS = re.compile(r"[\u202a-\u202e\u2066-\u2069]")
_RIGHT_TO_LEFT = re.compile(r"[\u0590-\u08ff]")
_GAP = re.compile(
    r"(?<=\d) (?=(?:[cm]?m|k?g|k?N|N?m|[MG]Pa|°C|%|\$|in|Zoll|אינץ׳)(?![^\W_]))"
    r"|(?<=\d) (?=x \d)|(?<=\d x) (?=\d)"
)
_BETWEEN = re.compile(r"(?<=[.!?”])[ ]+(?=[^a-z])")
_UNDER = {"de": "unter ", "he": "פחות מ־"}
_WORDS = {
    "de": {"newtons": "Newton", "newton": "Newton", "degrees": "Grad", "in": "Zoll"},
    "he": {"newtons": "ניוטון", "newton": "ניוטון", "degrees": "מעלות", "in": "אינץ׳"},
}


def translate(text: str, language: Language) -> str:
    """The text in this language. What is not in the catalog stays as it is, because a user or an
    AI wrote it."""
    return _translate(text, language)[0]


def gaps(text: str, language: Language = "de") -> tuple[str, ...]:
    """The pieces of a text that the catalog does not know. For tests."""
    return _translate(text, language)[1]


@lru_cache(maxsize=8192)
def _translate(text: str, language: Language) -> tuple[str, tuple[str, ...]]:
    if language == "en" or not re.search(r"[^\W\d_]", text) or len(text) > LONGEST:
        return text, ()
    missing: list[str] = []
    done = "\n".join(_line(line, language, missing) for line in text.split("\n"))
    nothing_known = _letters("".join(missing)) == _letters(text)
    return (text if nothing_known else _together(done)), tuple(missing)


def _letters(text: str) -> str:
    return re.sub(r"[\s.]", "", text)


def _together(text: str) -> str:
    """A number stays on one line with its unit. Apart, they are hard to read from right to left.
    The font has no hyphen that stays on the line, so a joiner (U+2060) stands behind it."""
    return _GAP.sub("\u00a0", text).replace("-Fache", "-\u2060Fache")


def _line(text: str, language: Language, missing: list[str]) -> str:
    plain = text.strip()
    if not plain:
        return text
    gaps_whole: list[str] = []
    whole = _whole(plain, language, gaps_whole)
    if whole is not None and not gaps_whole:
        return whole
    gaps_split: list[str] = []
    split = _sentences(plain, language, gaps_split)
    if whole is not None and sum(map(len, gaps_whole)) <= sum(map(len, gaps_split)):
        missing += gaps_whole
        return whole
    missing += gaps_split
    return split


def _sentences(text: str, language: Language, missing: list[str]) -> str:
    """Sentence by sentence, where several sentences can be one entry."""
    pieces = _BETWEEN.split(text)
    if len(pieces) == 1:
        missing.append(text)
        return text
    done: list[str] = []
    start = 0
    while start < len(pieces):
        longest = len(pieces) if start else len(pieces) - 1
        for end in range(longest, start, -1):
            inner: list[str] = []
            found = _whole(" ".join(pieces[start:end]), language, inner)
            if found is not None and (not inner or end == start + 1):
                missing += inner
                done.append(found)
                start = end
                break
        else:
            missing.append(pieces[start])
            done.append(_isolated(pieces[start], language, _AUTO))
            start += 1
    return " ".join(done)


@cache
def _alone() -> tuple[dict[str, Entry], list[Entry]]:
    """Entries that are a text of their own: the fixed ones by their text, and the others."""
    entries = [entry for entry in catalog().entries if entry.group in ALONE]
    return _sorted(entries)


@cache
def _group(name: str) -> tuple[dict[str, Entry], list[Entry]]:
    return _sorted(catalog().groups.get(name, []))


def _sorted(entries: Iterable[Entry]) -> tuple[dict[str, Entry], list[Entry]]:
    fixed: dict[str, Entry] = {}
    moving: list[Entry] = []
    for entry in entries:
        if not entry.kinds and "[" not in entry.english:
            fixed.setdefault(entry.english, entry)
        else:
            moving.append(entry)
    return fixed, sorted(moving, key=lambda entry: (-entry.weight, entry.english))


def _whole(text: str, language: Language, missing: list[str]) -> str | None:
    return _find(text, _alone(), language, "", missing)


def _find(
    text: str,
    entries: tuple[dict[str, Entry], list[Entry]],
    language: Language,
    form: str,
    missing: list[str],
) -> str | None:
    """The entry that knows every word. Otherwise the most exact one that fits."""
    fixed, moving = entries
    if text in fixed:
        return _write(fixed[text], {}, language, form, missing)
    best: tuple[str, list[str]] | None = None
    for entry in moving:
        if not text.startswith(entry.start):
            continue
        match = catalog().pattern(entry).fullmatch(text)
        if match is None:
            continue
        inner: list[str] = []
        done = _write(entry, match.groupdict(), language, form, inner)
        if done is not None and not inner:
            return done
        if done is not None and best is None:
            best = done, inner
    if best is None:
        return None
    missing += best[1]
    return best[0]


def _write(
    entry: Entry, values: dict[str, str], language: Language, form: str, missing: list[str]
) -> str | None:
    parts: list[str] = []
    for part in entry.line(language, form):
        if isinstance(part, str):
            parts.append(part)
            continue
        text = _value(entry.kinds[part.name], values[part.name], part, language, missing)
        if text is None:
            return None
        parts.append(text[:1].upper() + text[1:] if part.capital else text)
    return "".join(parts)


def _value(kind: str, text: str, hole: Hole, language: Language, missing: list[str]) -> str | None:
    match kind:
        case "number":
            return _plural(text, hole.plural, language) if hole.plural else number(text, language)
        case "money":
            return money(text, language)
        case "code":
            return _isolated(text, language, _LTR)
        case "raw":
            return _isolated(text, language, _AUTO)
        case "text":
            inner: list[str] = []
            done = _line(text, language, inner)
            missing += inner
            return _isolated(done, language, _AUTO) if text in inner else done
        case "label":
            return _label(text, language, hole.form, missing)
        case "sizes":
            return _sizes(text, language)
        case _ if kind.endswith("+"):
            return _list(text, kind[:-1], language, missing)
        case _ if kind[-1] in ";~":
            return _items(text, kind, language, missing)
        case _:
            return _find(text, _group(kind), language, hole.form, missing)


def _label(text: str, language: Language, form: str, missing: list[str]) -> str:
    """A label that starts in lower case in the middle of a sentence is found too."""
    for word in dict.fromkeys((text, text[:1].upper() + text[1:], text.lower())):
        for group in (LABEL, PIECE):
            found = _find(word, _group(group), language, form, missing)
            if found is not None:
                return found
    if re.search(r"[^\W\d_]{2}", text):
        missing.append(text)
    return _isolated(text, language, _AUTO)


def _items(text: str, kind: str, language: Language, missing: list[str]) -> str | None:
    """ "a; b; c" """
    done: list[str] = []
    for item in text.split("; "):
        found = _find(item, _group(kind[:-1]), language, "", missing)
        if found is None and kind.endswith(";"):
            return None
        if found is None:
            found = _whole(item, language, missing) or _label(item, language, "", missing)
        done.append(found)
    return "; ".join(done)


_SEPARATOR = re.compile(r",{1,2} and |,{1,2} | and ")


def _list(text: str, group: str, language: Language, missing: list[str]) -> str | None:
    """ "a, b and c", where an item can hold a comma of its own."""
    cuts = [(0, 0, ""), *((m.start(), m.end(), m[0]) for m in _SEPARATOR.finditer(text))]
    ends = [*(start for start, _, _ in cuts[1:]), len(text)]
    hopeless: set[int] = set()

    def read(first: int) -> list[tuple[str, str]] | None:
        if first == len(cuts):
            return []
        if first in hopeless:
            return None
        for last in range(first, len(cuts)):
            inner: list[str] = []
            item = text[cuts[first][1] : ends[last]]
            found = _find(item, _group(group), language, "", inner)
            if found is not None and (rest := read(last + 1)) is not None:
                missing.extend(inner)
                return [(cuts[first][2], found), *rest]
        hopeless.add(first)
        return None

    items = read(0)
    if items is None:
        return None
    done = items[0][1]
    for between, item in items[1:]:
        done += _and(item, language) if "and" in between else f", {item}"
    return done


def _and(item: str, language: Language) -> str:
    if language == "he":
        return f" ו{item}" if _RIGHT_TO_LEFT.match(item) else f" ו־{item}"
    return f" {'und' if language == 'de' else 'and'} {item}"


def _sizes(text: str, language: Language) -> str:
    """ "4, 5 and 6 mm" """
    numbers = re.findall(NUMBER, text)
    unit = re.search(r"[^\d]*$", text)
    shown = [number(value, language) for value in numbers]
    end = unit[0] if unit else ""
    if language == "he":
        return _isolated(", ".join(shown) + end, language, _LTR)
    return ", ".join(shown[:-1]) + (_and(shown[-1], language) if shown[:-1] else shown[0]) + end


def _plural(text: str, forms: tuple[str, ...], language: Language) -> str:
    value = text.replace(",", "")
    if value == "1":
        form = forms[0]
    elif value == "2" and len(forms) == 3:
        form = forms[1]
    else:
        form = forms[-1]
    return form.replace("#", number(text, language))


def number(text: str, language: Language) -> str:
    """A number, a size or "60 x 50 x 60 mm" the way this language writes it."""
    if language == "en" or not re.fullmatch(AMOUNT, text):
        return text
    before = ""
    if text.startswith("under "):
        before, text = _UNDER[language], text[6:]
    if language == "de":
        swap = str.maketrans(",.", ".,")
        text = re.sub(NUMBER, lambda match: match[0].translate(swap), text)
        text = re.sub(r"(?<=\d)%$", " %", text)
    after = ""
    unit = re.search(r" ?([a-z]+)$", text)
    if unit and unit[1] in _WORDS[language]:
        text, after = text[: unit.start()], f" {_WORDS[language][unit[1]]}"
    # Digits alone keep their order in Hebrew. A sign, a unit or an "x" would change places.
    whole = re.fullmatch(r"[\d.,]+", text) is not None
    return before + (text if whole else _isolated(text, language, _LTR)) + after


def money(text: str, language: Language) -> str:
    if language == "de":
        return f"{text[1:].translate(str.maketrans(',.', '.,'))} $"
    return _isolated(text, language, _LTR)


def _isolated(text: str, language: Language, mark: str) -> str:
    """Keeps the direction of a piece apart from the text around it, whatever marks it holds."""
    if language == "he" or (mark == _AUTO and _RIGHT_TO_LEFT.search(text)):
        return f"{mark}{_MARKS.sub('', text)}{_END}"
    return text
