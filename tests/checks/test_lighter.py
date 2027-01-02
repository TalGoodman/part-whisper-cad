"""The search for a lighter part. It may only return what passes every check again."""

from __future__ import annotations

from collections.abc import Callable
from types import ModuleType, SimpleNamespace
from typing import Any

import cadquery as cq
import pytest

from part_whisper.checks import lighter, make_lighter, run_checks, weight_g, words
from part_whisper.checks.lighter import describe_changes, wall_sliders, with_values
from part_whisper.contracts import CheckSettings, LighterResult, PrinterSettings
from part_whisper.recipe.schema import Recipe
from tests.checks.parts import (
    BRACKET_FACES,
    BuiltPart,
    block_faces,
    built,
    change,
    example_recipe,
    plane,
    simple_recipe,
)
from tests.checks.test_run import BANNED

LOAD: dict[str, Any] = {"force_n": 20, "area": "whole_face", "constant": False}


def search(recipe: Recipe, build: Callable[[Recipe], BuiltPart], **settings: Any) -> LighterResult:
    return make_lighter(recipe, CheckSettings(**settings), build, lambda share, text: None)


def shelf(force: float = 20, **requirements: Any) -> Recipe:
    """A board of 60 x 20 x 10 mm that is held at its left end."""
    return simple_recipe(
        "Shelf", (60, 20, 10), **({"load": LOAD | {"force_n": force}} | requirements)
    )


def build_shelf(recipe: Recipe) -> BuiltPart:
    """Understands the block, and recesses in its top and bottom."""
    values = recipe.values()
    size = (values["length"], values["depth"], values["thickness"])
    solid = cq.Workplane("XY").box(*size, centered=(True, True, False))
    for feature in recipe.features[1:]:
        assert feature.type == "pocket"
        assert not isinstance(feature.depth, str)
        x, y = (float(v) for v in feature.size)
        cut = cq.Workplane("XY").box(x, y, feature.depth, centered=(True, True, False))
        top = feature.on == "body.top"
        solid = solid.cut(cut.translate((0, 0, size[2] - feature.depth if top else 0)))
    return built(recipe, solid.val(), block_faces(size))


def test_a_thinner_board_is_found() -> None:
    recipe = shelf()
    result = search(recipe, build_shelf)
    assert result.found
    assert result.recipe is not None
    assert result.after_g is not None
    assert result.before_g == pytest.approx(weight_g(12000, "PLA"), abs=0.01)
    assert result.after_g < 0.8 * result.before_g
    # Only the thickness was changed. Length and depth are sizes, not walls.
    after = result.recipe.values()
    assert after["thickness"] < 10
    assert (after["length"], after["depth"]) == (60, 20)
    # What comes out passes the same checks, and its real weight is what was promised.
    part = build_shelf(result.recipe)
    assert weight_g(part.solid.Volume(), "PLA") == pytest.approx(result.after_g, abs=0.01)
    checked = run_checks(part, CheckSettings(), lambda share, text: None)
    assert checked.stress.verdict == "looks_ok"
    assert not checked.stress.uncertain
    assert checked.printing.status == "ok"
    assert 1 <= result.passed <= result.tried
    assert any("Thickness" in text for text in result.changes)
    for text in (result.explanation, *result.changes):
        assert not BANNED.search(text)
    assert "instead of" in result.explanation
    assert "bends" in result.explanation


def test_nothing_lighter_passes() -> None:
    """This board has hardly more than the wanted factor."""
    checked = run_checks(build_shelf(shelf(20)), CheckSettings(), lambda share, text: None)
    assert checked.stress.safety_factor is not None
    recipe = shelf(round(20 * checked.stress.safety_factor / 3.03, 2))
    result = search(recipe, build_shelf)
    assert not result.found
    assert result.recipe is None
    assert result.after_g is None
    assert result.explanation.startswith("No lighter version passes")
    assert result.tried > 0


@pytest.mark.parametrize("source", ["user", "standard"])
def test_sizes_of_the_user_and_of_screws_stay(source: Any) -> None:
    recipe = shelf()
    recipe.parameters[2].source = source
    assert wall_sliders(recipe) == []
    result = search(recipe, build_shelf)
    if result.recipe is not None:  # a recess may still save weight
        assert result.recipe.values() == recipe.values()
        assert all("Recess" in text for text in result.changes)


