"""Features that work together, roundings that are too large, and hostile recipes."""

import math
from typing import Any

import pytest
from pydantic import ValidationError

from part_whisper.geometry import BuildError
from part_whisper.recipe.schema import Recipe
from tests.geometry.parts import BLOCK, built, codes, face, recipe, slider

PI = math.pi
HOLE = {"id": "h", "type": "hole", "on": "body.top", "diameter": 4}


def along(axis: str, feature: str = "body") -> list[dict[str, Any]]:
    return [{"kind": "along", "feature": feature, "axis": axis}]


# ------------------------------------------------------------------- names after later steps


def test_names_survive_cuts_that_split_a_face() -> None:
    groove = {"id": "g", "type": "slot", "on": "body.top", "length": 60, "width": 4, "depth": 3}
    part = built(BLOCK, {**groove, "angle": 90}, {**HOLE, "at": [[10, 0]]})
    assert len(part.named_faces["body.top"]) == 2
    assert len(part.named_faces["body.front"]) == 1
    assert face(part, "h.wall").Center().x == pytest.approx(10)


def test_names_survive_a_join_that_makes_a_face_larger() -> None:
    wing = {"id": "wing", "type": "block", "size": [20, 30, 20], "at": [30, 0, 0]}
    part = built(BLOCK, wing, {**HOLE, "on": "wing.top"})
    # The shown part has one face without a line, and both names stand for all of it. What is held
    # or loaded is only the own area of a feature, see test_areas.py.
    assert face(part, "body.top").isSame(face(part, "wing.top"))
    assert face(part, "h.wall").Center().x == pytest.approx(30)
    assert part.named_faces["body.right"] == []


def test_a_narrow_rest_of_a_face_keeps_its_name() -> None:
    """Regression: a 2 mm wide L-shaped face slipped through the grid of test points."""
    legs = {"id": "body", "type": "profile", "shape": "l", "width": 118, "depth": 66}
    part = built({**legs, "height": 96, "thickness": 2})
    assert face(part, "body.right").Area() == pytest.approx(2 * 66 + 2 * 94)


def test_positions_are_measured_from_the_face_before_it_was_cut() -> None:
    notch = {"id": "n", "type": "block", "size": [20, 30, 20], "at": [20, 0, 0]}
    part = built(BLOCK, {**notch, "operation": "cut"}, {**HOLE, "at": [[-5, 0]]})
    assert face(part, "h.wall").Center().x == pytest.approx(-5)


# ------------------------------------------------------------------- patterns


def test_a_mirrored_middle_hole_is_one_hole() -> None:
    mirror = {"id": "m", "type": "mirror", "of": ["h"], "plane": "yz"}
    part = built(BLOCK, {**HOLE, "at": [[0, 0], [10, 0]]}, mirror)
    assert part.solid.Volume() == pytest.approx(24000 - 3 * PI * 4 * 20)
    assert len(part.named_faces["h.wall"]) == 3


def test_a_pattern_of_a_pattern() -> None:
    row = {"id": "row", "type": "linear_pattern", "of": ["h"], "axis": "x", "count": 2}
    column = {"id": "col", "type": "linear_pattern", "of": ["row"], "axis": "y", "count": 2}
    part = built(
        BLOCK, {**HOLE, "at": [[-10, -5]]}, {**row, "spacing": 20}, {**column, "spacing": 10}
    )
    assert len(part.named_faces["h.wall"]) == 4


def test_a_repeated_post_brings_its_rounding_along() -> None:
    post = {"id": "post", "type": "boss", "on": "body.top", "diameter": 8, "height": 6}
    foot = {"id": "foot", "type": "fillet", "radius": 1}
    foot |= {"edges": [{"kind": "between", "faces": ["post.side", "body.top"]}]}
    row = {"id": "row", "type": "linear_pattern", "of": ["post", "foot"], "axis": "x"}
    one = built(BLOCK, post, foot).solid.Volume() - 24000
    part = built(BLOCK, {**post, "at": [[-10, 0]]}, foot, {**row, "count": 2, "spacing": 20})
    assert part.solid.Volume() == pytest.approx(24000 + 2 * one)
    assert len(part.named_faces["foot.surface"]) == 2


