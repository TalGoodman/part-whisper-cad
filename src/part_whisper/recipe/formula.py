"""Reads the small formulas in a recipe, such as "width / 2 - wall".

The grammar is fixed in docs/RECIPE.md. This module must never use eval, exec, compile, ast or
any other way to run text.

Owner: geometry. The names and signatures below are fixed, because other agents rely on them.
"""

from __future__ import annotations

from collections.abc import Mapping


class FormulaError(ValueError):
    """A formula can't be read or calculated. The message is written for the user."""


def evaluate(expression: float | str, values: Mapping[str, float]) -> float:
    """Return the value of a number or formula.

    Raises FormulaError for anything outside the grammar, unknown names, division by zero, and
    results that are not finite or are larger than 1e6.
    """
    raise NotImplementedError("owner: geometry")


def names_in(expression: float | str) -> set[str]:
    """Return the parameter names a formula uses, without min and max."""
    raise NotImplementedError("owner: geometry")


def to_python(expression: float | str) -> str:
    """Return the formula as Python source for the exported CadQuery script.

    Written from the parsed formula, never by copying the input text.
    """
    raise NotImplementedError("owner: geometry")
