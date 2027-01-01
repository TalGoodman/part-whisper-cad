"""Sizes as sums of sliders, such as "0.5 * width - wall".

Every position in a part made of pieces is such a sum. So our code can add them up, write them as
short formulas, and the pieces stay together when a slider moves.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class Lin:
    """A number plus multiples of sliders."""

    const: float = 0.0
    terms: tuple[tuple[str, float], ...] = ()

    def __add__(self, other: Lin | float) -> Lin:
        other = lin(other)
        terms = dict(self.terms)
        for name, times in other.terms:
            terms[name] = terms.get(name, 0.0) + times
        kept = tuple((n, t) for n, t in terms.items() if abs(t) > 1e-9)
        return Lin(self.const + other.const, kept)

    def __sub__(self, other: Lin | float) -> Lin:
        return self + lin(other) * -1.0

    def __mul__(self, times: float) -> Lin:
        if abs(times) < 1e-9:
            return Lin()
        return Lin(self.const * times, tuple((n, t * times) for n, t in self.terms))

    def value(self, values: Mapping[str, float]) -> float:
        return self.const + sum(times * values[name] for name, times in self.terms)

    def formula(self) -> float | str:
        """As a recipe writes it. A plain number when there is no slider in it."""
        if not self.terms:
            return round(self.const, 4) + 0.0
        text = ""
        # A formula that begins with a minus is fine, but one with a plus first reads better.
        for name, times in sorted(self.terms, key=lambda term: term[1] < 0):
            size = short(abs(times))
            part = name if size == "1" else f"{size} * {name}"
            sign = "-" if times < 0 else "+"
            text += f" {sign} {part}" if text else f"-{part}" if times < 0 else part
        if abs(self.const) > 1e-6:
            text += f" {'-' if self.const < 0 else '+'} {short(abs(self.const))}"
        return text


def short(number: float) -> str:
    """Without an exponent, which formulas do not allow."""
    return f"{number:.6f}".rstrip("0").rstrip(".")


def lin(value: Lin | float) -> Lin:
    return value if isinstance(value, Lin) else Lin(float(value))


@dataclass(slots=True)
class Sliders:
    """The sliders of a part while it is put together."""

    data: list[dict[str, Any]] = field(default_factory=list)
    values: dict[str, float] = field(default_factory=dict)

    def add(
        self, name: str, label: str, value: float, *, said: bool = False, unit: str = "mm"
    ) -> Lin:
        name = name[:36].strip("_")
        free = (name, *(f"{name}_{i}" for i in range(2, 999)))
        new = next(n for n in free if n not in self.values)
        value = round(value, 4)
        self.values[new] = value
        asked = "exact" if said else "no"
        label = label[:80].strip()
        self.data.append({"id": new, "label": label, "value": value, "unit": unit, "asked": asked})
        return Lin(0.0, ((new, 1.0),))
