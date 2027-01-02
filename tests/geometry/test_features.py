"""Every feature type alone: the right volume, and every face name where it belongs."""

import math
from typing import Any

import pytest

from part_whisper.geometry import BuildError
from part_whisper.geometry.measure import outer_box
from tests.geometry.parts import BLOCK, built, codes, face, looks_to

PI = math.pi
LEFT, RIGHT = (-1, 0, 0), (1, 0, 0)
FRONT, BACK = (0, -1, 0), (0, 1, 0)
DOWN, UP = (0, 0, -1), (0, 0, 1)


def volume(*features: dict[str, Any]) -> float:
    return built(*features).solid.Volume()


def test_block() -> None:
    part = built({**BLOCK, "at": [1, 2, 3]})
    assert part.solid.Volume() == pytest.approx(24000)
    assert part.solid.Center().toTuple() == pytest.approx((1, 2, 13))
    sides = {"left": LEFT, "right": RIGHT, "front": FRONT, "back": BACK, "bottom": DOWN, "top": UP}
    assert {name.split(".")[1] for name in part.named_faces} == set(sides)
    assert {name: looks_to(part, f"body.{name}") for name in sides} == sides
    assert face(part, "body.left").Center().x == pytest.approx(-19)
    assert face(part, "body.top").Center().z == pytest.approx(23)


@pytest.mark.parametrize(
    ("axis", "low", "high", "centre"),
    [
        ("z", ("bottom", DOWN), ("top", UP), (0, 0, 15)),
        ("x", ("left", LEFT), ("right", RIGHT), (0, 0, 5)),
        ("y", ("front", FRONT), ("back", BACK), (0, 0, 5)),
    ],
)
def test_cylinder(axis: str, low: Any, high: Any, centre: Any) -> None:
    part = built({"id": "rod", "type": "cylinder", "diameter": 10, "length": 30, "axis": axis})
    assert part.solid.Volume() == pytest.approx(PI * 25 * 30)
    assert part.solid.Center().toTuple() == pytest.approx(centre, abs=1e-6)
    assert set(part.named_faces) == {"rod.side", f"rod.{low[0]}", f"rod.{high[0]}"}
    assert looks_to(part, f"rod.{low[0]}") == low[1]
    assert looks_to(part, f"rod.{high[0]}") == high[1]


PROFILE = {"id": "p", "type": "profile", "width": 60, "depth": 40, "height": 50, "thickness": 5}


@pytest.mark.parametrize(
    ("shape", "expected", "sides"),
    [
        (
            "l",
            60 * (40 * 5 + 45 * 5),
            {"back": BACK, "bottom": DOWN, "left": LEFT, "right": RIGHT, "top": UP}
            | {"front": FRONT, "inner_floor": UP, "inner_wall": FRONT},
        ),
        (
            "u",
            40 * (60 * 5 + 2 * 45 * 5),
            {"bottom": DOWN, "left": LEFT, "right": RIGHT, "front": FRONT, "back": BACK}
            | {"top_left": UP, "top_right": UP, "inner_floor": UP}
            | {"inner_left": RIGHT, "inner_right": LEFT},
        ),
        (
            "t",
            60 * (40 * 5 + 45 * 5),
            {"bottom": DOWN, "left": LEFT, "right": RIGHT, "front": FRONT, "back": BACK}
            | {"top": UP, "floor_front": UP, "floor_back": UP}
            | {"wall_front": FRONT, "wall_back": BACK},
        ),
    ],
)
def test_profile(shape: str, expected: float, sides: dict[str, Any]) -> None:
    part = built({**PROFILE, "shape": shape})
    assert part.solid.Volume() == pytest.approx(expected)
    box = part.solid.BoundingBox()
    assert (box.xlen, box.ylen, box.zlen) == pytest.approx((60, 40, 50), abs=1e-5)
    assert box.zmin == pytest.approx(0, abs=1e-5)
    assert {name.split(".")[1] for name in part.named_faces} == set(sides)
    assert {name: looks_to(part, f"p.{name}") for name in sides} == sides


