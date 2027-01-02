"""Reads the catalog of texts: what an English text looks like, and how it reads elsewhere.

An entry is one line per language:

    en: The thinnest wall is {wall}. At least {least} is wanted.
    de: Die dünnste Wand misst {wall}. Gewünscht sind mindestens {least}.
    he: ...

- `{wall}` is a number with or without a unit, also `60 x 50 x 60 mm`.
- `{name:label}` is the label of a slider, the name of a part and the like. It is translated when
  the catalog knows it, and stays as it is when not.
- `{file:raw}` stays as it is. `{size:code}` does too and runs from left to right, such as `M4`.
  `{reason:text}` is a whole text of its own.
- `{wide:sizes}` is "4, 5 and 6 mm", and `{price:money}` is "$0.06".
- `{where:place}` is one of the entries below the heading `[place]`. `{parts:body+}` is a list of
  them, such as "a, b and c". `{what:change;}` is the same with ";" between the items, and with
  `{what:wish~}` an unknown item stays as it is.
- `[is|are]` in the English line stands for one of these words, and `[s|]` for an optional letter.
- `{count#eine Schraube|# Schrauben}` picks by number: German has two forms, Hebrew has three (one,
  two, more). `#` is the number.
- `{where.dat}` takes the line `de.dat:` of the entry instead of `de:`.
- `{^where}` starts with a capital letter.
- A line that starts with spaces goes on with the line above. `#` at the start is a comment.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import cache
from importlib.resources import files
from typing import Literal, get_args

Language = Literal["en", "de", "he"]
LANGUAGES: tuple[Language, ...] = get_args(Language)
TRANSLATED: tuple[Language, ...] = tuple(name for name in LANGUAGES if name != "en")
SENTENCE, LABEL = "sentence", "label"
Scope = Literal["all", "recipe", "result"]
_RECIPE, _RESULT = {LABEL, "about", "assumption"}, {SENTENCE, "direction", "headline"}
SCOPES: dict[Scope, set[str]] = {
    "all": _RECIPE | _RESULT,
    "recipe": _RECIPE,
    "result": _RESULT,
}
"""Groups whose entries are also shown on their own, not only inside another text. A recipe can come
from a file, so its texts are kept apart from what only PartWhisper says."""
PLURAL_FORMS: dict[Language, int] = {"en": 2, "de": 2, "he": 3}

NUMBER = r"[-−]?\d+(?:,\d{3})*(?:\.\d+)?(?:e[-+]?\d+)?"
UNIT = (
    r"(?: ?(?:mm²|mm³|mm|cm|m|kg|g|lbs?|oz|MPa|kN|N|°C|°|%|newtons?|degrees)(?![\w²³])"
    r"| in(?= (?:wide|high|radius|thick|long|instead|in |lies|apart|deep|to |and |from |at |too "
    r"|is |fits|does |away)"
    r"|[.,;:)”]|$))"
)
AMOUNT = rf"(?:under )?{NUMBER}(?: x {NUMBER})*{UNIT}?"
_KINDS = {
    "number": AMOUNT,
    "label": r"(?:(?![.!?] )[^“”\n]){1,120}?",
    "raw": r".+?",
    "code": r"\S+?",
    "text": r".+?",
    "sizes": rf"{NUMBER}(?:(?:, | and ){NUMBER})*{UNIT}",
    "money": r"\$\d[\d,]*(?:\.\d+)?",
}
_PLACEHOLDER = re.compile(r"\{(\w+)(?::(\w+[+;~]?))?\}")
_TARGET = re.compile(r"\{(\^?)(\w+)(?:\.(\w+))?(?:#([^{}]*))?\}")
_EITHER = re.compile(r"\[([^\[\]]*\|[^\[\]]*)\]")


def fixed_words(english: str) -> tuple[str, tuple[str, ...], str]:
    """What stands between the placeholders: at the start, inside and at the end."""
    parts = without_holes(english).split("\0")
    inside = sorted({part for part in parts[1:-1] if part}, key=len, reverse=True)
    return parts[0], tuple(inside), parts[-1]


def without_holes(english: str) -> str:
    """With one sign for every placeholder"""
    return _EITHER.sub("\0", _PLACEHOLDER.sub("\0", english))


class CatalogError(ValueError):
    """The catalog itself is wrong. This never depends on the text that is translated."""


@dataclass(frozen=True, slots=True)
class Hole:
    """A placeholder in a translation."""

    name: str
    form: str = ""
    plural: tuple[str, ...] = ()
    capital: bool = False


@dataclass(slots=True)
class Entry:
    group: str
    english: str
    lines: dict[str, tuple[str | Hole, ...]] = field(default_factory=dict)
    """Translations by language, or by language and form, such as "de.dat" """
    kinds: dict[str, str] = field(default_factory=dict)
    place: str = ""

    @property
    def weight(self) -> int:
        """How many letters are fixed. The most exact entry wins."""
        return len(_EITHER.sub("", _PLACEHOLDER.sub("", self.english)))

    def line(self, language: Language, form: str = "") -> tuple[str | Hole, ...]:
        return self.lines.get(f"{language}.{form}") or self.lines[language]


@dataclass(slots=True)
class Catalog:
    groups: dict[str, list[Entry]]
    _patterns: dict[int, re.Pattern[str]] = field(default_factory=dict)

    @property
    def entries(self) -> list[Entry]:
        return [entry for group in self.groups.values() for entry in group]

    def pattern(self, entry: Entry) -> re.Pattern[str]:
        key = id(entry)
        if key not in self._patterns:
            self._patterns[key] = re.compile(self._source(entry, named=True), re.DOTALL)
        return self._patterns[key]

    def _source(self, entry: Entry, named: bool) -> str:
        parts: list[str] = []
        end = 0
        text = entry.english
        for match in re.finditer(rf"{_PLACEHOLDER.pattern}|{_EITHER.pattern}", text):
            parts.append(re.escape(text[end : match.start()]))
            end = match.end()
            if match[1]:
                inner = self._kind(entry.kinds[match[1]])
                parts.append(f"(?P<{match[1]}>{inner})" if named else f"(?:{inner})")
            else:
                parts.append(f"(?:{'|'.join(re.escape(word) for word in match[3].split('|'))})")
        return "".join([*parts, re.escape(text[end:])])

    def _kind(self, kind: str) -> str:
        if kind[-1] in "+;~":
            return r".+?"  # the engine reads the items one by one
        if kind in _KINDS:
            return _KINDS[kind]
        members = sorted(self.groups[kind], key=lambda entry: -entry.weight)
        return "|".join(self._source(member, named=False) for member in members)


def _target(line: str, language: Language, where: str) -> tuple[str | Hole, ...]:
    parts: list[str | Hole] = []
    end = 0
    for match in _TARGET.finditer(line):
        if match.start() > end:
            parts.append(line[end : match.start()])
        end = match.end()
        plural = tuple(match[4].split("|")) if match[4] is not None else ()
        if plural and len(plural) != PLURAL_FORMS[language]:
            raise CatalogError(f"{where}: {language} needs {PLURAL_FORMS[language]} forms")
        parts.append(Hole(match[2], match[3] or "", plural, bool(match[1])))
    if end < len(line):
        parts.append(line[end:])
    if any(isinstance(part, str) and re.search(r"[{}]", part) for part in parts):
        raise CatalogError(f"{where}: a bracket is left over in {line!r}")
    return tuple(parts)


_LINE = re.compile(r"(en|[a-z]{2}(?:\.[a-z]+)?): ?(.*)")


def parse(text: str, name: str, groups: dict[str, list[Entry]]) -> None:
    """Adds the entries of one file to the groups."""
    group, lines = SENTENCE, dict[str, str]()
    started = last = ""

    def finish() -> None:
        if not lines:
            return
        english = lines.pop("en", None)
        if english is None:
            raise CatalogError(f"{started}: the English line is missing")
        kinds = {
            match[1]: match[2] or "number" for match in _PLACEHOLDER.finditer(english) if match[1]
        }
        entry = Entry(group, english, kinds=kinds, place=started)
        for language, line in lines.items():
            base: Language | None = next(
                (name for name in TRANSLATED if name == language[:2]), None
            )
            if base is None:
                raise CatalogError(f"{started}: {language} is not a language of PartWhisper")
            entry.lines[language] = _target(line, base, started)
        groups.setdefault(group, []).append(entry)
        lines.clear()

    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.rstrip()
        if line.startswith("#"):
            continue
        if not line:
            finish()
        elif line.startswith("  ") and last in lines:
            lines[last] += " " + line.strip()
        elif heading := re.fullmatch(r"\[([a-z_]+)\]", line):
            finish()
            group = heading[1]
            groups.setdefault(group, [])
        elif found := _LINE.fullmatch(line):
            if found[1] == "en":
                finish()
            if not lines:
                started = f"{name}:{number}"
            last = found[1]
            if last in lines:
                raise CatalogError(f"{name}:{number}: {last} is there twice")
            lines[last] = found[2]
        else:
            raise CatalogError(f"{name}:{number}: this line can't be read")
    finish()


def check(groups: dict[str, list[Entry]]) -> None:
    for entries in groups.values():
        for entry in entries:
            for kind in entry.kinds.values():
                if kind not in _KINDS and kind.rstrip("+;~") not in groups:
                    raise CatalogError(f"{entry.place}: there is no group [{kind}]")
            for language in TRANSLATED:
                if language not in entry.lines:
                    raise CatalogError(f"{entry.place}: {language} is missing")
            for language, line in entry.lines.items():
                used = {part.name for part in line if isinstance(part, Hole)}
                if used != set(entry.kinds):
                    wrong = ", ".join(sorted(used ^ set(entry.kinds)))
                    raise CatalogError(f"{entry.place}: {language} differs in {wrong}")


@cache
def catalog() -> Catalog:
    groups: dict[str, list[Entry]] = {}
    folder = files("part_whisper.i18n") / "texts"
    for file in sorted(folder.iterdir(), key=lambda file: file.name):
        if file.name.endswith(".txt"):
            parse(file.read_text(encoding="utf-8"), file.name, groups)
    check(groups)
    return Catalog(groups)
