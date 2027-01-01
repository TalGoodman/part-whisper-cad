"""Measuring: every kind, and sizes that are really wrong must show up as wrong.

The wrong parts are made by changing the finished solid behind the back of the recipe.
"""

import math
from typing import Any

import cadquery as cq
import pytest

from part_whisper.built_part import BuiltPart
from part_whisper.contracts import BuildResult, Measurements
from part_whisper.geometry import build_part, describe
from part_whisper.geometry.build import TrackedPart
from part_whisper.recipe.schema import DimensionRequirement
from tests.geometry.parts import BLOCK, built, codes, example, measured, rows, slider


def read(measure: dict[str, Any], *features: dict[str, Any], value: float = 1) -> float | None:
    part = built(*features, sliders=[slider("size", value, measure)])
    return measured(part)[1].parameters.get("size")


HOLES = {"id": "h", "type": "hole", "on": "body.top", "diameter": 4, "at": [[-12, -5], [12, 5]]}
L_SHAPE = {"id": "p", "type": "profile", "shape": "l", "width": 60, "depth": 40, "height": 50}
L_SHAPE |= {"thickness": 5}


@pytest.mark.parametrize(
    ("measure", "features", "expected"),
    [
        ({"kind": "size", "axis": "x"}, [BLOCK], 40),
        ({"kind": "size", "axis": "y"}, [BLOCK], 30),
        ({"kind": "size", "axis": "z"}, [BLOCK], 20),
        ({"kind": "distance", "between": ["body.left", "body.right"]}, [BLOCK], 40),
        ({"kind": "distance", "between": ["p.bottom", "p.inner_floor"]}, [L_SHAPE], 5),
        ({"kind": "distance", "between": ["p.back", "p.inner_wall"]}, [L_SHAPE], 5),
        ({"kind": "diameter", "feature": "h"}, [BLOCK, HOLES], 4),
        (
            {"kind": "diameter", "feature": "h", "part": "head"},
            [BLOCK, {**HOLES, "style": "countersunk", "head_diameter": 8}],
            8,
        ),
        (
            {"kind": "diameter", "feature": "h", "part": "head"},
            [BLOCK, {**HOLES, "style": "counterbored", "head_diameter": 9, "head_depth": 3}],
            9,
        ),
        (
            {"kind": "diameter", "feature": "rod"},
            [{"id": "rod", "type": "cylinder", "diameter": 12, "length": 5}],
            12,
        ),
        (
            {"kind": "diameter", "feature": "b"},
            [BLOCK, {"id": "b", "type": "boss", "on": "body.top", "diameter": 7, "height": 3}],
            7,
        ),
        (
            {"kind": "radius", "feature": "f"},
            [
                BLOCK,
                {"id": "f", "type": "fillet", "radius": 3}
                | {"edges": [{"kind": "along", "feature": "body", "axis": "z"}]},
            ],
            3,
        ),
        (
            {"kind": "radius", "feature": "c"},
            [
                BLOCK,
                {"id": "c", "type": "chamfer", "size": 2.5}
                | {"edges": [{"kind": "around", "face": "body.top"}]},
            ],
            2.5,
        ),
        ({"kind": "spacing", "feature": "h"}, [BLOCK, HOLES], 26),
        ({"kind": "to_face", "feature": "h", "face": "body.left"}, [BLOCK, HOLES], 8),
        (
            {"kind": "to_face", "feature": "h", "position": 2, "face": "body.back"},
            [BLOCK, HOLES],
            10,
        ),
        ({"kind": "depth", "feature": "h"}, [BLOCK, {**HOLES, "depth": 7}], 7),
        ({"kind": "depth", "feature": "h"}, [BLOCK, HOLES], 20),
        (
            {"kind": "depth", "feature": "h"},
            [
                BLOCK,
                {**HOLES, "depth": 9, "style": "counterbored"}
                | {"head_diameter": 9, "head_depth": 3},
            ],
            9,
        ),
        (
            {"kind": "depth", "feature": "k"},
            [
                BLOCK,
                {"id": "k", "type": "pocket", "on": "body.top", "size": [9, 9], "depth": 6},
            ],
            6,
        ),
        (
            {"kind": "depth", "feature": "s"},
            [
                BLOCK,
                {"id": "s", "type": "slot", "on": "body.left", "length": 9, "width": 4, "depth": 6},
            ],
            6,
        ),
        ({"kind": "count", "feature": "h"}, [BLOCK, HOLES], 2),
    ],
)
def test_every_kind(measure: dict[str, Any], features: list[Any], expected: float) -> None:
    assert read(measure, *features) == pytest.approx(expected, abs=1e-5)


