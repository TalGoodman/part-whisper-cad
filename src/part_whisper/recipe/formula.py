"""Reads the small formulas in a recipe, such as "width / 2 - wall".

The grammar is fixed in docs/RECIPE.md. This module must never use eval, exec, compile, ast or
any other way to run text.

A formula is split into tokens, the tokens become a small tree, and the tree is calculated or
written out again. Nothing that is not in the grammar can become part of the tree.

Owner: geometry. The names and signatures below are fixed, because other agents rely on them.
"""

from __future__ import annotations

import builtins
import keyword
import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import lru_cache

MAX_LENGTH = 200
MAX_DEPTH = 20
MAX_NUMBER = 1e6
MAX_CALL_VALUES = 8

_DIGITS = frozenset("0123456789")
_LETTERS = frozenset("abcdefghijklmnopqrstuvwxyz")
_NAME_CHARACTERS = _LETTERS | _DIGITS | {"_"}
_SYMBOLS = frozenset("+-*/(),")
_FUNCTIONS: dict[str, Callable[[list[float]], float]] = {"min": min, "max": max}

_SCRIPT_NAMES = frozenset(
    {
        "annotations",
        "cached_property",
        "cq",
        "feature",
        "make_part",
        "math",
        "note",
        "part",
        "result",
        "show_object",
    }
)
"""Names that the exported script uses itself."""
_RESERVED = frozenset(keyword.kwlist) | frozenset(dir(builtins)) | _SCRIPT_NAMES


class FormulaError(ValueError):
    """A formula can't be read or calculated. The message is written for the user."""


# --------------------------------------------------------------------------- the tree


@dataclass(frozen=True, slots=True)
class _Number:
    value: float


@dataclass(frozen=True, slots=True)
class _Name:
    name: str


@dataclass(frozen=True, slots=True)
class _Minus:
    inner: _Node


@dataclass(frozen=True, slots=True)
class _Pair:
    sign: str
    left: _Node
    right: _Node


@dataclass(frozen=True, slots=True)
class _Call:
    function: str
    values: tuple[_Node, ...]


_Node = _Number | _Name | _Minus | _Pair | _Call


# --------------------------------------------------------------------------- reading


def _tokens(text: str) -> list[str]:
    found: list[str] = []
    position = 0
    while position < len(text):
        character = text[position]
        end = position + 1
        if character == " ":
            position = end
            continue
        if character in _LETTERS:
            while end < len(text) and text[end] in _NAME_CHARACTERS:
                end += 1
        elif character in _DIGITS:
            while end < len(text) and text[end] in _DIGITS:
                end += 1
            if end < len(text) and text[end] == ".":
                end += 1
                if end == len(text) or text[end] not in _DIGITS:
                    raise FormulaError(f"In “{text}”, a number ends with a dot.")
                while end < len(text) and text[end] in _DIGITS:
                    end += 1
            if end < len(text) and text[end] in _NAME_CHARACTERS | {"."}:
                raise FormulaError(f"In “{text}”, “{text[position : end + 1]}” is not a number.")
        elif character not in _SYMBOLS:
            raise FormulaError(
                f"“{text}” holds a character that is not allowed. A formula may only hold "
                "numbers, parameter names, + - * / ( ), min and max."
            )
        found.append(text[position:end])
        position = end
    return found


class _Reader:
    def __init__(self, text: str) -> None:
        self.text = text
        self.tokens = _tokens(text)
        self.position = 0

    def read(self) -> _Node:
        node = self._formula(0)
        if self.position < len(self.tokens):
            raise self._unexpected()
        return node

    def _next(self) -> str:
        return self.tokens[self.position] if self.position < len(self.tokens) else ""

    def _take(self, *wanted: str) -> str:
        token = self._next()
        if token and token in wanted:
            self.position += 1
            return token
        return ""

    def _unexpected(self) -> FormulaError:
        token = self._next()
        if not token:
            return FormulaError(f"“{self.text}” ends too early.")
        return FormulaError(f"“{self.text}” can't be read at “{token}”.")

    def _formula(self, depth: int) -> _Node:
        node = self._term(depth)
        while sign := self._take("+", "-"):
            node = _Pair(sign, node, self._term(depth))
        return node

    def _term(self, depth: int) -> _Node:
        node = self._factor(depth)
        while sign := self._take("*", "/"):
            node = _Pair(sign, node, self._factor(depth))
        return node

    def _factor(self, depth: int) -> _Node:
        if depth > MAX_DEPTH:
            raise FormulaError(f"“{self.text}” is nested too deeply.")
        if sign := self._take("-", "+"):
            inner = self._factor(depth + 1)
            return _Minus(inner) if sign == "-" else inner
        if self._take("("):
            node = self._formula(depth + 1)
            if not self._take(")"):
                raise self._unexpected()
            return node
        token = self._next()
        if token and token[0] in _DIGITS:
            self.position += 1
            return _Number(_limited(float(token), self.text))
        if token and token[0] in _LETTERS:
            self.position += 1
            return self._call(token, depth) if token in _FUNCTIONS else _Name(token)
        raise self._unexpected()

    def _call(self, function: str, depth: int) -> _Node:
        if not self._take("("):
            raise FormulaError(f"In “{self.text}”, {function} needs values in brackets.")
        values = [self._formula(depth + 1)]
        while self._take(","):
            values.append(self._formula(depth + 1))
        if not self._take(")"):
            raise self._unexpected()
        if not 2 <= len(values) <= MAX_CALL_VALUES:
            raise FormulaError(f"In “{self.text}”, {function} needs 2 to {MAX_CALL_VALUES} values.")
        return _Call(function, tuple(values))


