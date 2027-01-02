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
SLOT = {"id": "s", "type": "slot", "on": "body.top", "length": 20, "width": 6}
POCKET = {"id": "k", "type": "pocket", "on": "body.top", "size": [24, 12], "depth": 8}
POSTS = {"id": "b", "type": "boss", "on": "body.top", "at": [[-10, 0], [10, 0]], "diameter": 8}
POSTS |= {"height": 6, "hole_diameter": 3, "hole_depth": 5}
L_SHAPE = {"id": "p", "type": "profile", "shape": "l", "width": 60, "depth": 40, "height": 50}
L_SHAPE |= {"thickness": 5}
RIB = {"id": "r", "type": "rib", "between": ["p.inner_floor", "p.inner_wall"], "legs": [20, 30]}
RIB |= {"thickness": 4}
LEG = {"kind": "leg", "feature": "r"}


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
        ({"kind": "extent", "feature": "s"}, [BLOCK, SLOT], 20),
        ({"kind": "extent", "feature": "s", "direction": "width"}, [BLOCK, SLOT], 6),
        ({"kind": "extent", "feature": "s"}, [BLOCK, {**SLOT, "length": 6}], 6),
        ({"kind": "extent", "feature": "k"}, [BLOCK, POCKET], 24),
        ({"kind": "extent", "feature": "k", "direction": "width"}, [BLOCK, POCKET], 12),
        ({"kind": "extent", "feature": "k"}, [BLOCK, {**POCKET, "corner_radius": 6}], 24),
        (LEG, [L_SHAPE, RIB], 20),
        ({**LEG, "along": "second"}, [L_SHAPE, RIB], 30),
        (LEG, [L_SHAPE, {**RIB, "offset": -28}], 20),
        (LEG, [L_SHAPE, {**RIB, "legs": [35, 45]}], 35),
        ({**LEG, "along": "second"}, [L_SHAPE, {**RIB, "legs": [35, 45]}], 45),
        ({"kind": "diameter", "feature": "b", "part": "hole"}, [BLOCK, POSTS], 3),
        ({"kind": "diameter", "feature": "b"}, [BLOCK, POSTS], 8),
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


# ------------------------------------------------------------------- slots, pockets, posts

LENGTH = {"kind": "extent", "feature": "s"}
WIDTH = {"kind": "extent", "feature": "s", "direction": "width"}
POST_HOLE = {"kind": "diameter", "feature": "b", "part": "hole"}


def with_size(measure: dict[str, Any], value: float, *features: dict[str, Any]) -> TrackedPart:
    """A part with one size that the user gave."""
    return built(*features, sliders=[slider("size", value, measure, source="user")])


def box(x: float, y: float, z: float, *corner: float) -> cq.Solid:
    return cq.Solid.makeBox(x, y, z, cq.Vector(*corner))


@pytest.mark.parametrize("angle", [0, 30, 90, 135, -20])
def test_a_slot_at_an_angle(angle: float) -> None:
    for measure, expected, turn in ((LENGTH, 20, 0), (WIDTH, 6, 90)):
        part = with_size(measure, expected, BLOCK, {**SLOT, "angle": angle, "at": [[2, 1]]})
        result, now = measured(part)
        assert now.parameters["size"] == pytest.approx(expected, abs=1e-5)
        assert rows(result)["parameter_size"].status == "met"
        line = result.dimensions[0]
        assert line.faces == ["s.wall"]
        assert line.offset_direction == (0, 0, 1)
        start, end = cq.Vector(*line.start), cq.Vector(*line.end)
        assert ((start + end) * 0.5).toTuple() == pytest.approx((2, 1, 20), abs=1e-5)
        way = math.radians(angle + turn)
        along = cq.Vector(math.cos(way), math.sin(way), 0) * expected
        assert (end - start).cross(along).Length == pytest.approx(0, abs=1e-3)