def test_a_pattern_stands_for_what_it_repeats() -> None:
    hole = {**HOLES, "at": [[-12, 0]]}
    row = {"id": "row", "type": "linear_pattern", "of": ["h"], "axis": "x", "count": 3}
    features = [BLOCK, hole, {**row, "spacing": 11}]
    assert read({"kind": "count", "feature": "row"}, *features) == 3
    assert read({"kind": "count", "feature": "h"}, *features) == 3
    spacing = {"kind": "spacing", "feature": "row", "first": 1, "second": 3}
    assert read(spacing, *features) == pytest.approx(22)


# ------------------------------------------------------------------- parts that are wrong


def measured_example(name: str) -> tuple[BuildResult, Measurements]:
    part = build_part(example(name))
    assert isinstance(part, TrackedPart)
    return measured(part)


def changed(part: BuiltPart, solid: Any) -> tuple[BuildResult, Measurements]:
    """The same recipe, but with another solid."""
    solids = solid.Solids()
    assert len(solids) == 1
    assert isinstance(part, TrackedPart)
    part.solid = solids[0]
    result = describe(part)
    assert result.measurements is not None
    return result, result.measurements


def plug(x: float, z: float, diameter: float) -> cq.Solid:
    """Fills a screw hole of the bracket, whose wall lies between y = 20 and 25."""
    return cq.Solid.makeCylinder(diameter / 2, 5, cq.Vector(x, 20, z), cq.Vector(0, 1, 0))


def test_a_hole_that_is_missing_shows_up() -> None:
    part = build_part(example("wall_bracket"))
    result, now = changed(part, part.solid.fuse(plug(18, 50, 4.5)).clean())
    assert len(now.holes) == 1
    row = rows(result)["screws_1"]
    assert row.status == "not_met"
    assert row.got == "1 hole of 4.5 mm"
    assert row.measured == 1
    assert "1 hole is missing" in (row.detail or "")
    assert {"missing_copies", "not_measured"} <= codes(result)
    assert "hole_edge" not in now.parameters


def test_all_holes_missing() -> None:
    part = build_part(example("wall_bracket"))
    solid = part.solid.fuse(plug(18, 50, 4.5), plug(-18, 50, 4.5)).clean()
    result, now = changed(part, solid)
    assert now.holes == []
    assert rows(result)["screws_1"].status == "not_met"
    assert rows(result)["screws_1"].got == "No hole found"
    assert "screw_room_1" not in rows(result)
    assert "hole_diameter" not in now.parameters


def test_a_hole_with_a_wrong_diameter_shows_up() -> None:
    part = build_part(example("wall_bracket"))
    filled = part.solid.fuse(plug(18, 50, 4.5)).clean()
    result, now = changed(part, filled.cut(plug(18, 50, 3)))
    assert sorted(hole.diameter for hole in now.holes) == pytest.approx([3, 4.5])
    assert now.parameters["hole_diameter"] == pytest.approx(3)
    row = rows(result)["screws_1"]
    assert row.status == "not_met"
    assert row.got == "1 hole of 4.5 mm, 1 hole of 3 mm"
    assert "size_differs" in codes(result)


@pytest.mark.parametrize(("goal", "status"), [("at_least", "not_met"), ("at_most", "met")])
def test_the_worst_copy_counts_for_a_limit(goal: str, status: str) -> None:
    recipe = example("wall_bracket")
    measure = {"kind": "diameter", "feature": "screw_holes"}
    wanted = {"label": "Hole", "measure": measure, goal: 4.5}
    recipe.requirements.dimensions = [DimensionRequirement.model_validate(wanted)]
    part = build_part(recipe)
    filled = part.solid.fuse(plug(-18, 50, 4.5)).clean()
    result, _ = changed(part, filled.cut(plug(-18, 50, 3)))
    assert rows(result)["dimension_1"].status == status


