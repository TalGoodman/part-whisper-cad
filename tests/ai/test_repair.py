"""New parts are repaired by our own code. The parts are really built here."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from part_whisper.ai import scan
from part_whisper.ai.draft import Draft, complete
from part_whisper.ai.facts import Understanding
from part_whisper.ai.layout import lay_out
from part_whisper.ai.purpose import purpose_of
from part_whisper.ai.repair import Repair, bad_rows
from part_whisper.ai.tidy import asks_hole, asks_rounding, asks_sunk, without_decoration
from part_whisper.contracts import BuildResult, ChatRequest, ChatResult
from part_whisper.geometry import build_part, describe
from part_whisper.recipe.schema import Hole, Recipe
from part_whisper.server.models import AppSettings
from tests.ai.helpers import DRAFTS, Scripted, example, facts

pytestmark = pytest.mark.usefixtures("features_by_the_ai")


async def build(recipe: Recipe) -> BuildResult:
    return describe(build_part(recipe))


def sizes(**values: float) -> list[dict[str, Any]]:
    return [
        {"id": name, "label": name.replace("_", " ").capitalize(), "value": value, "unit": "mm"}
        for name, value in values.items()
    ]


def ask(
    text: str, understood: dict[str, Any], *drafts: dict[str, Any], strong: bool = False
) -> ChatResult:
    from part_whisper.ai import chat

    ai = Scripted(understood, *drafts)
    if strong:
        ai.name = "anthropic"
    return asyncio.run(chat(ChatRequest(message=text), AppSettings(), provider=ai, try_build=build))


def built(result: ChatResult) -> BuildResult:
    assert result.recipe is not None
    return asyncio.run(build(result.recipe))


def draft(features: list[dict[str, Any]], **values: float) -> dict[str, Any]:
    return {
        "name": "Part",
        "summary": "A part.",
        "parameters": sizes(**values),
        "features": features,
        "fixed_faces": [],
        "load_faces": [],
    }


CYLINDER = {"type": "cylinder", "id": "body", "diameter": "width", "length": "height"}
BORE = {"type": "hole", "id": "bore", "on": "body.top", "at": [[0, 0]], "diameter": "inner"}


# --------------------------------------------------------------------------- purpose


def test_a_lid_with_a_hole_through_it_is_closed() -> None:
    jar = [{"said": "70 mm", "of": "jar outer diameter", "value": 70, "unit": "mm"}]
    wrong = draft([CYLINDER, BORE], width=70, height=12, inner=64)
    result = ask("a lid for a jar, 70 mm", facts(shape="cap", sizes=jar), wrong)
    part = built(result)
    ends = scan.look_along(part, 2)
    assert ends == scan.Ends(open=0.0, hollow=True)
    # The jar goes inside, so the lid is wider than the jar.
    assert part.measurements
    assert part.measurements.size[0] > 72
    assert not [row for row in part.rows if row.status != "met"]


def test_a_solid_cup_becomes_hollow() -> None:
    wrong = draft([CYLINDER], width=80, height=100)
    part = built(ask("a cup for pens", facts(shape="cup", screws=[]), wrong))
    assert scan.look_along(part, 2) == scan.Ends(open=0.0, hollow=True)


def test_holes_in_a_lid_stay_when_they_were_asked_for() -> None:
    hole = BORE | {"id": "straw", "diameter": "straw_hole"}
    inside = BORE | {"id": "inside", "on": "body.bottom", "depth": "height - wall"}
    parts = draft([CYLINDER, inside, hole], width=75, height=12, inner=71, wall=2, straw_hole=8)
    understood = facts(shape="cap")
    with_hole = ask("a lid for a glass with a hole for a straw", understood, parts)
    assert with_hole.recipe
    assert "straw" in {f.id for f in with_hole.recipe.features}
    without = ask("a lid for a glass", understood, parts)
    assert without.recipe
    assert "straw" not in {f.id for f in without.recipe.features}


def test_a_ring_may_be_open() -> None:
    understood = Understanding(wish="part", shape="round", task="x")
    assert purpose_of(understood, "Spacer ring", "a ring").problem(ring()) is None
    assert purpose_of(understood, "Jar lid", "a lid").problem(ring())


def ring() -> BuildResult:
    made = complete(Draft.model_validate(DRAFTS["ring"]["draft"]), _BLOCK, "x")[0]
    return asyncio.run(build(made))


_BLOCK = Understanding(wish="part", shape="block", task="x")


# --------------------------------------------------------------------------- holes


PLATE = {"type": "block", "id": "body", "size": ["width", "thickness", "height"]}


def wall_plate(*spots: list[float], **more: Any) -> dict[str, Any]:
    hole = {
        "type": "hole",
        "id": "screw_holes",
        "on": "body.front",
        "at": list(spots),
        "diameter": "hole",
        "for_screw": "M4",
    }
    return draft([PLATE, hole | more], width=40, thickness=5, height=60, hole=4.5) | {
        "fixed_faces": ["body.back"]
    }


def positions(result: ChatResult) -> list[tuple[float, float]]:
    assert result.recipe is not None
    layout = lay_out(result.recipe)
    assert not layout.problems
    return [(x, z) for x, _, z in layout.positions["screw_holes"]]


def test_holes_outside_the_plate_get_a_good_place_without_another_request() -> None:
    four = [{"said": "4 M4 screws", "size": "M4", "count": 4}]
    wrong = wall_plate([-40, 50], [40, 50], [-40, -50], [40, -50])
    result = ask("a plate with 4 M4 screws", facts(shape="plate", screws=four), wrong)
    spots = positions(result)
    assert len(set(spots)) == 4
    for x, z in spots:
        assert 20 - abs(x) >= 5
        assert 5 <= z <= 55
    # Evenly spread: both sides of the middle alike.
    assert {(-x, 60 - z) for x, z in spots} == set(spots)
    assert not bad_rows(built(result))


def test_too_few_holes_are_completed() -> None:
    three = [{"said": "3 M4 screws", "size": "M4", "count": 3}]
    result = ask("a plate, 3 M4 screws", facts(shape="plate", screws=three), wall_plate([0, 0]))
    assert len(positions(result)) == 3


def test_a_plate_grows_for_its_holes_unless_the_user_named_its_size() -> None:
    six = [{"said": "6 M10 screws", "size": "M10", "count": 6}]
    holes = wall_plate([0, 0], for_screw="M10")
    result = ask("a plate for 6 M10 screws", facts(shape="plate", screws=six), holes)
    assert result.recipe
    assert len(positions(result)) == 6
    wide, _, high = lay_out(result.recipe).size
    assert wide + high > 100


def test_a_position_that_the_user_named_is_never_moved() -> None:
    hole = {"type": "hole", "id": "a", "on": "body.front", "at": [["-apart / 2", 0]]}
    recipe, _ = complete(
        Draft.model_validate(
            draft([PLATE, hole | {"diameter": "hole"}], width=40, thickness=5, height=60, hole=4.5)
            | {
                "parameters": [
                    *sizes(width=40, thickness=5, height=60, hole=4.5),
                    *({**p, "asked": "exact"} for p in sizes(apart=20)),
                ]
            }
        ),
        _BLOCK,
        "holes 20 mm apart",
    )
    holes = [f for f in recipe.features if isinstance(f, Hole)]
    assert Repair.fixed_by_user(recipe, holes)


def test_sunk_heads_never_lie_against_the_wall() -> None:
    sunk = {"style": "countersunk", "head_diameter": "head", "on": "body.back"}
    wrong = wall_plate([0, 15], [0, -15], **sunk)
    wrong["parameters"] += sizes(head=7)
    two = [{"said": "two countersunk M4 screws", "size": "M4", "count": 2}]
    result = ask("plate for two countersunk M4 screws", facts(shape="plate", screws=two), wrong)
    assert result.recipe
    hole = next(f for f in result.recipe.features if isinstance(f, Hole))
    assert (hole.style, hole.on) == ("countersunk", "body.front")
    assert not bad_rows(built(result))


def test_a_screw_that_ends_in_the_part_gets_a_hole_for_its_thread() -> None:
    blind = wall_plate([0, 0], on="body.back", depth=12)
    blind["parameters"][1]["value"] = 20
    one = [{"said": "one M4 screw", "size": "M4", "count": 1}]
    result = ask("block for one M4 screw", facts(shape="block", screws=one), blind)
    assert result.recipe
    assert result.recipe.values()["hole"] == pytest.approx(3.4)
    assert not bad_rows(built(result))


def test_a_repair_never_makes_a_good_part_worse() -> None:
    recipe = example("wall_bracket")
    repair = Repair(build, purpose_of(_BLOCK, recipe.name, ""))
    assert asyncio.run(repair.improve(recipe))[0] is recipe
    assert repair.builds == 1


# --------------------------------------------------------------------------- nothing extra


CUBE = {"type": "block", "id": "body", "size": ["side", "side", "side"]}
ROUND = {
    "type": "fillet",
    "id": "corners",
    "edges": [{"kind": "along", "feature": "body", "axis": "z"}],
    "radius": "radius",
}


@pytest.mark.parametrize(
    ("text", "rounded"),
    [
        ("a cube with 35 mm sides", False),
        ("a cube with 35 mm sides and rounded edges", True),
        ("Ein Würfel mit 35 mm und abgerundeten Kanten", True),
        ('קובייה 35 מ"מ עם פינות מעוגלות', True),
    ],
)
def test_corners_are_only_rounded_when_someone_asks(text: str, rounded: bool) -> None:
    parts = draft([CUBE, ROUND], side=35, radius=5)
    result = ask(text, facts(shape="block"), parts)
    assert result.recipe
    assert ("corners" in {f.id for f in result.recipe.features}) is rounded
    assert ("radius" in result.recipe.values()) is rounded


def test_the_inner_corner_of_a_loaded_part_keeps_its_rounding_and_says_why() -> None:
    hook = DRAFTS["coat_hook"]
    features = Draft.model_validate(hook["draft"]).features
    understood = Understanding(wish="part", shape="hook", task="x")
    kept, reasons = without_decoration(features, understood, "a hook")
    assert any(f.type == "fillet" for f in kept)
    assert reasons


@pytest.mark.parametrize(
    "text",
    ["countersunk M4 holes", "flush screws", "M4 Senkkopf", "versenkte Schrauben", "בורג שקוע"],
)
def test_words_for_sunk_heads(text: str) -> None:
    assert asks_sunk(text)


def test_words_that_ask_for_nothing_extra() -> None:
    for text in ("a round plate with two M4 screw holes", "ein runder Deckel", "מכסה עגול"):
        assert not asks_sunk(text)
        assert not asks_rounding(text)
    assert not asks_hole("plug for a 35 mm hole")
    assert not asks_hole("Stopfen für ein 60 mm Loch")
    assert asks_hole("soap dish with holes in the bottom")


def test_a_repair_never_loses_the_screw_holes() -> None:
    """Holes in the thin edge of a wall once disappeared, and the text still named four."""
    body = {
        "type": "profile",
        "id": "body",
        "shape": "l",
        "width": "width",
        "depth": "depth",
        "height": "height",
        "thickness": "thickness",
    }
    hole = {
        "type": "hole",
        "id": "screw_holes",
        "on": "body.top",
        "at": [["-a", "-a"], ["a", "-a"], ["a", "a"], ["-a", "a"]],
        "diameter": "hole",
        "for_screw": "M5",
    }
    wrong = draft([body, hole], width=60, depth=60, height=45, thickness=5, a=18, hole=5.5)
    four = [{"said": "four M5 screws", "size": "M5", "count": 4}]
    result = ask(
        "bracket for a shelf, four M5 screws", facts(shape="bracket", screws=four), wrong, wrong
    )
    part = built(result)
    assert result.recipe
    (needs,) = result.recipe.requirements.screws
    layout = lay_out(result.recipe)
    assert sum(layout.copies.get(name, 1) for name in needs.holes) == 4
    assert part.measurements
    assert len(part.measurements.holes) == 4


def test_lopsided_holes_are_spread_evenly() -> None:
    three = [{"said": "3 M4 screws", "size": "M4", "count": 3}]
    understood = facts(shape="plate", screws=three)
    spots = positions(
        ask("a plate with 3 M4 screws", understood, wall_plate([-12, 20], [12, 20], [12, 8]))
    )
    assert len(spots) == 3
    assert sum(x for x, _ in spots) == pytest.approx(0, abs=0.1)
    # A triangle is even enough, so it stays as it is.
    triangle = [(-12.0, 20.0), (12.0, 20.0), (0.0, -20.0)]
    kept = positions(
        ask("a plate with 3 M4 screws", understood, wall_plate(*[list(p) for p in triangle]))
    )
    middle = 30  # of the wall plate
    assert sorted(kept) == [pytest.approx((x, z + middle)) for x, z in sorted(triangle)]
