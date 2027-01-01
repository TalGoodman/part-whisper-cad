"""Lengths as text for the user.

Owner: geometry.
"""

from __future__ import annotations

from collections.abc import Sequence

MM_PER_INCH = 25.4


def length_text(value: float, unit: str = "mm") -> str:
    """ "4.5 mm", or "0.177 in" when the user works in inches."""
    if unit == "in":
        return f"{_short(value / MM_PER_INCH, 3)} in"
    return f"{_short(value, 2)} mm"


def _short(value: float, digits: int) -> str:
    text = f"{value:.{digits}f}"
    text = text.rstrip("0").rstrip(".") if "." in text else text
    return "0" if text in {"", "-0"} else text


def angle_text(value: float) -> str:
    return f"{_short(value, 1)}°"


def count_text(value: float) -> str:
    return _short(value, 2)


def size_text(size: Sequence[float], unit: str = "mm") -> str:
    """ "60 x 50 x 60 mm" """
    parts = [length_text(value, unit).split(" ")[0] for value in size]
    return f"{' x '.join(parts)} {unit}"