def test_the_first_post_is_not_chamfered_twice() -> None:
    """Regression: the pattern cut the edges of the first chamfer once more."""
    post = {"id": "post", "type": "boss", "on": "body.top", "diameter": 8, "height": 6}
    bevel = {"id": "bevel", "type": "chamfer", "size": 1}
    bevel |= {"edges": [{"kind": "around", "face": "post.top"}]}
    row = {"id": "row", "type": "linear_pattern", "of": ["post", "bevel"], "axis": "x"}
    one = built(BLOCK, post, bevel).solid.Volume() - 24000
    part = built(BLOCK, {**post, "at": [[-10, 0]]}, bevel, {**row, "count": 3, "spacing": 10})
    assert part.solid.Volume() == pytest.approx(24000 + 3 * one)
    assert len(part.named_faces["bevel.surface"]) == 3


@pytest.mark.parametrize("count", [0, -1, 2.5, 100000])
def test_bad_counts_have_a_message(count: float) -> None:
    row = {"id": "row", "type": "linear_pattern", "of": ["h"], "axis": "x", "spacing": 0.01}
    with pytest.raises(BuildError) as error:
        built(BLOCK, HOLE, {**row, "count": count})
    assert error.value.problem.feature == "row"


# ------------------------------------------------------------------- roundings


@pytest.mark.parametrize(
    ("kind", "size", "field"), [("fillet", 40, "radius"), ("chamfer", 40, "size")]
)
def test_a_rounding_that_is_too_large_is_reduced(kind: str, size: float, field: str) -> None:
    edges = [{"kind": "between", "faces": ["body.top", "body.left"]}]
    sliders = [slider("round", size, {"kind": "radius", "feature": "r"})]
    part = built(BLOCK, {"id": "r", "type": kind, "edges": edges, field: "round"}, sliders=sliders)
    problem = next(problem for problem in part.problems if problem.code == "reduced")
    assert problem.level == "warning"
    assert problem.parameter == "round"
    assert "40 mm" in problem.message
    assert 24000 > part.solid.Volume() > 24000 * 0.4
    # It is the largest one that fits: nearly the whole height of 20 mm.
    low = min(vertex.Z for vertex in face(part, "r.surface").Vertices())
    assert low < 1.5


def test_a_rounding_without_edges_is_only_a_warning() -> None:
    edges = [{"kind": "between", "faces": ["body.top", "body.bottom"]}]
    part = built(BLOCK, {"id": "r", "type": "fillet", "edges": edges, "radius": 2})
    assert codes(part) == {"no_edges"}
    assert part.solid.Volume() == pytest.approx(24000)


def test_around_all_edges_and_a_hole() -> None:
    rounded = {"id": "r", "type": "fillet", "radius": 2}
    edges = [{"kind": "around", "face": "body.top"}, *along("z")]
    part = built(BLOCK, {**rounded, "edges": edges}, HOLE)
    assert not codes(part)
    assert len(part.solid.Faces()) > 14


def test_messages_use_the_unit_of_the_user() -> None:
    edges = along("z")
    part = built(
        BLOCK, {"id": "r", "type": "fillet", "edges": edges, "radius": 50.8}, display_unit="in"
    )
    assert "2 in" in part.problems[0].message
    assert "mm" not in part.problems[0].message


# ------------------------------------------------------------------- hollow


