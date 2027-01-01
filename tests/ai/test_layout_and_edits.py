"""The arithmetic that checks a recipe without CAD, and the operations of a change."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from part_whisper.ai.draft import Draft, DraftProblem, complete
from part_whisper.ai.edits import Edit, LockedValue, apply, one_sentence
from part_whisper.ai.facts import Understanding
from part_whisper.ai.finish import find_measure
from part_whisper.ai.layout import lay_out
from part_whisper.ai.prompts import EDIT_EXAMPLES, EXAMPLES_FOR, FEATURES, design_system
from part_whisper.ai.schemas import slim, strict
from part_whisper.geometry import build_part, describe
from part_whisper.recipe.schema import Recipe
from tests.ai.helpers import DRAFTS, ROOT, example, plate

EXAMPLES = sorted(file.stem for file in (ROOT / "examples").glob("*.json"))
REFERENCE = Path(__file__).resolve().parents[1] / "reference"


def change(recipe: Recipe, text: str, *operations: dict[str, Any], message: str = "") -> Recipe:
    edit = Edit.model_validate(
        {"wish": "change", "operations": list(operations), "message": message}
    )
    return apply(recipe, edit, text)[0]


def with_feature(recipe: Recipe, index: int, **changes: Any) -> Recipe:
    data = recipe.model_dump()
    data["features"][index] |= changes
    return Recipe.model_validate(data)


# --------------------------------------------------------------------------- layout


@pytest.mark.parametrize("name", EXAMPLES)
def test_the_example_parts_have_no_problems(name: str) -> None:
    assert lay_out(example(name)).problems == []


@pytest.mark.parametrize("name", ["wall_bracket", "flange", "electronics_box"])
def test_the_outer_size_is_that_of_the_reference_part(name: str) -> None:
    expected = json.loads((REFERENCE / f"{name}.expected.json").read_text("utf-8"))
    assert lay_out(example(name)).size == pytest.approx(expected["size"])


@pytest.mark.parametrize(
    ("index", "changes", "words"),
    [
        (2, {"on": "body.roof"}, "no face body.roof"),
        (2, {"at": [[500, 0]]}, "does not fit on body.back"),
        (2, {"at": [[0, 0], [1, 0]]}, "overlap"),
        (1, {"between": ["body.back", "body.inner_wall"]}, "rib"),
        (0, {"height": 4}, "height 4 must be much larger"),
    ],
)
def test_problems_are_found_and_named(index: int, changes: dict[str, Any], words: str) -> None:
    problems = lay_out(with_feature(example("wall_bracket"), index, **changes)).problems
    assert any(words in problem for problem in problems), problems


def test_slots_pockets_and_boss_holes_are_measured_in_the_built_part() -> None:
    data = plate(
        summary="A plate with openings.",
        parameters=[{"id": "post_hole", "label": "Hole in the post", "value": 3}],
        features=[
            {"type": "block", "id": "body", "size": [80, 50, 12], "at": [0, 0, 0]},
            {
                "type": "slot",
                "id": "slot",
                "on": "body.top",
                "at": [[-25, 0]],
                "length": 20,
                "width": 6,
                "depth": "through",
                "angle": 90,
            },
            {
                "type": "pocket",
                "id": "recess",
                "on": "body.top",
                "at": [[0, 0]],
                "size": [18, 14],
                "depth": 4,
            },
            {
                "type": "boss",
                "id": "post",
                "on": "body.top",
                "at": [[28, 0]],
                "diameter": 9,
                "height": 7,
                "hole_diameter": "post_hole",
                "hole_depth": 5,
            },
        ],
        fixed_faces=["body.bottom"],
        load_faces=[],
    )
    facts = Understanding.model_validate({"wish": "part", "shape": "plate", "task": "A plate."})
    recipe, _ = complete(Draft.model_validate(data), facts, "a plate")
    found = describe(build_part(recipe)).measurements
    assert found is not None
    for name in ("slot_length", "slot_width", "recess_width", "recess_height", "post_hole"):
        parameter = next(p for p in recipe.parameters if p.id.startswith(name))
        assert found.parameters[parameter.id] == pytest.approx(parameter.value)


def test_the_legs_of_a_rib_are_measured_in_the_built_part() -> None:
    data = example("wall_bracket").model_dump()
    slider = {"min": 1, "max": 100, "measure": None}
    data["parameters"] += [
        {"id": "rib_length", "label": "Rib length", "value": 24} | slider,
        {"id": "rib_height", "label": "Rib height", "value": 31} | slider,
    ]
    rib = next(f for f in data["features"] if f["type"] == "rib")
    rib["legs"] = ["rib_length", "rib_height"]
    recipe = Recipe.model_validate(data)
    for name in ("rib_length", "rib_height"):
        parameter = recipe.parameter(name)
        parameter.measure = find_measure(recipe, parameter, lay_out(recipe))
    found = describe(build_part(recipe)).measurements
    assert found is not None
    assert found.parameters["rib_length"] == pytest.approx(24)
    assert found.parameters["rib_height"] == pytest.approx(31)


def test_copies_on_top_of_each_other_are_one_hole() -> None:
    data = example("flange").model_dump()
    ring = next(f for f in data["features"] if f["type"] == "circular_pattern")
    (name,) = ring["of"]
    count = lay_out(Recipe.model_validate(data)).copies[name]
    data["features"].append(ring | {"id": "again"})
    assert lay_out(Recipe.model_validate(data)).copies[name] == count > 1


def test_a_body_that_adds_nothing_is_noticed() -> None:
    data = example("electronics_box").model_dump()
    data["features"].insert(1, {"type": "block", "id": "tip", "size": [5, 5, 5], "at": [0, 0, 2]})
    problems = lay_out(Recipe.model_validate(data)).problems
    assert any("tip: it lies completely inside" in problem for problem in problems)


def test_edges_that_do_not_exist_come_with_a_hint() -> None:
    data = example("wall_bracket").model_dump()
    edges = [{"kind": "between", "faces": ["body.back", "body.inner_wall"]}]
    data["features"].append({"type": "fillet", "id": "round", "edges": edges, "radius": 3})
    problem = lay_out(Recipe.model_validate(data)).problems[0]
    assert "share no edge" in problem
    assert "body.inner_wall meets" in problem
    assert "body.inner_floor" in problem


# --------------------------------------------------------------------------- instructions


@pytest.mark.parametrize("name", sorted(DRAFTS))
def test_the_examples_for_the_ai_are_valid(name: str) -> None:
    item = DRAFTS[name]
    facts = Understanding(wish="part", shape="outline", task="x")
    recipe, missing = complete(Draft.model_validate(item["draft"]), facts, item["description"])
    assert not missing
    assert all(p.min <= p.value <= p.max for p in recipe.parameters)
    # A size of the user can be checked: on the part itself, or as a hole in which the thing fits.
    fits = {wanted.label for wanted in recipe.requirements.dimensions}
    unchecked = [p.id for p in recipe.parameters if p.locked and not p.measure]
    unchecked = [n for n in unchecked if recipe.parameter(n).label not in fits]
    assert unchecked == (["book"] if name == "stand" else [])


def test_the_examples_for_changes_are_valid() -> None:
    for _, answer in EDIT_EXAMPLES:
        Edit.model_validate(answer)


def test_instructions_fit_into_the_memory_of_a_small_model() -> None:
    for shape, features in FEATURES.items():
        facts = Understanding(wish="part", shape=shape, task="x")
        assert EXAMPLES_FOR[shape]
        # About 3 characters per token, 8192 tokens, of which 2000 are kept for the answer
        assert len(design_system(facts)) < 12000
        assert len(json.dumps(slim(Draft, set(features)))) < 14000


def test_the_strict_schema_follows_the_rules_of_the_paid_services() -> None:
    def visit(node: Any) -> None:
        if isinstance(node, dict):
            if node.get("type") == "object":
                assert node["additionalProperties"] is False
                assert set(node["required"]) == set(node["properties"])
            assert not {"oneOf", "minimum", "maximum", "pattern", "maxItems"} & set(node)
            for key, item in node.items():
                visit(list(item.values()) if key in {"properties", "$defs"} else item)
        elif isinstance(node, list):
            for item in node:
                visit(item)

    for model in (Understanding, Draft, Edit):
        visit(strict(slim(model)))


# --------------------------------------------------------------------------- changes


def test_the_old_recipe_is_never_changed() -> None:
    bracket = example("wall_bracket")
    before = bracket.model_dump_json()
    new = change(bracket, "90 mm wide", {"op": "set_value", "parameter": "width", "value": 90})
    assert bracket.model_dump_json() == before
    assert new.parameter("width").source == "user"


def test_a_value_outside_the_slider_moves_the_slider() -> None:
    new = change(
        example("wall_bracket"),
        "make it 400 mm wide",
        {"op": "set_value", "parameter": "width", "value": 400},
    )
    assert new.parameter("width").max >= 400


def test_a_feature_that_others_need_can_not_be_removed() -> None:
    with pytest.raises(DraftProblem, match="can't be removed"):
        change(example("wall_bracket"), "remove the body", {"op": "remove_feature", "id": "body"})


def test_holes_that_the_user_asked_for_stay() -> None:
    operation = {"op": "remove_feature", "id": "screw_holes"}
    with pytest.raises(LockedValue):
        change(example("wall_bracket"), "make it simpler", operation)
    new = change(example("wall_bracket"), "remove the screw holes", operation)
    assert not new.requirements.screws


def test_the_screw_size_needs_the_word_of_the_user() -> None:
    operation = {"op": "set_screws", "hole": "screw_holes", "size": "M6"}
    with pytest.raises(LockedValue):
        change(example("wall_bracket"), "stronger screws", operation)
    new = change(example("wall_bracket"), "use M6", operation)
    assert new.parameter("hole_diameter").value == 6.6
    assert new.requirements.screws[0].size == "M6"


def test_a_change_that_breaks_the_part_is_refused() -> None:
    with pytest.raises(DraftProblem):
        change(
            example("wall_bracket"),
            "make it 10 mm wide",
            {"op": "set_value", "parameter": "width", "value": 10},
        )


def test_only_one_sentence_is_shown() -> None:
    assert one_sentence("It is 2.5 mm now. And more. Much more") == "It is 2.5 mm now."
    assert one_sentence("Wider now") == "Wider now."
