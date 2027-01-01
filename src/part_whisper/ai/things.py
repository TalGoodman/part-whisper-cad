"""Usual sizes of common things, for texts that name the thing but no size."""

from __future__ import annotations

import re

_THINGS: list[tuple[str, str, dict[str, float]]] = [
    (r"\baaa\b", "An AAA battery", {"thickness": 10.5, "length": 44.5}),
    (r"\baa\b|mignon", "An AA battery", {"thickness": 14.5, "length": 50.5}),
    (r"tea ?light|teelicht|נרונ", "A tea light", {"diameter": 39}),
    (r"\beggs?\b|\beier|\bei\b|ביצה|ביצים", "A hen's egg", {"diameter": 45}),
    (r"broom|besen|מטאטא|\bmop\b", "A broomstick", {"diameter": 24}),
    (r"tooth ?brush|zahnbürste|מברש[תו]ת? שיניים", "A toothbrush", {"thickness": 14}),
    (r"\bpencils?\b|bleistift|עיפרון|עפרונות", "A pencil", {"thickness": 8}),
    (r"wine bottle|weinflasche|בקבוק יין", "A wine bottle", {"diameter": 76}),
    (r"\bcans?\b|getränkedose|פחית", "A drink can", {"diameter": 66}),
]  # fmt: skip
"""Usual sizes of things, for texts without any size. They are shown as assumed."""


def known_thing(text: str) -> tuple[str, dict[str, float]] | None:
    found = [(n, sizes) for words, n, sizes in _THINGS if re.search(words, text, re.IGNORECASE)]
    return found[0] if len(found) == 1 else None


def about_thing(text: str) -> str:
    """ "An AA battery is usually about 14.5 mm in thickness and 50.5 mm in length." """
    known = known_thing(text)
    if known is None:
        return ""
    sizes = " and ".join(f"{mm:g} mm in {name}" for name, mm in known[1].items())
    return f"{known[0]} is usually about {sizes}."