def test_a_hollow_rounded_box_keeps_its_walls() -> None:
    edges = along("z")
    part = built(
        BLOCK,
        {"id": "r", "type": "fillet", "edges": edges, "radius": 5},
        {"id": "w", "type": "hollow", "wall": 2, "open": ["body.top"]},
        {"id": "post", "type": "boss", "on": "w.inner_bottom", "diameter": 6, "height": 8},
    )
    area = 40 * 30 - (4 - PI) * 25
    inside = 36 * 26 - (4 - PI) * 9
    assert part.solid.Volume() == pytest.approx(area * 20 - inside * 18 + PI * 9 * 8)
    assert face(part, "post.top").Center().z == pytest.approx(10)


@pytest.mark.parametrize("wall", [15, 50])
def test_walls_that_are_too_thick_have_a_message(wall: float) -> None:
    with pytest.raises(BuildError) as error:
        built(BLOCK, {"id": "w", "type": "hollow", "wall": wall, "open": ["body.top"]})
    assert error.value.problem.code == "cant_hollow"


# ------------------------------------------------------------------- warnings


def test_a_feature_without_effect_is_reported() -> None:
    air = {"id": "air", "type": "block", "size": [5, 5, 5], "at": [0, 0, 50], "operation": "cut"}
    assert codes(built(BLOCK, air)) == {"no_effect"}


def test_a_load_face_that_is_gone_is_reported() -> None:
    cut = {**BLOCK, "id": "cut", "at": [0, 0, 15], "operation": "cut"}
    part = built(BLOCK, cut, faces={"fixed": ["body.bottom"], "load": ["body.top"]})
    assert codes(part) == {"load_face_gone"}


# ------------------------------------------------------------------- hostile recipes


def test_an_outline_that_crosses_itself_has_a_message() -> None:
    points = [[10, 10], [10, 0], [0, 10]]
    outline = {"start": [0, 0], "segments": [{"kind": "line", "to": p} for p in points]}
    with pytest.raises(BuildError) as error:
        built({"id": "e", "type": "extrude", "outline": outline, "length": 5})
    assert "e" in error.value.problem.message


@pytest.mark.parametrize(
    "points",
    [
        [[0, 0], [0, 0]],
        [[10, 0], [20, 0]],
        [[10, 0], [10, 1e-7]],
        [["width * 1000", 0], [0, 5]],
    ],
)
def test_flat_or_huge_outlines_have_a_message(points: list[Any]) -> None:
    outline = {"start": [0, 0], "segments": [{"kind": "line", "to": p} for p in points]}
    with pytest.raises(BuildError):
        built(
            {"id": "e", "type": "extrude", "outline": outline, "length": 5},
            sliders=[slider("width", 60)],
        )


def test_a_revolve_across_its_axis_has_a_message() -> None:
    outline = {"start": [-5, 0], "segments": [{"kind": "line", "to": p} for p in [[5, 0], [5, 5]]]}
    with pytest.raises(BuildError):
        built({"id": "r", "type": "revolve", "outline": outline})


@pytest.mark.parametrize(
    "change",
    [
        {"size": ["__import__('os').system('x')", 1, 1]},
        {"size": [float("nan"), 1, 1]},
        {"size": [float("inf"), 1, 1]},
        {"size": [1e9, 1, 1]},
        {"size": [[1], 1, 1]},
        {"id": "../../x"},
        {"id": "a" * 41},
        {"code": "print(1)"},
        {"type": "python"},
    ],
)
def test_hostile_values_never_reach_the_cad_code(change: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        Recipe.model_validate(recipe({**BLOCK, **change}))


def test_a_recipe_with_many_copies() -> None:
    holes = [
        {**HOLE, "id": f"h{n}", "diameter": 0.5, "depth": 1, "at": [[n * 0.6 - 15, -10]]}
        for n in range(10)
    ]
    rows = [
        {"id": f"row{n}", "type": "linear_pattern", "of": [f"h{n}"], "axis": "y", "count": 10}
        | {"spacing": 2}
        for n in range(10)
    ]
    part = built(BLOCK, *holes, *rows)
    assert part.solid.Volume() == pytest.approx(24000 - 100 * PI / 16)
    assert len(part.named_faces["h3.wall"]) == 10