def line(*to: float) -> dict[str, Any]:
    return {"kind": "line", "to": list(to)}


@pytest.mark.parametrize(
    ("plane", "centre"), [("xy", (5, 2, 8)), ("xz", (5, 8, 2)), ("yz", (8, 5, 2))]
)
def test_extrude(plane: str, centre: Any) -> None:
    outline = {"start": [0, 0], "segments": [line(10, 0), line(10, 4), line(0, 4)]}
    part = built(
        {"id": "e", "type": "extrude", "plane": plane, "outline": outline, "length": 6, "offset": 5}
    )
    assert part.solid.Volume() == pytest.approx(240)
    assert part.solid.Center().toTuple() == pytest.approx(centre)
    edges = {f"e.edge_{n}" for n in (1, 2, 3, 4)}
    assert set(part.named_faces) == edges | {"e.start", "e.end"}
    pushed = {"xy": 2, "xz": 1, "yz": 0}[plane]
    assert looks_to(part, "e.start")[pushed] == -1
    assert looks_to(part, "e.end")[pushed] == 1


@pytest.mark.parametrize("via", [[20, 0], [-5, 0]])
def test_an_arc_with_its_middle_outside_on_the_same_line_is_explained(via: list[float]) -> None:
    arc = {"kind": "arc", "via": via, "to": [10, 0]}
    outline = {"start": [0, 0], "segments": [arc, line(10, 10), line(0, 10)]}
    with pytest.raises(BuildError) as error:
        built({"id": "e", "type": "extrude", "plane": "xy", "outline": outline, "length": 5})
    assert error.value.problem.code == "bad_outline"


def test_extrude_with_an_arc() -> None:
    arc = {"kind": "arc", "via": [15, 5], "to": [10, 10]}
    outline = {"start": [0, 0], "segments": [line(10, 0), arc, line(0, 10)]}
    part = built({"id": "e", "type": "extrude", "outline": outline, "length": 2})
    assert part.solid.Volume() == pytest.approx(2 * (100 + PI * 25 / 2))
    assert face(part, "e.edge_2").geomType() == "CYLINDER"


@pytest.mark.parametrize("axis", ["x", "y", "z"])
@pytest.mark.parametrize("angle", [360, 90])
def test_revolve(axis: str, angle: float) -> None:
    outline = {"start": [5, 0], "segments": [line(10, 0), line(10, 4), line(5, 4)]}
    part = built({"id": "r", "type": "revolve", "axis": axis, "outline": outline, "angle": angle})
    assert part.solid.Volume() == pytest.approx(PI * (100 - 25) * 4 * angle / 360)
    names = {f"r.edge_{n}" for n in (1, 2, 3, 4)}
    assert set(part.named_faces) == (names if angle == 360 else names | {"r.start", "r.end"})
    assert all(len(pieces) >= 1 for pieces in part.named_faces.values())


def test_revolve_up_to_the_axis() -> None:
    cone = {"start": [0, 0], "segments": [line(6, 0), line(0, 9)]}
    assert volume({"id": "r", "type": "revolve", "outline": cone}) == pytest.approx(PI * 36 * 3)


@pytest.mark.parametrize("name", ["left", "right", "front", "back", "bottom", "top"])
def test_through_hole_from_every_side(name: str) -> None:
    part = built(BLOCK, {"id": "h", "type": "hole", "on": f"body.{name}", "diameter": 4})
    length = {"left": 40, "right": 40, "front": 30, "back": 30}.get(name, 20)
    assert part.solid.Volume() == pytest.approx(24000 - PI * 4 * length)
    assert "h.wall" in part.named_faces
    assert not part.named_faces.get("h.bottom")


