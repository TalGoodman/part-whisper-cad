"""The table "What you asked for / what you got"."""

from typing import Any

import pytest

from part_whisper.contracts import RequirementRow
from part_whisper.geometry import build_part, describe, screws
from tests.geometry.parts import BLOCK, built, example, rows, slider

PLATE = {"id": "body", "type": "block", "size": [60, 40, 5]}
HOLE = {"id": "h", "type": "hole", "on": "body.top", "diameter": 4.5}


def table(*features: dict[str, Any], **more: Any) -> dict[str, RequirementRow]:
    return rows(describe(built(*features, **more)))


def screw_table(*features: dict[str, Any], count: int = 1, size: str = "M4") -> Any:
    screw = {"size": size, "count": count, "holes": [features[1]["id"]]}
    return table(*features, requirements={"screws": [screw]})


# ------------------------------------------------------------------- screws


@pytest.mark.parametrize(
    ("diameter", "status", "words"),
    [
        (3.9, "not_met", "does not go through"),
        (4.1, "warning", "tight"),
        (4.3, "met", "M4 screws fit"),
        (4.5, "met", "M4 screws fit"),
        (4.8, "met", "M4 screws fit"),
        (5.5, "warning", "wide"),
        (8.5, "not_met", "falls through"),
    ],
)
def test_screw_holes(diameter: float, status: str, words: str) -> None:
    row = screw_table(PLATE, {**HOLE, "diameter": diameter})["screws_1"]
    assert row.status == status
    assert words in (row.detail or "")
    assert row.got == f"1 hole of {diameter:g} mm"


def test_the_medium_clearance_hole_is_always_met() -> None:
    for size, (_, medium, _) in screws.CLEARANCE.items():
        found = screw_table(PLATE, {**HOLE, "diameter": medium}, size=size)
        assert found["screws_1"].status == "met", size
        assert found["screw_room_1"].status == "met", size


@pytest.mark.parametrize(
    ("diameter", "status"), [(2.5, "warning"), (3.3, "met"), (3.8, "warning"), (4.5, "warning")]
)
def test_a_screw_that_has_to_hold_in_a_blind_hole(diameter: float, status: str) -> None:
    row = screw_table(BLOCK, {**HOLE, "diameter": diameter, "depth": 10})["screws_1"]
    assert row.status == status


def test_too_few_and_too_many_holes() -> None:
    two = {**HOLE, "at": [[-15, 0], [15, 0]]}
    row = screw_table(PLATE, two, count=4)["screws_1"]
    assert (row.status, row.target, row.measured) == ("not_met", 4, 2)
    assert "2 holes are missing" in (row.detail or "")
    row = screw_table(PLATE, two, count=1)["screws_1"]
    assert row.status == "warning"


def test_bosses_and_slots_take_screws_too() -> None:
    boss = {"id": "b", "type": "boss", "on": "body.top", "diameter": 8, "height": 8}
    found = screw_table(PLATE, {**boss, "hole_diameter": 3.2})
    assert found["screws_1"].status == "met"
    assert found["screw_room_1"].status == "met"
    slot = {"id": "s", "type": "slot", "on": "body.top", "length": 15, "width": 4.5}
    found = screw_table(PLATE, slot)
    assert found["screws_1"].status == "met"
    assert found["screw_room_1"].status == "met"
    narrow = screw_table(PLATE, {**slot, "width": 3})
    assert narrow["screws_1"].status == "not_met"


def test_the_bracket_from_the_build_prompt() -> None:
    found = rows(describe(build_part(example("wall_bracket"))))
    row = found["screws_1"]
    assert row.asked == "Holes for 2 M4 screws"
    assert row.got == "2 holes of 4.5 mm"
    assert all(row.status == "met" for row in found.values())


# ------------------------------------------------------------------- room for the screw


def test_a_wall_next_to_the_hole_blocks_the_head() -> None:
    wall = {"id": "wall", "type": "block", "size": [5, 40, 5], "at": [5.5, 0, 5]}
    floor = {"id": "floor", "type": "block", "size": [60, 40, 5], "at": [0, 0, -60]}
    side = {"id": "side", "type": "block", "size": [5, 40, 60], "at": [-27.5, 0, -60]}
    row = screw_table(PLATE, HOLE, wall, floor, side)["screw_room_1"]
    # From below there is room for the head, but the floor is in the way of the screwdriver.
    assert row.status == "warning"
    assert "screwdriver" in (row.detail or "")


def test_no_room_from_any_side() -> None:
    low = {"id": "low", "type": "block", "size": [60, 40, 5], "at": [0, 0, -7]}
    side = {"id": "side", "type": "block", "size": [5, 40, 7], "at": [-27.5, 0, -7]}
    high = {"id": "high", "type": "block", "size": [60, 40, 5], "at": [0, 0, 7]}
    other = {"id": "other", "type": "block", "size": [5, 40, 7], "at": [-27.5, 0, 5]}
    hole = {**HOLE, "depth": 5}
    row = screw_table(PLATE, hole, low, side, high, other)["screw_room_1"]
    assert row.status == "not_met"
    assert row.got == "Not enough room"