def test_gaps_are_not_walls() -> None:
    """The thickness of the board behind a pegboard hook is not a wall of the hook."""
    assert [s.id for s in wall_sliders(example_recipe("pegboard_hook"))] == [
        "thickness",
        "plate",
        "tip",
    ]
    assert [s.id for s in wall_sliders(example_recipe("wall_bracket"))] == [
        "thickness",
        "rib_thickness",
    ]
    assert "post_diameter" not in [s.id for s in wall_sliders(example_recipe("electronics_box"))]


def test_no_search_without_a_rating() -> None:
    for recipe, text in (
        (shelf(special_use="climbing"), "does not rate"),
        (shelf(load=None), "could not be checked"),
        (shelf(300), "even weaker"),
    ):
        result = search(recipe, build_shelf)
        assert not result.found
        assert result.tried == 0
        assert result.before_g == pytest.approx(14.88, abs=0.01)
        assert text in result.explanation


def test_a_part_that_can_not_be_built_gives_a_message() -> None:
    def broken(_: Recipe) -> BuiltPart:
        raise ValueError("C:/secret/file.py")

    result = search(shelf(), broken)
    assert not result.found
    assert "can't be built" in result.explanation
    assert "secret" not in result.explanation


def test_versions_that_can_not_be_built_are_skipped() -> None:
    def picky(recipe: Recipe) -> BuiltPart:
        if recipe.values()["thickness"] < 7.5:
            raise ValueError("too thin")
        return build_shelf(recipe)

    result = search(shelf(), picky)
    assert result.found
    assert result.recipe is not None
    assert result.recipe.values()["thickness"] >= 7.5


def test_a_requirement_that_was_met_stays_met(geometry: ModuleType) -> None:
    """The geometry code measures the sizes that the user asked for."""

    def describe(part: BuiltPart) -> Any:
        height = part.solid.BoundingBox().zlen
        row = SimpleNamespace(id="height", status="met" if height >= 8.9 else "not_met")
        return SimpleNamespace(rows=[row])

    geometry.describe = describe  # type: ignore[attr-defined]
    result = search(shelf(), build_shelf)
    assert result.recipe is None or result.recipe.values()["thickness"] >= 8.9


def test_the_wall_for_the_printer_is_respected() -> None:
    result = search(shelf(0.5), build_shelf, printer=PrinterSettings(min_wall_mm=6))
    assert result.recipe is not None
    assert result.recipe.values()["thickness"] >= 6


def test_a_stopped_search_ends_at_once() -> None:
    class Stop(Exception):
        pass

    seen: list[str] = []

    def progress(_: float, text: str) -> None:
        seen.append(text)
        if text.startswith("Trying version 2"):
            raise Stop

    with pytest.raises(Stop):
        make_lighter(shelf(), CheckSettings(), build_shelf, progress)
    assert seen[-1] == "Trying version 2"


def test_changes_are_told_in_plain_words() -> None:
    before = example_recipe("wall_bracket")
    after = with_values(before, {"thickness": 4.5})
    assert describe_changes(before, after) == ["Thickness: 4.5 mm instead of 5 mm"]
    data = after.model_dump(mode="json")
    data["features"][1]["legs"] = [20, 30]
    pocket = {"id": "saving_1", "type": "pocket", "on": "rib.side_high", "size": [12, 10.5]}
    data["features"].append(pocket | {"depth": 6})
    assert describe_changes(before, Recipe.model_validate(data)) == [
        "Thickness: 4.5 mm instead of 5 mm",
        "Smaller rib",
        "Opening of 12 x 10.5 mm in the rib",
    ]


# --------------------------------------------------------------------------- the bracket


def build_bracket(recipe: Recipe) -> BuiltPart:
    """The example bracket with any thickness, without recesses."""
    v = recipe.values()
    width, height, depth = v["width"], v["height"], v["depth"]
    t, rib, hole = v["thickness"], v["rib_thickness"], v["hole_diameter"]
    if len(recipe.features) > 3:
        raise ValueError("no recesses in this test")
    legs = 1.0
    if isinstance(recipe.features[1].legs[0], str) and "*" in recipe.features[1].legs[0]:  # type: ignore[union-attr]
        legs = float(recipe.features[1].legs[0].rsplit("*", 1)[1])  # type: ignore[union-attr]
    back = depth / 2
    solid = (
        cq.Workplane("YZ", origin=(-width / 2, 0, 0))
        .polyline([(-back, 0), (back, 0), (back, height), (back - t, height), (back - t, t)])
        .lineTo(-back, t)
        .close()
        .extrude(width)
    )
    reference = example_recipe("wall_bracket").features[1]
    assert reference.type == "rib"
    along, up = (_legs(reference.legs, v)[i] * legs for i in (0, 1))
    stiffener = (
        cq.Workplane("YZ", origin=(-width / 2, 0, 0))
        .polyline([(back - t, t), (back - t - along, t), (back - t, t + up)])
        .close()
        .extrude(rib)
    )
    solid = solid.union(stiffener)
    for side in (-1, 1):
        x, z = side * (width / 2 - v["hole_edge"]), height - v["hole_top"]
        pin = cq.Workplane("XZ", origin=(x, back + 1, z)).circle(hole / 2).extrude(t + 2)
        solid = solid.cut(pin)
    names = BRACKET_FACES | {
        "body.inner_floor": plane("z", t, 1),
        "body.inner_wall": plane("y", back - t, -1),
        "rib.side_high": plane("x", -width / 2 + rib, 1),
    }
    del names["rib.slope"]
    return built(recipe, solid.clean().val(), names)