def test_hole_positions_use_the_directions_of_the_table() -> None:
    hole = {"id": "h", "type": "hole", "diameter": 4, "depth": 5, "at": [[6, 3]]}
    for name, centre in {
        "left": (-17.5, 6, 13),
        "right": (17.5, 6, 13),
        "front": (6, -12.5, 13),
        "back": (6, 12.5, 13),
        "bottom": (6, 3, 2.5),
        "top": (6, 3, 17.5),
    }.items():
        part = built(BLOCK, {**hole, "on": f"body.{name}"})
        assert face(part, "h.wall").Center().toTuple() == pytest.approx(centre), name
        assert face(part, "h.bottom").Area() == pytest.approx(PI * 4)


def test_hole_styles() -> None:
    hole = {"id": "h", "type": "hole", "on": "body.top", "diameter": 4, "head_diameter": 8}
    sunk = built(BLOCK, {**hole, "style": "countersunk"})
    cone = PI * 2 / 3 * (16 + 8 + 4)
    assert sunk.solid.Volume() == pytest.approx(24000 - PI * 4 * 18 - cone)
    assert face(sunk, "h.head").geomType() == "CONE"
    bored = built(BLOCK, {**hole, "style": "counterbored", "head_depth": 5})
    assert bored.solid.Volume() == pytest.approx(24000 - PI * 4 * 15 - PI * 16 * 5)
    assert bored.named_faces["h.head"]


def test_slot() -> None:
    slot = {"id": "s", "type": "slot", "on": "body.top", "length": 20, "width": 6}
    area = 14 * 6 + PI * 9
    assert volume(BLOCK, slot) == pytest.approx(24000 - 20 * area)
    part = built(BLOCK, {**slot, "depth": 5, "angle": 90})
    assert part.solid.Volume() == pytest.approx(24000 - 5 * area)
    box = face(part, "s.bottom").BoundingBox()
    assert (box.xlen, box.ylen) == pytest.approx((6, 20), abs=1e-4)
    assert len(part.named_faces["s.wall"]) == 4


def test_pocket() -> None:
    pocket = {"id": "k", "type": "pocket", "on": "body.top", "size": [20, 10], "depth": 5}
    assert volume(BLOCK, pocket) == pytest.approx(23000)
    part = built(BLOCK, {**pocket, "corner_radius": 2})
    assert part.solid.Volume() == pytest.approx(24000 - 5 * (200 - (4 - PI) * 4))
    assert face(part, "k.bottom").Center().z == pytest.approx(15)
    assert len(part.named_faces["k.wall"]) == 8


def test_boss() -> None:
    boss = {"id": "b", "type": "boss", "on": "body.top", "diameter": 10, "height": 6}
    assert volume(BLOCK, boss) == pytest.approx(24000 + PI * 25 * 6)
    part = built(BLOCK, {**boss, "hole_diameter": 4, "hole_depth": 8})
    assert part.solid.Volume() == pytest.approx(24000 + PI * (25 * 6 - 4 * 8))
    assert face(part, "b.top").Center().z == pytest.approx(26)
    assert {piece.geomType() for piece in part.named_faces["b.hole"]} == {"CYLINDER", "PLANE"}
    assert face(part, "b.side").geomType() == "CYLINDER"


def test_rib() -> None:
    rib = {"id": "r", "type": "rib", "between": ["p.inner_floor", "p.inner_wall"]}
    part = built({**PROFILE, "shape": "l"}, {**rib, "legs": [20, 30], "thickness": 4, "offset": 10})
    assert part.solid.Volume() == pytest.approx(60 * 425 + 20 * 30 / 2 * 4)
    assert face(part, "r.side_low").Center().x == pytest.approx(8)
    assert face(part, "r.side_high").Center().x == pytest.approx(12)
    assert looks_to(part, "r.slope")[0] == 0


