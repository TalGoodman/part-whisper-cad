"""The formula reader: right results, clear messages, and nothing is ever executed."""

import ast
import contextlib
import inspect
import math
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from part_whisper.export.script import script_text
from part_whisper.geometry import kernel
from part_whisper.recipe import formula
from part_whisper.recipe.formula import FormulaError, evaluate, names_in, python_name, to_python
from part_whisper.recipe.schema import Recipe
from tests.geometry.parts import BLOCK, recipe

VALUES = {"width": 60.0, "wall": 3.0, "a": 2.0, "b_2": 0.5}


@pytest.mark.parametrize(
    ("text", "result"),
    [
        ("width", 60),
        ("width / 2 - wall", 27),
        ("width - wall - a", 55),
        ("width / a / a", 15),
        ("-width + 1", -59),
        ("--a", 2),
        ("+a * -a", -4),
        ("2 * (wall + a) * b_2", 5),
        ("min(width, wall, a)", 2),
        ("max(min(width, 4), wall) * 2", 8),
        ("1.5*a", 3),
        ("  wall  ", 3),
        ("007", 7),
    ],
)
def test_formulas_give_the_right_result(text: str, result: float) -> None:
    assert evaluate(text, VALUES) == pytest.approx(result)


def test_a_plain_number_needs_no_reading() -> None:
    assert evaluate(4.5, {}) == 4.5
    assert names_in(4.5) == set()


def test_names_are_found() -> None:
    assert names_in("max(width, wall) - a / 2") == {"width", "wall", "a"}


@pytest.mark.parametrize(
    "text",
    [
        "",
        "   ",
        "width +",
        "* width",
        "(width",
        "width)",
        "width wall",
        "2 width",
        "1e5",
        "1.",
        ".5",
        "1..2",
        "1.2.3",
        "2 ** 3",
        "2 // 3",
        "width % 2",
        "width < wall",
        "min(width)",
        "min()",
        "min(1,2,3,4,5,6,7,8,9)",
        "max(1,)",
        "min",
        "sin(1)",
        "width(1)",
        "unknown",
        "__import__('os')",
        "width.__class__",
        "width; 1",
        "lambda: 1",
        "width if 1 else 0",
        "[1]",
        "{1}",
        "'a'",
        '"a"',
        "a\nb_2",
        "a\x00",
        "ａ",
        "²",
        "١",
        "width" + " " * 300,
        "1" * 201,
    ],
)
def test_everything_else_is_refused(text: str) -> None:
    with pytest.raises(FormulaError) as error:
        evaluate(text, VALUES)
    assert str(error.value)
    with pytest.raises(FormulaError):
        to_python(text if "unknown" not in text else "(")


@pytest.mark.parametrize("text", ["1 / 0", "width / (wall - 3)", "a / (b_2 - b_2)"])
def test_division_by_zero_has_a_message(text: str) -> None:
    with pytest.raises(FormulaError, match="zero"):
        evaluate(text, VALUES)


@pytest.mark.parametrize(
    "text",
    ["1000000 * 1000000", "width * 1000000", "9" * 199, "1000001", "-1000001", "1 / 0.0000001"],
)
def test_huge_numbers_are_refused_between_steps_too(text: str) -> None:
    with pytest.raises(FormulaError):
        evaluate(text, VALUES)


@pytest.mark.parametrize("value", [math.inf, -math.inf, math.nan, 2e6])
def test_bad_parameter_values_are_refused(value: float) -> None:
    with pytest.raises(FormulaError):
        evaluate("width * 1", {"width": value})


def test_deep_nesting_is_refused_without_a_crash() -> None:
    assert evaluate("(" * 15 + "1" + ")" * 15, {}) == 1
    for text in ("(" * 99 + "1" + ")" * 99, "-" * 199 + "1", "min(1," * 30 + "1" + ")" * 30):
        with pytest.raises(FormulaError):
            evaluate(text, {})


def test_the_reader_never_runs_text() -> None:
    """Looks at our own source: none of the ways to run text may be in it."""
    tree = ast.parse(inspect.getsource(formula))
    used = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
    assert not used & {"eval", "exec", "compile", "ast", "__import__", "getattr", "globals"}


# ------------------------------------------------------------------- the exported script

_atoms = st.one_of(
    st.integers(0, 50).map(str),
    st.decimals(0, 50, places=2, allow_nan=False).map(str),
    st.sampled_from(sorted(VALUES)),
)


def _bigger(inner: st.SearchStrategy[str]) -> st.SearchStrategy[str]:
    pair = st.tuples(inner, st.sampled_from("+-*/"), inner)
    call = st.tuples(st.sampled_from(["min", "max"]), inner, inner)
    return st.one_of(
        pair.map(" ".join),
        inner.map("({})".format),
        inner.map("-{}".format),
        call.map("{0[0]}({0[1]}, {0[2]})".format),
    )


@settings(max_examples=400, deadline=None)
@given(st.recursive(_atoms, _bigger, max_leaves=10))
def test_the_written_python_calculates_the_same(text: str) -> None:
    try:
        expected = evaluate(text, VALUES)
    except FormulaError:
        return
    names: dict[str, Any] = {python_name(name): value for name, value in VALUES.items()}
    assert eval(to_python(text), {}, names) == pytest.approx(expected)  # noqa: S307 - our own text


@settings(max_examples=300, deadline=None)
@given(st.text(max_size=60))
def test_any_text_gives_a_number_or_a_formula_error(text: str) -> None:
    with contextlib.suppress(FormulaError):
        assert math.isfinite(evaluate(text, VALUES))


def test_script_names_never_collide() -> None:
    names = ["lambda", "lambda_", "lambda__", "len", "cq", "part", "width", "width_", "min_"]
    written = [python_name(name) for name in names]
    assert len(set(written)) == len(names)
    assert python_name("width") == "width"
    assert all(name.isidentifier() for name in written)


def test_sliders_can_not_replace_a_function_of_the_script() -> None:
    """Sliders become variables next to the functions of the kernel."""
    for name in vars(kernel):
        if name.islower() and name[0].isalpha():
            assert python_name(name) != name, name


def test_sliders_can_not_hide_a_name_inside_the_steps() -> None:
    """A name that the function with the steps sets itself would be empty when a step uses it."""
    text = script_text(Recipe.model_validate(recipe(BLOCK)))
    steps = next(
        node
        for node in ast.parse(text).body
        if isinstance(node, ast.FunctionDef) and node.name == "make_part"
    )
    own = {
        n.id for n in ast.walk(steps) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)
    }
    assert own == {"part", "feature", "note"}
    assert all(python_name(name) != name for name in own)