def test_slots_that_are_repeated() -> None:
    small = {**SLOT, "length": 9, "width": 3, "angle": 25, "at": [[-12, 6]]}
    mirror = {"id": "twin", "type": "mirror", "of": ["s"], "plane": "yz"}
    row = {"id": "row", "type": "linear_pattern", "of": ["s"], "axis": "y", "count": 2}
    part = with_size({**LENGTH, "feature": "row"}, 9, BLOCK, small, mirror, {**row, "spacing": -10})
    assert measured(part)[1].parameters["size"] == pytest.approx(9)
    # One of the four is changed: a pillar fills 2 mm at one end of the mirrored slot.
    low_end = cq.Vector(12 + 4.5 * math.cos(math.radians(25)), 6 - 4.5 * math.sin(math.radians(25)))
    filler = cq.Solid.makeCylinder(2, 20, cq.Vector(low_end.x, low_end.y, 0))
    result, now = changed(part, part.solid.fuse(filler).clean())
    assert now.parameters["size"] == pytest.approx(7, abs=0.01)
    assert rows(result)["parameter_size"].status == "not_met"


@pytest.mark.parametrize(
    ("measure", "value", "cutter", "expected"),
    [
        (LENGTH, 20, box(8, 6, 30, 5, -3, -1), 23),
        (LENGTH, 20, cq.Solid.makeCylinder(3, 30, cq.Vector(9, 0, -1)), 22),
        (WIDTH, 6, box(14, 7, 30, -7, -3, -1), 7),
        (WIDTH, 6, box(2, 2, 30, -1, 2, -1), 7),
    ],
    ids=["longer", "longer with a round end", "wider", "a notch in one side"],
)
def test_a_slot_that_is_too_large(
    measure: dict[str, Any], value: float, cutter: cq.Solid, expected: float
) -> None:
    part = with_size(measure, value, BLOCK, SLOT)
    result, now = changed(part, part.solid.cut(cutter))
    assert now.parameters["size"] == pytest.approx(expected)
    assert rows(result)["parameter_size"].status == "not_met"
    assert "size_differs" in codes(result)


def test_slots_that_are_different_after_a_cut() -> None:
    """The slot that is farthest from the wanted size counts, no matter which one it is."""
    for y in (-8, 8):
        part = with_size(LENGTH, 20, BLOCK, {**SLOT, "at": [[0, -8], [0, 8]]})
        result, now = changed(part, part.solid.fuse(box(5, 6, 20, 5, y - 3, 0)).clean())
        assert now.parameters["size"] == pytest.approx(15)
        assert rows(result)["parameter_size"].status == "not_met"
        line = result.dimensions[0]
        assert line.start == pytest.approx((-10, y, 20))
        assert line.end == pytest.approx((5, y, 20))


@pytest.mark.parametrize("feature", [SLOT, {**POCKET, "id": "s", "depth": "through"}])
def test_a_slot_or_pocket_that_is_missing(feature: dict[str, Any]) -> None:
    def plug_at(y: float) -> cq.Solid:
        return box(24, 12, 20, -12, y - 6, 0)

    for measure, value in ((LENGTH, 20), (WIDTH, 6)):
        part = with_size(measure, value, BLOCK, feature)
        result, now = changed(part, part.solid.fuse(plug_at(0)).clean())
        row = rows(result)["parameter_size"]
        assert (row.status, row.got) == ("not_met", "Not found")
        assert row.detail == "“s” is not in the finished part."
        assert "size" not in now.parameters
        assert {"missing_copies", "not_measured"} <= codes(result)
        assert result.dimensions == []

    part = with_size(
        LENGTH, 20, {**BLOCK, "size": [40, 60, 20]}, {**feature, "at": [[0, -9], [0, 9]]}
    )
    result, _ = changed(part, part.solid.fuse(plug_at(9)).clean())
    row = rows(result)["parameter_size"]
    assert row.status == "not_met"
    assert row.detail == "The finished part has only 1 of 2 “s”."