def test_a_rib_ends_where_the_part_ends() -> None:
    """Regression: legs of 60 mm made a bracket of 40 mm 64 mm deep and high, without a word."""
    corner = {"id": "l", "type": "profile", "shape": "l", "width": 40, "depth": 40, "height": 40}
    corner["thickness"] = 4
    rib = {"id": "r", "type": "rib", "between": ["l.inner_floor", "l.inner_wall"], "thickness": 4}
    part = built(corner, {**rib, "legs": [60, 60]})
    low, high = outer_box(part.solid)
    assert (high - low).toTuple() == pytest.approx((40, 40, 40), abs=1e-5)
    assert part.solid.Volume() == pytest.approx(40 * (40 + 36) * 4 + 36 * 36 / 2 * 4)
    assert [problem.code for problem in part.problems] == ["reduced", "reduced"]
    assert part.problems[0].message == (
        "The length of “r” along “inner floor” was reduced from 60 mm to 36 mm, because the part "
        "ends there."
    )
    assert not built(corner, {**rib, "legs": [36, 36]}).problems


def test_a_rib_may_use_all_of_a_floor_made_of_two_features() -> None:
    near = {"id": "near", "type": "block", "size": [40, 30, 10]}
    far = {"id": "far", "type": "block", "size": [40, 30, 10], "at": [0, 30, 0]}
    wall = {"id": "wall", "type": "block", "size": [40, 5, 40], "at": [0, -12.5, 0]}
    rib = {"id": "r", "type": "rib", "between": ["near.top", "wall.back"], "thickness": 4}
    assert not built(near, far, wall, {**rib, "legs": [55, 30]}).problems
    part = built(near, far, wall, {**rib, "legs": [56, 30]})
    assert "from 56 mm to 55 mm" in part.problems[0].message


def test_a_rib_on_a_round_plate_does_not_stick_out_at_its_sides() -> None:
    plate = {"id": "b", "type": "cylinder", "diameter": 80, "length": 5}
    post = {"id": "w", "type": "block", "size": [10, 30, 40], "at": [0, 0, 5]}
    rib = {"id": "r", "type": "rib", "between": ["b.top", "w.right"], "thickness": 20}
    part = built(plate, post, {**rib, "legs": [60, 30]})
    assert outer_box(part.solid)[1].x == pytest.approx(40, abs=1e-5)
    (toe,) = {round(v.X, 3) for v in face(part, "r.slope").Vertices() if v.Z < 5.001}
    assert toe == pytest.approx((40**2 - 10**2) ** 0.5, abs=1e-3)


def test_fillet_and_chamfer() -> None:
    along = [{"kind": "along", "feature": "body", "axis": "z"}]
    part = built(BLOCK, {"id": "f", "type": "fillet", "edges": along, "radius": 3})
    assert part.solid.Volume() == pytest.approx(24000 - (4 - PI) * 9 * 20)
    assert len(part.named_faces["f.surface"]) == 4
    part = built(BLOCK, {"id": "c", "type": "chamfer", "edges": along, "size": 3})
    assert part.solid.Volume() == pytest.approx(24000 - 4 * 4.5 * 20)
    assert not codes(part)


@pytest.mark.parametrize(
    ("edges", "count"),
    [
        ({"kind": "between", "faces": ["body.top", "body.left"]}, 1),
        ({"kind": "around", "face": "body.top"}, 4),
        ({"kind": "along", "feature": "body", "axis": "x"}, 4),
    ],
)
def test_edge_choices(edges: dict[str, Any], count: int) -> None:
    part = built(BLOCK, {"id": "c", "type": "chamfer", "edges": [edges], "size": 1})
    assert len(part.named_faces["c.surface"]) == count


def test_hollow() -> None:
    hollow = {"id": "w", "type": "hollow", "wall": 2}
    closed = built(BLOCK, hollow)
    assert closed.solid.Volume() == pytest.approx(24000 - 36 * 26 * 16)
    part = built(BLOCK, {**hollow, "open": ["body.top"]})
    assert part.solid.Volume() == pytest.approx(24000 - 36 * 26 * 18)
    assert face(part, "w.inner_bottom").Center().z == pytest.approx(2)
    assert looks_to(part, "w.inner_left") == RIGHT
    assert "w.inner_top" not in part.named_faces


