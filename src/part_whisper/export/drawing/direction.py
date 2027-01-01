"""Puts letters into the order in which they stand on paper, from left to right.

Hebrew is read from right to left, but numbers and Latin letters inside it are not. The rules are
those of the Unicode standard (annex 9, version 16), without the invisible signs that change the
direction by hand: `one_line` takes them out of every text, because they can be used for tricks.

Owner: geometry.
"""

from __future__ import annotations

from itertools import groupby
from unicodedata import bidirectional

_PAIRS = {"(": ")", "[": "]", "{": "}"}
_TURNED = str.maketrans("()[]{}<>«»‹›", ")(][}{><»«›‹")
_NEUTRAL = {"ON", "WS"}


def from_the_right(text: str) -> bool:
    """Is this text read from right to left? Its first letter decides."""
    return next((kind == "R" for kind in map(bidirectional, text) if kind in {"L", "R"}), False)


def as_drawn(text: str, right: bool | None = None) -> str:
    """The letters from left to right. `right`: the whole text is read from right to left."""
    base = int(from_the_right(text) if right is None else right)
    if not text or (not base and all(bidirectional(letter) != "R" for letter in text)):
        return text
    levels = _levels(text, base)
    letters = [
        letter.translate(_TURNED) if level % 2 else letter
        for letter, level in zip(text, levels, strict=True)
    ]
    order = list(range(len(text)))
    for lowest in range(max(levels), 0, -1):
        turned: list[int] = []
        for inside, group in groupby(order, key=lambda place: levels[place] >= lowest):
            places = list(group)
            turned += places[::-1] if inside else places
        order = turned
    return "".join(letters[place] for place in order)


def _levels(text: str, base: int) -> list[int]:
    """0 and 2 are read from the left, 1 from the right. A number inside Hebrew has level 2."""
    outside = "R" if base else "L"
    kinds = _with_numbers([bidirectional(letter) for letter in text], outside)
    _brackets(text, kinds, outside)
    place = 0
    for neutral, group in groupby(list(kinds), key=lambda kind: kind in _NEUTRAL):
        end = place + len(list(group))
        if neutral:  # between two equal directions it goes with them
            before = _side(kinds[place - 1]) if place else outside
            after = _side(kinds[end]) if end < len(kinds) else outside
            kinds[place:end] = [before if before == after else outside] * (end - place)
        place = end
    if base:
        return [1 if kind == "R" else 2 for kind in kinds]
    return [{"L": 0, "R": 1}.get(kind, 2) for kind in kinds]


def _side(kind: str) -> str:
    """A number counts like Hebrew for what stands beside it."""
    return "L" if kind == "L" else "R"


def _with_numbers(kinds: list[str], outside: str) -> list[str]:
    """Signs that belong to a number, such as the point in 4.5 and the degree sign behind it."""
    for place in range(1, len(kinds) - 1):
        around = kinds[place - 1] == kinds[place + 1] == "EN"
        if around and kinds[place] in {"ES", "CS"}:
            kinds[place] = "EN"
    place = 0
    for kind, group in groupby(list(kinds)):
        end = place + len(list(group))
        beside = (*kinds[max(place - 1, 0) : place], *kinds[end : end + 1])
        if kind == "ET":
            kinds[place:end] = ["EN" if "EN" in beside else "ON"] * (end - place)
        place = end
    strong = outside
    for place, kind in enumerate(kinds):
        if kind in {"L", "R"}:
            strong = kind
        elif kind == "EN":
            kinds[place] = "L" if strong == "L" else "EN"
        elif kind not in _NEUTRAL:
            kinds[place] = "ON"
    return kinds


def _brackets(text: str, kinds: list[str], outside: str) -> None:
    """Both brackets of a pair get the same direction."""
    open_: list[int] = []
    pairs: list[tuple[int, int]] = []
    for place, letter in enumerate(text):
        if letter in _PAIRS:
            open_.append(place)
        elif letter in _PAIRS.values():
            for depth in range(len(open_) - 1, -1, -1):
                if _PAIRS[text[open_[depth]]] == letter:
                    pairs.append((open_[depth], place))
                    del open_[depth:]
                    break
    for start, end in sorted(pairs):
        inside = {_side(kind) for kind in kinds[start + 1 : end] if kind not in _NEUTRAL}
        if not inside:
            continue
        chosen = outside
        if outside not in inside:
            before = [_side(kind) for kind in kinds[:start] if kind not in _NEUTRAL]
            other = "L" if outside == "R" else "R"
            chosen = other if (before or [outside])[-1] == other else outside
        kinds[start] = kinds[end] = chosen
