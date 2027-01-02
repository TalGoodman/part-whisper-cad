"""Finds the entry for an English text and writes it in another language."""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from functools import cache, lru_cache

from part_whisper.i18n.catalog import (
    AMOUNT,
    LABEL,
    NUMBER,
    SCOPES,
    Entry,
    Hole,
    Language,
    Scope,
    catalog,
    fixed_words,
    without_holes,
)

PIECE = "piece"
"""Words for the pieces of a part. They are labels too: "Arm thickness" """
LONGEST = 3000
"""Characters. Longer texts are not ours, and searching them would take long."""
BUDGET = 40_000
"""What the search for one text may cost, about one for each letter that is compared. Our own texts
need up to 6,000. Somebody can also send a text that is built to keep the search busy. It then stays
English after about 0.03 s."""
BUDGET_TOGETHER = 40 * BUDGET
"""The same for all texts of one request or of one report"""
MOST_ITEMS = 100
"""More items than any list of ours has"""
TEXT_IN_TEXT = 2
"""How deep a whole text may stand inside another one: "This failed: {why:text}" """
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


@dataclass(frozen=True, slots=True)
class _Found:
    text: str
    missing: tuple[str, ...] = ()
    """The pieces that the catalog does not know"""
    cost: int = 0


def translate(text: str, language: Language) -> str:
    """The text in this language. What is not in the catalog stays as it is, because a user or an
    AI wrote it."""
    return _translate(text, language).text


def gaps(text: str, language: Language = "de") -> tuple[str, ...]:
    """The pieces of a text that the catalog does not know. For tests."""
    return _translate(text, language).missing


def is_ours(text: str, scope: Scope) -> bool:
    """Whether the entries of this scope know every word of a text."""
    found = _translate(text, "de", scope)
    return found.cost > 0 and not found.missing


class Translator:
    """Writes all texts of one request or one report. They share one budget, so that many costly
    texts can't keep the program busy either. When it is used up, the rest stays English."""

    def __init__(self, language: Language) -> None:
        self.language: Language = language
        self._left = BUDGET_TOGETHER

    def __call__(self, text: str, scope: Scope = "all") -> str:
        """Somebody else may have written a text of a recipe. With the scope "recipe" it is never
        translated with the words for a result of ours."""
        if self._left <= 0:
            return text
        found = _translate(text, self.language, scope)
        self._left -= found.cost
        return found.text


class _TooMuch(Exception):
    """The budget for this text is used up."""


@lru_cache(maxsize=8192)
def _translate(text: str, language: Language, scope: Scope = "all") -> _Found:
    if language == "en" or len(text) > LONGEST or not re.search(r"[^\W\d_]", text):
        return _Found(text)
    search = _Search(language, _alone(scope))
    missing: list[str] = []
    try:
        done = "\n".join(search.line(line, missing) for line in text.split("\n"))
    except _TooMuch:
        return _Found(text, (text,), BUDGET)
    nothing_known = _letters("".join(missing)) == _letters(text)
    shown = text if nothing_known else _together(done)
    return _Found(shown, tuple(missing), BUDGET - search.left)


def _letters(text: str) -> str:
    return re.sub(r"[\s.]", "", text)


def _together(text: str) -> str:
    """A number stays on one line with its unit. Apart, they are hard to read from right to left.
    The font has no hyphen that stays on the line, so a joiner (U+2060) stands behind it."""
    return _GAP.sub("\u00a0", text).replace("-Fache", "-\u2060Fache")


class _Entries:
    """The entries of some groups: the fixed ones by their text, and the others sorted so that few
    of them have to be compared with a text."""

    def __init__(self, entries: Iterable[Entry]) -> None:
        self.fixed: dict[str, Entry] = {}
        moving: list[Entry] = []
        for entry in entries:
            if not entry.kinds and "[" not in entry.english:
                self.fixed.setdefault(entry.english, entry)
            else:
                moving.append(entry)
        moving.sort(key=lambda entry: (-entry.weight, entry.english))
        words = [(entry, *fixed_words(entry.english)) for entry in moving]
        self._short = [found for found in words if len(found[1]) < 3]
        self._by_start = {
            start: [found for found in words if start.startswith(found[1][:3])]
            for start in {found[1][:3] for found in words if len(found[1]) >= 3}
        }

    def near(self, text: str) -> Iterator[Entry]:
        """Those whose fixed words all stand in the text, the most exact one first."""
        for entry, start, inside, end in self._by_start.get(text[:3], self._short):
            if text.startswith(start) and text.endswith(end) and all(w in text for w in inside):
                yield entry


@cache
def _alone(scope: Scope) -> _Entries:
    """Entries that are a text of their own"""
    return _Entries(entry for entry in catalog().entries if entry.group in SCOPES[scope])


@cache
def _group(name: str) -> _Entries:
    return _Entries(catalog().groups.get(name, []))


@cache
def _most_sentences() -> int:
    """No entry has more sentences than this, so no more have to be read together. The last one can
    hold a whole text of its own, which makes one more."""
    entries = (entry for entry in catalog().entries if entry.group in SCOPES["all"])
    return 1 + max(len(_BETWEEN.split(without_holes(entry.english))) for entry in entries)