@lru_cache(maxsize=4096)
def _read(text: str) -> _Node:
    if len(text) > MAX_LENGTH:
        raise FormulaError(f"A formula may have at most {MAX_LENGTH} characters.")
    if not text.strip(" "):
        raise FormulaError("A formula is empty.")
    return _Reader(text).read()


def _tree(expression: float | str) -> _Node:
    if isinstance(expression, str):
        return _read(expression)
    if isinstance(expression, bool) or not isinstance(expression, int | float):
        raise FormulaError("A size must be a number or a formula.")
    try:
        value = float(expression)
    except OverflowError:
        value = math.inf
    return _Number(_limited(value, f"{value:g}"))


# --------------------------------------------------------------------------- calculating


def _limited(value: float, text: str) -> float:
    if not math.isfinite(value) or abs(value) > MAX_NUMBER:
        raise FormulaError(f"“{text}” gives a number that is larger than {MAX_NUMBER:,.0f}.")
    return float(value)


def _calculate(node: _Node, values: Mapping[str, float], text: str) -> float:
    match node:
        case _Number(value):
            return value
        case _Name(name):
            if name not in values:
                raise FormulaError(f"“{text}” uses “{name}”, but there is no such parameter.")
            return _limited(values[name], text)
        case _Minus(inner):
            return -_calculate(inner, values, text)
        case _Call(function, arguments):
            return _FUNCTIONS[function]([_calculate(item, values, text) for item in arguments])
        case _Pair(sign, left, right):
            a, b = _calculate(left, values, text), _calculate(right, values, text)
            if sign == "+":
                return _limited(a + b, text)
            if sign == "-":
                return _limited(a - b, text)
            if sign == "*":
                return _limited(a * b, text)
            if b == 0:
                raise FormulaError(f"“{text}” divides by zero.")
            return _limited(a / b, text)


def evaluate(expression: float | str, values: Mapping[str, float]) -> float:
    """Return the value of a number or formula.

    Raises FormulaError for anything outside the grammar, unknown names, division by zero, and
    results that are not finite or are larger than 1e6.
    """
    tree = _tree(expression)
    return _calculate(tree, values, expression if isinstance(expression, str) else "a number")


# --------------------------------------------------------------------------- names and Python


def _names(node: _Node) -> set[str]:
    match node:
        case _Name(name):
            return {name}
        case _Minus(inner):
            return _names(inner)
        case _Pair(_, left, right):
            return _names(left) | _names(right)
        case _Call(_, values):
            return set[str]().union(*(_names(value) for value in values))
        case _:
            return set()


def names_in(expression: float | str) -> set[str]:
    """Return the parameter names a formula uses, without min and max."""
    return _names(_tree(expression))


def python_name(parameter: str) -> str:
    """The variable name of a parameter in the exported script.

    A parameter may be called "lambda" or "len". Such names get a "_" at the end, and so do names
    that end with one already, so that two parameters never share a variable.
    """
    return f"{parameter}_" if parameter in _RESERVED or parameter.endswith("_") else parameter


_STRENGTH = {"+": 1, "-": 1, "*": 2, "/": 2}


def _python(node: _Node) -> tuple[str, int]:
    """Python text, and how strongly its outermost operator binds."""
    match node:
        case _Number(value):
            text = str(int(value)) if value == int(value) else repr(value)
            return text, 1 if value < 0 else 4
        case _Name(name):
            return python_name(name), 4
        case _Call(function, values):
            return f"{function}({', '.join(_python(value)[0] for value in values)})", 4
        case _Minus(inner):
            text, strength = _python(inner)
            return f"-{text}" if strength >= 3 else f"-({text})", 3
        case _Pair(sign, left, right):
            own = _STRENGTH[sign]
            a, a_strength = _python(left)
            b, b_strength = _python(right)
            a = a if a_strength >= own else f"({a})"
            b = b if b_strength > own else f"({b})"
            return f"{a} {sign} {b}", own


def to_python(expression: float | str) -> str:
    """Return the formula as Python source for the exported CadQuery script.

    Written from the parsed formula, never by copying the input text.
    """
    return _python(_tree(expression))[0]
