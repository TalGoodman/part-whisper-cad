"""Lengths as text for the user.

Owner: geometry.
"""

from __future__ import annotations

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