def test_what_stands_in_a_pocket_does_not_change_its_size() -> None:
    pocket = {**POCKET, "id": "s"}
    post = {"id": "post", "type": "boss", "on": "s.bottom", "diameter": 6, "height": 8}
    cable = {"id": "cable", "type": "hole", "on": "body.right", "diameter": 6, "at": [[0, 6]]}
    for more in (post, cable):
        assert read(LENGTH, BLOCK, pocket, more) == pytest.approx(24)
        assert read(WIDTH, BLOCK, pocket, more) == pytest.approx(12)
    crossing = {**SLOT, "id": "other", "length": 14, "angle": 90}
    assert read(LENGTH, BLOCK, SLOT, crossing) == pytest.approx(20)
    assert read(WIDTH, BLOCK, SLOT, crossing) == pytest.approx(6)


def test_a_wall_across_a_slot_makes_it_shorter() -> None:
    wall = {"id": "wall", "type": "block", "size": [1, 10, 20], "at": [2.5, 0, 0]}
    part = with_size(LENGTH, 20, BLOCK, SLOT, wall)
    result, now = measured(part)
    assert now.parameters["size"] == pytest.approx(12)
    assert rows(result)["parameter_size"].status == "not_met"


def test_a_pocket_beside_a_wall() -> None:
    """The side of the pocket and the wall of the profile are one large face."""
    floor = {"id": "s", "type": "pocket", "on": "p.inner_floor", "size": [20, 10], "depth": 3}
    features = (L_SHAPE, {**floor, "at": [[4, 12.5]]})
    assert read(LENGTH, *features) == pytest.approx(20)
    assert read(WIDTH, *features) == pytest.approx(10)


def test_a_slot_through_both_walls_of_a_box() -> None:
    shell = {"id": "shell", "type": "hollow", "wall": 2, "open": ["body.top"]}
    slot = {**SLOT, "on": "body.right", "length": 10, "width": 4}
    part = with_size(LENGTH, 10, BLOCK, shell, slot)
    assert measured(part)[1].parameters["size"] == pytest.approx(10)
    # The far wall counts too: its slot is 3 mm longer now.
    result, now = changed(part, part.solid.cut(box(4, 5, 4, -21, 3, 8)))
    assert now.parameters["size"] == pytest.approx(13)
    assert rows(result)["parameter_size"].status == "not_met"


def test_a_slot_that_is_open_at_the_edge_ends_there() -> None:
    assert read(LENGTH, BLOCK, {**SLOT, "at": [[18, 0]]}) == pytest.approx(12)
    assert read(WIDTH, BLOCK, {**SLOT, "at": [[18, 0]]}) == pytest.approx(6)


def test_a_slot_that_runs_into_a_hole_has_no_clear_length() -> None:
    hole = {"id": "h", "type": "hole", "on": "body.top", "diameter": 9, "at": [[9, 0]]}
    part = with_size(LENGTH, 20, BLOCK, SLOT, hole)
    wanted = {"label": "Slot", "measure": LENGTH, "at_least": 20}
    part.recipe.requirements.dimensions = [DimensionRequirement.model_validate(wanted)]
    table = rows(describe(part))
    for name in ("parameter_size", "dimension_1"):
        assert (table[name].status, table[name].got) == ("could_not_check", "Not measured")
        assert "runs into another opening" in (table[name].detail or "")
    assert read(WIDTH, BLOCK, SLOT, hole) == pytest.approx(6)


def test_only_slots_and_pockets_have_a_length() -> None:
    part = with_size({**LENGTH, "feature": "h"}, 20, BLOCK, HOLES)
    assert rows(describe(part))["parameter_size"].detail == "“h” is not a slot or a pocket."


