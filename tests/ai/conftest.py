"""Until the formula reader of the geometry area is merged, the AI tests use a small stand-in."""

import re

import pytest

from part_whisper.recipe import formula

TOKEN = re.compile(r"\s*(\d+(?:\.\d+)?|[a-z_][a-z0-9_]*|[-+*/(),])")


def small_reader(expression, values):
    if isinstance(expression, int | float):
        return float(expression)
    tokens = [*TOKEN.findall(expression), ""]

    def take():
        return tokens.pop(0)

    def add():
        value = multiply()
        while tokens[0] in {"+", "-"}:
            value = value + multiply() if take() == "+" else value - multiply()
        return value

    def multiply():
        value = factor()
        while tokens[0] in {"*", "/"}:
            if take() == "*":
                value *= factor()
            else:
                divisor = factor()
                if not divisor:
                    raise formula.FormulaError("division by zero")
                value /= divisor
        return value

    def factor():
        word = take()
        if word == "-":
            return -factor()
        if word == "(":
            value = add()
            take()
            return value
        if word in {"min", "max"}:
            take()
            found = [add()]
            while take() == ",":
                found.append(add())
            return min(found) if word == "min" else max(found)
        if word[:1].isdigit():
            return float(word)
        if word not in values:
            raise formula.FormulaError(f"unknown name {word}")
        return float(values[word])

    return float(add())


def install_if_missing() -> None:
    try:
        formula.evaluate(1.0, {})
    except NotImplementedError:
        from part_whisper.ai import layout

        formula.evaluate = small_reader
        layout.evaluate = small_reader


install_if_missing()


@pytest.fixture(autouse=True)
def _no_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "PART_WHISPER_OPENAI_COMPATIBLE_KEY"):
        monkeypatch.delenv(name, raising=False)
