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

LONGEST = 6000
"""Characters. Longer texts are not ours, and searching them would take long."""
_LTR, _AUTO, _END = "\u2066", "\u2068", "\u2069"
_RIGHT_TO_LEFT = re.compile(r"[\u0590-\u08ff]")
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
    return (text if text in missing else done), tuple(missing)


def _line(text: str, language: Language, missing: list[str]) -> str:
    plain = text.strip()
    if not plain:
        return text
    if (whole := _whole(plain, language, missing)) is not None:
        return whole
    pieces = _BETWEEN.split(plain)
    if len(pieces) == 1:
        missing.append(plain)
        return plain
    done: list[str] = []
    start = 0
    while start < len(pieces):
        for end in range(len(pieces), start, -1):
            part = " ".join(pieces[start:end])
            if (found := _whole(part, language, missing)) is not None:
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
    fixed, moving = entries
    if text in fixed:
        return _write(fixed[text], {}, language, form, missing)
    for entry in moving:
        if text.startswith(entry.start):
            match = catalog().pattern(entry).fullmatch(text)
            if match:
                inner: list[str] = []
                done = _write(entry, match.groupdict(), language, form, inner)
                if done is not None:
                    missing += inner
                    return done
    return None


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


def _value(
    kind: str, text: str, hole: Hole, language: Language, missing: list[str]
) -> str | None:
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
        case "list":
            return _list(text, language, missing)
        case _:
            return _find(text, _group(kind), language, hole.form, missing)


def _label(text: str, language: Language, form: str, missing: list[str]) -> str:
    """A label that starts in lower case in the middle of a sentence is found too."""
    for word in dict.fromkeys((text, text[:1].upper() + text[1:])):
        found = _find(word, _group(LABEL), language, form, missing)
        if found is not None:
            return found
    if re.search(r"[^\W\d_]{2}", text):
        missing.append(text)
    return _isolated(text, language, _AUTO)


def _list(text: str, language: Language, missing: list[str]) -> str:
    items = re.split(r", and |, | and ", text)
    done = [_label(item, language, "", missing) for item in items]
    return join(done, language)


def join(items: list[str], language: Language) -> str:
    """ "a, b and c" """
    if len(items) < 2:
        return "".join(items)
    last = items[-1]
    if language == "he":
        hebrew = _RIGHT_TO_LEFT.match(last)
        return ", ".join(items[:-1]) + (" ו" if hebrew else " ו־") + last
    return ", ".join(items[:-1]) + (" und " if language == "de" else " and ") + last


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
    """Keeps the direction of a piece apart from the text around it."""
    if language == "he" or (mark == _AUTO and _RIGHT_TO_LEFT.search(text)):
        return f"{mark}{text}{_END}"
    return text