def test_the_hole_in_a_post() -> None:
    def core(x: float, diameter: float) -> cq.Solid:
        return cq.Solid.makeCylinder(diameter / 2, 5, cq.Vector(x, 0, 21))

    part = with_size(POST_HOLE, 3, BLOCK, POSTS)
    result, now = measured(part)
    assert now.parameters["size"] == pytest.approx(3)
    assert rows(result)["parameter_size"].status == "met"
    line = result.dimensions[0]
    assert (line.kind, line.faces, line.offset_direction) == ("diameter", ["b.hole"], (0, 0, 1))
    assert line.start == pytest.approx((-11.5, 0, 26))
    assert line.end == pytest.approx((-8.5, 0, 26))

    whole = part.solid
    result, now = changed(part, whole.cut(core(10, 3.6)))
    assert now.parameters["size"] == pytest.approx(3.6)
    assert rows(result)["parameter_size"].status == "not_met"

    result, now = changed(part, whole.fuse(core(10, 3)).clean())
    row = rows(result)["parameter_size"]
    assert (row.status, row.got) == ("not_met", "Not found")
    assert row.detail == "The finished part has only 1 of 2 holes in “b”."


def test_a_post_without_a_hole() -> None:
    plain = {key: value for key, value in POSTS.items() if not key.startswith("hole")}
    for feature in (plain, {**SLOT, "id": "b"}):
        row = rows(describe(with_size(POST_HOLE, 3, BLOCK, feature)))["parameter_size"]
        assert row.status == "not_met"
        assert row.detail == "There is no hole in the centre of “b”."


def test_the_length_of_a_rib() -> None:
    part = with_size(LEG, 20, L_SHAPE, RIB)
    result, now = measured(part)
    assert now.parameters["size"] == pytest.approx(20)
    assert rows(result)["parameter_size"].status == "met"
    line = result.dimensions[0]
    assert (line.kind, line.faces) == ("linear", ["r.slope"])
    assert (line.start, line.end) == ((2, 15, 5), (2, -5, 5))

    # A rib that came out smaller is noticed, also when only the recipe was changed by a search.
    smaller = with_size(LEG, 20, L_SHAPE, {**RIB, "legs": [16, 24]})
    row = rows(describe(smaller))["parameter_size"]
    assert (row.status, row.got) == ("not_met", "16 mm")
    other = with_size(LEG, 20, L_SHAPE, {**RIB, "legs": [18, 27]})
    result, now = changed(part, other.solid)
    assert rows(result)["parameter_size"].status == "not_met"


def test_a_rib_that_is_gone_or_cut_has_no_length() -> None:
    part = with_size(LEG, 20, L_SHAPE, RIB)
    whole = part.solid
    result, _ = changed(part, built(L_SHAPE).solid)
    row = rows(result)["parameter_size"]
    assert (row.status, row.got) == ("not_met", "Not found")

    result, _ = changed(part, whole.cut(box(10, 6, 20, -5, -8, 5)))
    row = rows(result)["parameter_size"]
    assert (row.status, row.got) == ("could_not_check", "Not measured")
    assert "one of its ends is cut off" in (row.detail or "")

    row = rows(describe(with_size({**LEG, "feature": "p"}, 20, L_SHAPE, RIB)))["parameter_size"]
    assert row.detail == "“p” is not a rib."


def test_every_copy_of_a_rib_is_measured() -> None:
    copies = {"id": "m", "type": "mirror", "of": ["r"], "plane": "xz"}
    upright = {**RIB, "between": ["p.floor_front", "p.wall_front"], "legs": [12, 30]}
    part = with_size(LEG, 12, {**L_SHAPE, "shape": "t"}, upright, copies)
    assert measured(part)[1].parameters["size"] == pytest.approx(12)
    assert part.solid.Volume() == pytest.approx(60 * (40 + 45) * 5 + 2 * 12 * 30 / 2 * 4)
    one = with_size(LEG, 12, {**L_SHAPE, "shape": "t"}, upright)
    row = rows(changed(part, one.solid)[0])["parameter_size"]
    assert row.detail == "The finished part has only 1 of 2 “r”."

    same = {"id": "m", "type": "mirror", "of": ["r"], "plane": "yz"}
    assert read(LEG, L_SHAPE, RIB, same) == pytest.approx(20)