def test_a_head_over_an_edge_is_a_warning() -> None:
    row = screw_table(PLATE, {**HOLE, "at": [[27, 0]]})["screw_room_1"]
    assert row.status == "warning"
    assert "edge" in (row.detail or "")


@pytest.mark.parametrize(
    ("style", "head", "depth", "status"),
    [
        ("countersunk", 9, None, "met"),
        ("countersunk", 7, None, "warning"),
        ("counterbored", 8, 2, "met"),
        ("counterbored", 6, 2, "not_met"),
    ],
)
def test_recesses_for_the_head(style: str, head: float, depth: float | None, status: str) -> None:
    hole = {**HOLE, "style": style, "head_diameter": head, "head_depth": depth}
    assert screw_table(PLATE, hole)["screw_room_1"].status == status


def test_a_recess_against_the_wall_is_useless() -> None:
    hole = {**HOLE, "style": "counterbored", "head_diameter": 8, "head_depth": 2}
    screw = {"size": "M4", "count": 1, "holes": ["h"]}
    found = table(
        PLATE, hole, requirements={"screws": [screw]}, faces={"fixed": ["body.top"], "load": []}
    )
    assert found["screw_room_1"].status == "not_met"


# ------------------------------------------------------------------- sizes


@pytest.mark.parametrize(
    ("goal", "status"),
    [
        ({"target": 40}, "met"),
        ({"target": 40.04}, "met"),
        ({"target": 40.2}, "not_met"),
        ({"target": 40.2, "tolerance": 0.5}, "met"),
        ({"at_least": 40}, "met"),
        ({"at_least": 41}, "not_met"),
        ({"at_most": 40}, "met"),
        ({"at_most": 39}, "not_met"),
        ({"at_least": 30, "at_most": 50}, "met"),
    ],
)
def test_sizes_that_the_user_asked_for(goal: dict[str, float], status: str) -> None:
    wanted = {"label": "Width", "said": "40 wide", "measure": {"kind": "size", "axis": "x"}}
    row = table(BLOCK, requirements={"dimensions": [{**wanted, **goal}]})["dimension_1"]
    assert row.status == status
    assert row.got == "40 mm"
    assert row.measured == pytest.approx(40)
    assert "40 wide" in (row.detail or "")


def test_a_missing_size_is_not_met() -> None:
    wanted = {"label": "Hole", "measure": {"kind": "diameter", "feature": "h"}, "target": 4.5}
    gone = {**PLATE, "id": "cut", "size": [20, 60, 9], "operation": "cut", "at": [0, 0, -1]}
    bridge = {**PLATE, "id": "bridge", "size": [60, 5, 5], "at": [0, 17.5, 0]}
    found = table(PLATE, HOLE, gone, bridge, requirements={"dimensions": [wanted]})
    assert (found["dimension_1"].status, found["dimension_1"].got) == ("not_met", "Not found")


def test_locked_sliders_become_rows() -> None:
    sliders = [
        slider("width", 40, {"kind": "size", "axis": "x"}, source="user"),
        slider("depth", 30, {"kind": "size", "axis": "y"}),
        slider("lean", 15, source="user", unit="deg"),
    ]
    found = table({**BLOCK, "size": ["width", "depth", 20]}, sliders=sliders)
    assert found["parameter_width"].status == "met"
    assert found["parameter_width"].asked == "width: 40 mm"
    assert "parameter_depth" not in found
    assert found["parameter_lean"].status == "could_not_check"
    assert found["parameter_lean"].asked == "lean: 15°"


def test_a_size_is_not_listed_twice() -> None:
    measure = {"kind": "size", "axis": "x"}
    wanted = {"label": "Width", "measure": measure, "target": 40}
    sliders = [slider("width", 40, measure, source="user")]
    found = table(
        {**BLOCK, "size": ["width", 30, 20]}, sliders=sliders, requirements={"dimensions": [wanted]}
    )
    assert set(found) == {"dimension_1", "one_solid"}


@pytest.mark.parametrize(
    ("limit", "status"),
    [
        ([40, 30, 20], "met"),
        ([30, 40, 20], "warning"),
        ([39, 100, 20], "warning"),
        ([39, 39, 39], "not_met"),
    ],
)
def test_the_largest_size(limit: list[float], status: str) -> None:
    row = table(BLOCK, requirements={"max_size": limit})["max_size"]
    assert row.status == status
    assert row.got == "40 x 30 x 20 mm"


def test_inches() -> None:
    wanted = {"label": "Width", "measure": {"kind": "size", "axis": "x"}, "target": 50.8}
    found = table(
        {**BLOCK, "size": [50.8, 25.4, 25.4]},
        display_unit="in",
        requirements={"dimensions": [wanted], "max_size": [60, 60, 60]},
    )
    assert found["dimension_1"].asked == "Width: 2 in"
    assert found["dimension_1"].got == "2 in"
    assert found["max_size"].got == "2 x 1 x 1 in"


def test_one_solid_is_always_checked() -> None:
    assert table(BLOCK)["one_solid"].status == "met"