def test_a_hole_in_a_wrong_place_shows_up() -> None:
    part = build_part(example("wall_bracket"))
    filled = part.solid.fuse(plug(18, 50, 4.5)).clean()
    _, now = changed(part, filled.cut(plug(16, 51, 4.5)))
    assert now.parameters["hole_edge"] == pytest.approx(14)
    assert now.parameters["hole_diameter"] == pytest.approx(4.5)


def test_an_extra_hole_is_found_too() -> None:
    part = build_part(example("wall_bracket"))
    _, now = changed(part, part.solid.cut(plug(0, 40, 8)))
    assert len(now.holes) == 3
    extra = next(hole for hole in now.holes if hole.diameter > 5)
    assert extra.feature == ""
    assert extra.through


def test_a_wall_that_is_too_thin_shows_up() -> None:
    part = build_part(example("wall_bracket"))
    slab = cq.Solid.makeBox(200, 200, 1.5, cq.Vector(-100, -100, 0))
    result, now = changed(part, part.solid.cut(slab))
    assert now.parameters["thickness"] == pytest.approx(3.5)
    assert now.parameters["height"] == pytest.approx(58.5)
    assert now.size[2] == pytest.approx(58.5)
    assert "size_differs" in codes(result)


STEPS = {"id": "low", "type": "block", "size": [20, 20, 5]}
HIGH = {"id": "high", "type": "block", "size": [20, 20, "gap + 5"], "at": [20, 0, 0]}


@pytest.mark.parametrize("names", [["low.top", "high.top"], ["high.top", "low.top"]])
def test_the_distance_of_two_faces_that_look_in_the_same_direction(names: list[str]) -> None:
    """Like the two pegs of the pegboard hook: from one upper side to the other."""
    sliders = [slider("gap", 7.5, {"kind": "distance", "between": names}, source="user")]
    part = built(STEPS, HIGH, sliders=sliders)
    result, now = measured(part)
    assert now.parameters["gap"] == pytest.approx(7.5)
    line = next(line for line in result.dimensions if line.parameter == "gap")
    assert math.dist(line.start, line.end) == pytest.approx(7.5)
    assert rows(result)["parameter_gap"].status == "met"

    cut = cq.Solid.makeBox(20, 20, 2, cq.Vector(10, -10, 10.5))
    result, now = changed(part, part.solid.cut(cut))
    assert now.parameters["gap"] == pytest.approx(5.5)
    assert rows(result)["parameter_gap"].status == "not_met"


def test_peg_spacing_and_knob_diameter_of_the_examples() -> None:
    for name, slider_name, value in (("pegboard_hook", "spacing", 25.4), ("knob", "diameter", 40)):
        result, now = measured_example(name)
        assert now.parameters[slider_name] == pytest.approx(value)
        assert rows(result)[f"parameter_{slider_name}"].status == "met"


def test_a_wrong_locked_size_is_not_met() -> None:
    sliders = [slider("width", 40, {"kind": "size", "axis": "x"}, source="user")]
    part = built({**BLOCK, "size": ["width + 0.2", 30, 20]}, sliders=sliders)
    row = rows(describe(part))["parameter_width"]
    assert (row.status, row.got, row.target) == ("not_met", "40.2 mm", 40)
    assert "0.2 mm" in (row.detail or "")


def test_a_plain_built_part_is_measured_as_well() -> None:
    """The checks may hand over a BuiltPart without the record of the build."""
    part = build_part(example("wall_bracket"))
    plain = BuiltPart(part.recipe, part.recipe_hash, part.solid, part.named_faces)
    assert describe(plain).measurements == describe(part).measurements


# ------------------------------------------------------------------- holes