def test_linear_pattern() -> None:
    hole = {"id": "h", "type": "hole", "on": "body.top", "diameter": 3, "at": [[-15, -10]]}
    row = {"id": "row", "type": "linear_pattern", "of": ["h"], "axis": "x", "count": 4}
    assert volume(BLOCK, hole, {**row, "spacing": 10}) == pytest.approx(24000 - 4 * PI * 2.25 * 20)
    grid = {**row, "spacing": 10, "second_axis": "y", "second_count": 3, "second_spacing": 10}
    part = built(BLOCK, hole, grid)
    assert part.solid.Volume() == pytest.approx(24000 - 12 * PI * 2.25 * 20)
    assert len(part.named_faces["h.wall"]) == 12


def test_circular_pattern() -> None:
    disc = {"id": "body", "type": "cylinder", "diameter": 50, "length": 5}
    hole = {"id": "h", "type": "hole", "on": "body.top", "diameter": 4, "at": [[18, 0]]}
    ring = {"id": "ring", "type": "circular_pattern", "of": ["h"], "count": 6}
    part = built(disc, hole, ring)
    assert part.solid.Volume() == pytest.approx(PI * (625 - 6 * 4) * 5)
    half = built(disc, hole, {**ring, "count": 3, "angle": 180})
    places = [pytest.approx((18, 0), abs=1e-6), pytest.approx((0, 18), abs=1e-6)]
    centres = [piece.Center().toTuple()[:2] for piece in half.named_faces["h.wall"]]
    assert all(place in centres for place in [*places, pytest.approx((-18, 0), abs=1e-6)])


def test_mirror() -> None:
    block = {"id": "ear", "type": "block", "size": [10, 10, 5], "at": [25, 0, 0]}
    part = built(BLOCK, block, {"id": "m", "type": "mirror", "of": ["ear"], "plane": "yz"})
    assert part.solid.Volume() == pytest.approx(25000)
    assert part.solid.Center().x == pytest.approx(0, abs=1e-6)
    moved = {"id": "m", "type": "mirror", "of": ["ear"], "plane": "xy", "offset": 5}
    assert volume(BLOCK, block, moved) == pytest.approx(24000 + 1000)


def test_cut_bodies() -> None:
    cut = {"id": "c", "type": "cylinder", "diameter": 10, "length": 50, "operation": "cut"}
    part = built(BLOCK, {**cut, "at": [0, 0, -5]})
    assert part.solid.Volume() == pytest.approx(24000 - PI * 25 * 20)
    assert face(part, "c.side").geomType() == "CYLINDER"


@pytest.mark.parametrize(
    ("features", "code"),
    [
        ([{**BLOCK, "size": [0, 1, 1]}], "bad_size"),
        ([{**BLOCK, "size": [-5, 1, 1]}], "bad_size"),
        ([{**BLOCK, "size": [5000, 1, 1]}], "bad_size"),
        ([{**BLOCK, "at": [1e5, 0, 0]}], "bad_size"),
        ([{**BLOCK, "size": ["1 / 0", 1, 1]}], "bad_formula"),
        ([BLOCK, {**BLOCK, "id": "b", "at": [100, 0, 0]}], "separate_pieces"),
        ([BLOCK, {**BLOCK, "id": "b", "operation": "cut"}], "empty"),
        (
            [
                BLOCK,
                {"id": "all", "type": "hole", "on": "body.top", "diameter": 90},
                {"id": "next", "type": "hole", "on": "body.top", "diameter": 4},
            ],
            "empty",
        ),
        ([BLOCK, {"id": "h", "type": "hole", "on": "body.lid", "diameter": 1}], "unknown_face"),
    ],
)
def test_impossible_parts_give_a_clear_message(features: list[Any], code: str) -> None:
    with pytest.raises(BuildError) as error:
        built(*features)
    problem = error.value.problem
    assert problem.code == code
    assert problem.level == "error"
    assert problem.message.endswith(".")
    assert "{" not in problem.message