def _legs(legs: Any, values: dict[str, float]) -> tuple[float, float]:
    """Only understands "name", "name - name" and numbers."""

    def size(text: Any) -> float:
        if not isinstance(text, str):
            return float(text)
        first, *others = text.split(" - ")
        return values[first] - sum(values[o] if o in values else float(o) for o in others)

    return size(legs[0]), size(legs[1])


@pytest.mark.slow
def test_the_bracket_gets_lighter() -> None:
    recipe = change(example_recipe("wall_bracket"))
    recipe.parameter("rib_thickness").source = "user"  # one slider less keeps the test short
    result = search(recipe, build_bracket)
    assert result.found, result.explanation
    assert result.recipe is not None
    assert result.after_g is not None
    assert result.before_g == pytest.approx(43.2, abs=0.2)
    assert result.after_g < 0.95 * result.before_g
    checked = run_checks(build_bracket(result.recipe), CheckSettings(), lambda share, text: None)
    assert checked.stress.verdict == "looks_ok"
    assert {row.status for row in checked.rows} == {"met"}
    # The wall with the screws keeps at least 80% of its thickness.
    assert result.recipe.values()["thickness"] >= lighter.HELD_WALL_SHARE * 5
    assert result.recipe.values()["hole_diameter"] == 4.5
    assert result.recipe.values()["rib_thickness"] == 5
    assert words.length_text(5, recipe) in " ".join(result.changes)


def crossed(recipe: Recipe) -> BuiltPart:
    """Two upright walls that cross, 120 mm high. Thin ones stand on a very small foot."""
    values = recipe.values()
    wing, wall, height = (values[name] for name in ("length", "depth", "thickness"))
    one = cq.Workplane("XY").box(wing, wall, height, centered=(True, True, False))
    other = cq.Workplane("XY").box(wall, wing, height, centered=(True, True, False))
    faces = {"body.bottom": plane("z", 0, -1), "body.top": plane("z", height, 1)}
    return built(recipe, one.union(other).val(), faces)


def post(wall: float, force: float, thinnest: float = 2) -> Recipe:
    """Only the thickness of its walls may change."""
    recipe = simple_recipe("Post", (30, wall, 120), load=LOAD | {"force_n": force})
    faces = {"fixed": ["body.bottom"], "load": ["body.top"]}
    recipe = recipe.model_copy(update={"faces": type(recipe.faces).model_validate(faces)})
    parameters = [
        p.model_copy(update={"label": "Wall", "source": "assumed", "min": thinnest, "max": 12})
        if p.id == "depth"
        else p.model_copy(update={"source": "user"})
        for p in recipe.parameters
    ]
    return recipe.model_copy(update={"parameters": parameters})


def falls(recipe: Recipe) -> bool:
    checked = run_checks(crossed(recipe), CheckSettings(), lambda share, text: None)
    chosen = next(d for d in checked.printing.directions if d.id == checked.printing.chosen)
    return chosen.could_fall


def test_a_lighter_part_must_not_fall_over() -> None:
    """The printer would knock it over, so the weight that is saved helps nobody."""
    recipe = post(7, 50)
    assert not falls(recipe)
    result = search(recipe, crossed)
    assert not falls(result.recipe if result.recipe is not None else recipe)


def test_a_part_that_could_fall_over_already_may_get_lighter() -> None:
    """The user has read the warning before, and it stays."""
    recipe = post(5, 5, thinnest=4)
    assert falls(recipe)
    result = search(recipe, crossed)
    assert result.found, result.explanation
    assert result.recipe is not None
    assert falls(result.recipe)