@dataclass(slots=True)
class _Search:
    """The way to the translation of one text"""

    language: Language
    alone: _Entries
    left: int = BUDGET
    depth: int = 0
    """How many whole texts stand around this one"""
    known: dict[tuple[int, str, str, int], tuple[str, list[str]] | None] = field(
        default_factory=dict[tuple[int, str, str, int], "tuple[str, list[str]] | None"]
    )
    """What was already found in this text. A piece of it is often asked for again."""

    def spend(self, cost: int) -> None:
        self.left -= cost
        if self.left < 0:
            raise _TooMuch

    def line(self, text: str, missing: list[str]) -> str:
        plain = text.strip()
        if not plain:
            return text
        gaps_whole: list[str] = []
        whole = self.find(plain, self.alone, "", gaps_whole)
        if whole is not None and not gaps_whole:
            return whole
        gaps_split: list[str] = []
        split = self.sentences(plain, gaps_split)
        if whole is not None and sum(map(len, gaps_whole)) <= sum(map(len, gaps_split)):
            missing += gaps_whole
            return whole
        missing += gaps_split
        return split

    def sentences(self, text: str, missing: list[str]) -> str:
        """Sentence by sentence, where several sentences can be one entry."""
        pieces = _BETWEEN.split(text)
        if len(pieces) == 1:
            missing.append(text)
            return text
        done: list[str] = []
        start = 0
        while start < len(pieces):
            longest = len(pieces) if start else len(pieces) - 1
            for end in range(min(longest, start + _most_sentences()), start, -1):
                inner: list[str] = []
                found = self.find(" ".join(pieces[start:end]), self.alone, "", inner)
                if found is not None and (not inner or end == start + 1):
                    missing += inner
                    done.append(found)
                    start = end
                    break
            else:
                missing.append(pieces[start])
                done.append(_isolated(pieces[start], self.language, _AUTO))
                start += 1
        return " ".join(done)

    def find(self, text: str, entries: _Entries, form: str, missing: list[str]) -> str | None:
        """The entry that knows every word. Otherwise the most exact one that fits."""
        key = (id(entries), text, form, self.depth)
        if key not in self.known:
            self.known[key] = self._find(text, entries, form)
        found = self.known[key]
        if found is None:
            return None
        missing += found[1]
        return found[0]

    def _find(self, text: str, entries: _Entries, form: str) -> tuple[str, list[str]] | None:
        self.spend(10)
        if text in entries.fixed:
            return "".join(map(str, entries.fixed[text].line(self.language, form))), []
        best: tuple[str, list[str]] | None = None
        for entry in entries.near(text):
            self.spend(10 + len(text))
            match = catalog().pattern(entry).fullmatch(text)
            if match is None:
                continue
            inner: list[str] = []
            done = self.write(entry, match.groupdict(), form, inner)
            if done is not None and not inner:
                return done, inner
            if done is not None and best is None:
                best = done, inner
        return best

    def write(
        self, entry: Entry, values: dict[str, str], form: str, missing: list[str]
    ) -> str | None:
        parts: list[str] = []
        for part in entry.line(self.language, form):
            if isinstance(part, str):
                parts.append(part)
                continue
            text = self.value(entry.kinds[part.name], values[part.name], part, missing)
            if text is None:
                return None
            parts.append(text[:1].upper() + text[1:] if part.capital else text)
        return "".join(parts)

    def value(self, kind: str, text: str, hole: Hole, missing: list[str]) -> str | None:
        language = self.language
        match kind:
            case "number":
                plural = hole.plural
                return _plural(text, plural, language) if plural else number(text, language)
            case "money":
                return money(text, language)
            case "code":
                return _isolated(text, language, _LTR)
            case "raw":
                return _isolated(text, language, _AUTO)
            case "text":
                return self.inner_text(text, missing)
            case "label":
                return self.label(text, hole.form, missing)
            case "sizes":
                return _sizes(text, language)
            case _ if kind.endswith("+"):
                return self.list_of(text, kind[:-1], missing)
            case _ if kind[-1] in ";~":
                return self.items(text, kind, missing)
            case _:
                return self.find(text, _group(kind), hole.form, missing)

    def inner_text(self, text: str, missing: list[str]) -> str | None:
        if self.depth == TEXT_IN_TEXT:
            return None
        inner: list[str] = []
        self.depth += 1
        try:
            done = self.line(text, inner)
        finally:
            self.depth -= 1
        missing += inner
        return _isolated(done, self.language, _AUTO) if text in inner else done

    def label(self, text: str, form: str, missing: list[str]) -> str:
        """A label that starts in lower case in the middle of a sentence is found too."""
        for word in dict.fromkeys((text, text[:1].upper() + text[1:], text.lower())):
            for group in (LABEL, PIECE):
                found = self.find(word, _group(group), form, missing)
                if found is not None:
                    return found
        if re.search(r"[^\W\d_]{2}", text):
            missing.append(text)
        return _isolated(text, self.language, _AUTO)

    def items(self, text: str, kind: str, missing: list[str]) -> str | None:
        """ "a; b; c" """
        done: list[str] = []
        for item in text.split("; "):
            found = self.find(item, _group(kind[:-1]), "", missing)
            if found is None and kind.endswith(";"):
                return None
            if found is None:
                found = self.find(item, self.alone, "", missing) or self.label(item, "", missing)
            done.append(found)
        return "; ".join(done)

    def list_of(self, text: str, group: str, missing: list[str]) -> str | None:
        """ "a, b and c", where an item can hold a comma of its own."""
        cuts = [(0, 0, ""), *((m.start(), m.end(), m[0]) for m in _SEPARATOR.finditer(text))]
        if len(cuts) > MOST_ITEMS:
            return None
        ends = [*(start for start, _, _ in cuts[1:]), len(text)]
        hopeless: set[int] = set()

        def read(first: int) -> list[tuple[str, str]] | None:
            if first == len(cuts):
                return []
            if first in hopeless:
                return None
            for last in range(first, len(cuts)):
                inner: list[str] = []
                found = self.find(text[cuts[first][1] : ends[last]], _group(group), "", inner)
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
            done += _and(item, self.language) if "and" in between else f", {item}"
        return done


_SEPARATOR = re.compile(r",{1,2} and |,{1,2} | and ")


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