@pytest.mark.parametrize("width", [6, 12, 20])
def test_the_cable_opening_of_the_electronics_box(width: float) -> None:
    part = build_part(example("electronics_box", cable_width=width))
    assert isinstance(part, TrackedPart)
    result, now = measured(part)
    assert now.parameters["cable_width"] == pytest.approx(width)
    assert any(line.parameter == "cable_width" for line in result.dimensions)
    assert result.problems == []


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


RING = {"id": "body", "type": "cylinder", "diameter": 24, "length": 20}
ROD_HOLE = {"id": "rod_hole", "type": "hole", "on": "body.top", "diameter": 16}
MOUTH = {"id": "mouth", "type": "block", "operation": "cut", "size": [12, 16, 20]}


def test_the_mouth_of_a_clip_is_not_reported() -> None:
    assert "open_hole" not in codes(describe(built(RING, ROD_HOLE, {**MOUTH, "at": [0, -12, 0]})))


def test_an_opening_on_another_side_than_the_mouth_is_reported() -> None:
    hole = {**ROD_HOLE, "diameter": 8, "at": [[17, 0]]}
    mouth = {**MOUTH, "size": [10, 4, 20], "at": [10, 0, 0]}
    assert "open_hole" in codes(describe(built(BLOCK, hole, mouth)))


def test_a_cut_through_the_side_of_a_screw_hole_is_reported() -> None:
    screw = {**ROD_HOLE, "diameter": 9, "for_screw": "M8"}
    mouth = {**MOUTH, "size": [6, 16, 20], "at": [0, -12, 0]}
    assert "open_hole" in codes(describe(built(RING, screw, mouth)))


def test_a_hole_that_a_wish_for_screws_names_is_a_screw_hole_too() -> None:
    hole = {**ROD_HOLE, "diameter": 9}
    mouth = {**MOUTH, "size": [6, 16, 20], "at": [0, -12, 0]}
    assert "open_hole" not in codes(describe(built(RING, hole, mouth)))
    wish = {"screws": [{"size": "M8", "count": 1, "holes": ["rod_hole"]}]}
    result = describe(built(RING, hole, mouth, requirements=wish))
    assert "open_hole" in codes(result)
    assert {row.status for row in result.rows if "M8" in row.asked} == {"warning"}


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


def stick_rows(diameter: str = "size + 0.4", **changes: Any) -> set[str]:
    """Rows for the cap of a stick, with a hole that is a little wider."""
    hole = {"id": "h", "type": "hole", "on": "body.top", "diameter": diameter, "at": [[0, 0]]}
    other = {"id": "o", "type": "hole", "on": "body.top", "diameter": 3, "at": [[-15, 7]]}
    size = {**slider("size", 12, None, source="user"), "label": "Stick"}
    part = built(BLOCK, hole, other, sliders=[size])
    wanted = {"label": "Stick", "measure": {"kind": "diameter", "feature": "h"}, "at_least": "size"}
    part.recipe.requirements.dimensions = [DimensionRequirement.model_validate(wanted | changes)]
    return {name for name in rows(describe(part)) if name != "one_solid"}


def test_a_thing_that_fits_is_shown_once_with_the_measured_hole() -> None:
    assert stick_rows() == {"dimension_1"}


@pytest.mark.parametrize(
    "changes",
    [
        {"at_least": 12},
        {"diameter": "size + 2"},
        # This hole has nothing to do with the stick.
        {"measure": {"kind": "diameter", "feature": "o"}, "at_least": None, "at_most": "size"},
        {"measure": {"kind": "distance", "between": ["body.left", "body.right"]}},
    ],
)
def test_an_unrelated_row_does_not_hide_an_unmeasured_size(changes: dict[str, Any]) -> None:
    assert stick_rows(**changes) == {"dimension_1", "parameter_size"}


def test_the_gap_of_the_pipe_clamp_stands_for_the_pipe() -> None:
    table = rows(describe(build_part(example("pipe_clamp", pipe=32))))
    assert "parameter_pipe" not in table
    assert (table["dimension_1"].status, table["dimension_1"].measured) == ("met", 32.4)
