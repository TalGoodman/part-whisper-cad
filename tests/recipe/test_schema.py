"""The schema is the first gate for everything an AI or a user writes."""

import copy
import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

import part_whisper
from part_whisper.contracts import recipe_hash
from part_whisper.recipe.schema import Recipe

EXAMPLES = Path(part_whisper.__file__).parent / "examples"


def load(name: str) -> dict[str, Any]:
    return json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))["recipe"]


@pytest.fixture
def bracket() -> dict[str, Any]:
    return load("wall_bracket")


@pytest.mark.parametrize("path", sorted(EXAMPLES.glob("*.json")), ids=lambda p: p.stem)
def test_examples_survive_a_round_trip(path: Path) -> None:
    recipe = Recipe.model_validate(load(path.stem))
    assert Recipe.model_validate_json(recipe.model_dump_json()) == recipe


@pytest.mark.parametrize(
    "formula",
    [
        "__import__('os')",
        "width.__class__",
        "width; 1",
        "lambda: 1",
        "width ** 2 if 1 else 0",
        "[1]",
        "Width",
        "width\n+1",
        "width" * 60,
        "",
        "unknown_name + 1",
        "max",
        "min + 1",
        "width.5",
        "2width",
        "1e2 + width",
    ],
)
def test_hostile_or_unknown_formulas_are_refused(bracket: dict[str, Any], formula: str) -> None:
    bracket["features"][0]["width"] = formula
    with pytest.raises(ValidationError):
        Recipe.model_validate(bracket)


@pytest.mark.parametrize("formula", ["width / 2 - 1.5", "max(width, 10) * 2", "-(width - 3)", "7"])
def test_normal_formulas_pass_the_first_gate(bracket: dict[str, Any], formula: str) -> None:
    bracket["features"][0]["width"] = formula
    assert Recipe.model_validate(bracket).feature("body").width == formula


@pytest.mark.parametrize(("text", "number"), [("5.", 5.0), (".5", 0.5), ("1e2", 100.0)])
def test_a_number_written_as_text_becomes_a_plain_number(
    bracket: dict[str, Any], text: str, number: float
) -> None:
    bracket["features"][0]["width"] = text
    assert Recipe.model_validate(bracket).feature("body").width == number


@pytest.mark.parametrize("value", [float("nan"), float("inf"), 1e300, "60; drop", None, [60]])
def test_bad_parameter_values_are_refused(bracket: dict[str, Any], value: object) -> None:
    bracket["parameters"][0]["value"] = value
    with pytest.raises(ValidationError):
        Recipe.model_validate(bracket)


def change(recipe: dict[str, Any], *path: str | int, value: object) -> dict[str, Any]:
    target: Any = recipe
    for step in path[:-1]:
        target = target[step]
    target[path[-1]] = value
    return recipe


@pytest.mark.parametrize(
    ("path", "value", "message"),
    [
        (("parameters", 0, "value"), 500, "between min and max"),
        (("parameters", 1, "id"), "width", "defined twice"),
        (("features", 1, "id"), "body", "defined twice"),
        (("features", 1, "between"), ["later.top", "body.top"], "earlier feature"),
        (("features", 2, "on"), "screw_holes.wall", "earlier feature"),
        (("features", 2, "on"), "body.7", "pattern"),
        (("faces", "fixed"), ["nothing.back"], "unknown feature"),
        (("features", 0, "code"), "print(1)", "Extra inputs"),
        (("features", 0, "type"), "python", "union_tag_invalid"),
        (("requirements", "load", "force_n"), 10, "either mass_kg or force_n"),
        (("requirements", "screws", 0, "holes"), ["nothing"], "unknown feature"),
    ],
)
def test_wrong_references_are_refused(
    bracket: dict[str, Any], path: tuple[str | int, ...], value: object, message: str
) -> None:
    with pytest.raises(ValidationError) as error:
        Recipe.model_validate(change(bracket, *path, value=value))
    assert message in str(error.value) or message in {e["type"] for e in error.value.errors()}


def test_first_feature_must_add_material(bracket: dict[str, Any]) -> None:
    bracket["features"] = [{"id": "body", "type": "block", "size": [1, 1, 1], "operation": "cut"}]
    with pytest.raises(ValidationError, match="adds material"):
        Recipe.model_validate(bracket)


def test_hash_follows_the_part_and_not_its_name(bracket: dict[str, Any]) -> None:
    original = recipe_hash(Recipe.model_validate(bracket))
    renamed = copy.deepcopy(bracket) | {"name": "Another name"}
    assert recipe_hash(Recipe.model_validate(renamed)) == original
    wider = change(copy.deepcopy(bracket), "parameters", 0, "value", value=61)
    assert recipe_hash(Recipe.model_validate(wider)) != original


def test_values_from_the_user_are_locked() -> None:
    recipe = Recipe.model_validate(load("flange"))
    assert recipe.parameter("bore_diameter").locked
    assert not recipe.parameter("hub_diameter").locked


@pytest.mark.parametrize("path", sorted(EXAMPLES.glob("*.json")), ids=lambda p: p.stem)
def test_every_value_from_the_user_can_be_measured(path: Path) -> None:
    recipe = Recipe.model_validate(load(path.stem))
    # Something that the part must fit has no measure. A wish about the gap for it names it instead.
    fitted = {goal for wanted in recipe.requirements.dimensions for goal in wanted.goals()}
    unmeasured = {p.id for p in recipe.parameters if p.locked and p.measure is None}
    assert unmeasured - fitted == set()


def test_a_wish_may_only_name_a_slider_that_exists() -> None:
    data = load("pipe_clamp")
    data["requirements"]["dimensions"][0]["at_least"] = "tube"
    with pytest.raises(ValidationError, match="unknown parameter tube"):
        Recipe.model_validate(data)