def test_holes_are_described_from_the_solid() -> None:
    part = built(
        BLOCK,
        {"id": "a", "type": "hole", "on": "body.top", "diameter": 4, "depth": 8, "at": [[-10, 0]]}
        | {"style": "countersunk", "head_diameter": 9},
        {"id": "b", "type": "hole", "on": "body.left", "diameter": 3, "at": [[10, -5]]},
    )
    holes = {hole.feature: hole for hole in measured(part)[1].holes}
    assert holes["a"].position == pytest.approx((-10, 0, 20))
    assert holes["a"].axis == (0, 0, -1)
    assert holes["a"].head_diameter == pytest.approx(9)
    assert holes["a"].depth == pytest.approx(8)
    assert not holes["a"].through
    assert holes["b"].through
    assert holes["b"].head_diameter is None
    assert holes["b"].depth == pytest.approx(40)


def test_a_rounded_inner_corner_is_not_a_hole() -> None:
    edges = [{"kind": "between", "faces": ["p.inner_floor", "p.inner_wall"]}]
    part = built(L_SHAPE, {"id": "f", "type": "fillet", "edges": edges, "radius": 6})
    assert measured(part)[1].holes == []


def test_a_slot_is_not_a_round_hole() -> None:
    part = built(BLOCK, {"id": "s", "type": "slot", "on": "body.top", "length": 20, "width": 6})
    assert measured(part)[1].holes == []


def test_a_hole_through_two_walls_is_one_position() -> None:
    u_shape = {"id": "u", "type": "profile", "shape": "u", "width": 40, "depth": 30, "height": 30}
    hole = {"id": "h", "type": "hole", "on": "u.left", "diameter": 5, "at": [[0, 5]]}
    sliders = [slider("n", 1, {"kind": "count", "feature": "h"}, unit="count")]
    part = built({**u_shape, "thickness": 4}, hole, sliders=sliders)
    now = measured(part)[1]
    assert now.parameters["n"] == 1
    assert [hole.feature for hole in now.holes] == ["h", "h"]
    assert all(hole.depth == pytest.approx(4) and hole.through for hole in now.holes)


def test_a_hole_that_breaks_through_the_side_is_reported() -> None:
    part = built(BLOCK, {**HOLES, "at": [[19, 0]]})
    assert "open_hole" in codes(describe(part))


# ------------------------------------------------------------------- the rest


def test_a_slider_without_a_matching_face_is_reported() -> None:
    sliders = [slider("gap", 5, {"kind": "distance", "between": ["body.left", "body.top"]})]
    result = describe(built(BLOCK, sliders=sliders))
    assert "not_measured" in codes(result)
    assert "not parallel" in next(p.message for p in result.problems if p.code == "not_measured")


def test_dimension_lines_lie_on_the_part() -> None:
    result = describe(build_part(example("wall_bracket")))
    lines = {line.parameter: line for line in result.dimensions}
    sliders = example("wall_bracket").parameters
    assert set(lines) == {p.id for p in sliders if p.measure}
    for line in lines.values():
        assert math.dist(line.start, line.end) == pytest.approx(line.measured, abs=1e-4)
        assert math.hypot(*line.offset_direction) == pytest.approx(1)
        assert line.faces
    assert set(lines["thickness"].faces) == {"body.bottom", "body.inner_floor"}
    assert lines["hole_diameter"].kind == "diameter"
    assert lines["hole_diameter"].faces == ["screw_holes.wall"]


def test_the_outer_size_ignores_the_triangles_of_the_view() -> None:
    """Regression: the box around a meshed round part was up to 0.3 mm too large."""
    part = built({"id": "rod", "type": "cylinder", "diameter": 40, "length": 10})
    for _ in range(2):
        assert measured(part)[1].size == pytest.approx((40, 40, 10), abs=1e-5)


def test_measuring_twice_gives_the_same() -> None:
    part = build_part(example("electronics_box"))
    assert describe(part) == describe(part)


def test_a_reduced_rounding_is_measured_with_its_real_size() -> None:
    edges = [{"kind": "along", "feature": "body", "axis": "z"}]
    sliders = [slider("r", 40, {"kind": "radius", "feature": "f"})]
    part = built(
        BLOCK, {"id": "f", "type": "fillet", "edges": edges, "radius": "r"}, sliders=sliders
    )
    value = measured(part)[1].parameters["r"]
    assert 13 < value < 15
    assert f"{value:.2f}".rstrip("0") in part.problems[0].message
