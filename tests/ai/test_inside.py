"""Compartments, hexagonal holes, edges around plates, slots from the edge."""

from __future__ import annotations

import pytest

from evals import fit
from part_whisper.ai import inner
from part_whisper.ai.describe import part_name
from tests.ai.test_by_pieces import cut, made, piece, plan, size_of, solid, widths
from tests.ai.test_forms import volume


@pytest.mark.parametrize(
    ("text", "count"),
    [
        ("an open tray, 200 x 100 mm, 30 mm high, with three equal compartments", 3),
        ("a tray, 200 x 100 mm, 30 mm high, with a divider in the middle", 2),
    ],
)
def test_a_tray_has_equal_compartments(text: str, count: int) -> None:
    answer = plan(
        piece("base", "block", (200, 100, 3)),
        piece("wall_left", "block", (67, 30, 30), on="base", place="left_edge"),
        piece("wall_mid", "block", (34, 30, 30), on="base"),
    )
    result = made(text, answer)
    found = solid(result)
    clear = (200 - 2 * 2.5 - (count - 1) * 2.5) / count
    assert size_of(found) == [200, 100, 30]
    assert fit.places(found, "top", 5, (clear - 0.1, clear + 0.1)) == count
    assert "Not done" not in result.message


def test_compartments_stay_equal_when_the_box_grows() -> None:
    answer = plan(piece("box", "block", (120, 80, 40), inside="open_top", wall=3))
    recipe = made("a box 120 x 80 x 40 mm with a wall in the middle", answer).recipe
    assert recipe is not None
    wall = next(f for f in recipe.features if f.id == "divider")
    assert "box_width" not in str(getattr(wall, "at", "")), "the one wall stays in the middle"


@pytest.mark.parametrize("sides", [("front", "back", "left", "right"), ("back", "left", "right")])
def test_walls_on_a_floor_are_one_box(sides: tuple[str, ...]) -> None:
    walls = [
        piece(f"{side}_wall", "block", (38, 4, 38), on="base", side=side, place="bottom_edge")
        for side in sides
    ]
    answer = plan(piece("base", "block", (76.2, 50.8, 4)), *walls)
    found = solid(made('an open box, inside 3" by 2" and 1.5" deep, walls 2 mm', answer))
    assert size_of(found)[:2] == [80.2, 54.8]
    assert volume(found) < 0.35 * 80 * 55 * 38


def test_a_box_that_is_open_at_the_front_stays_open() -> None:
    walls = [
        piece(f"{side}_wall", "block", (80, 3, 40), on="base", place=f"{side}_edge")
        for side in ("back", "left", "right")
    ]
    answer = plan(piece("base", "block", (80, 80, 3)), *walls)
    found = solid(made("a box that is open at the front, 80 mm wide", answer))
    assert fit.places(found, "front", 3, (70, 80)) == 1


def test_inches_of_the_inside() -> None:
    assert inner.inner_sizes('inside 3" by 2" and 1.5" deep') == [76.2, 50.8, 38.1]
    assert inner.inner_sizes("92 x 64 mm inside, 30 mm deep") == [92, 64]


def test_a_hexagonal_hole_is_hexagonal() -> None:
    answer = plan(
        piece("body", "hexagon", (40, 40, 15)), cuts=(cut("bore", "body", "top", "round_hole", 6),)
    )
    result = made("a hexagonal handle, 40 mm wide, with a 6 mm hexagonal hole", answer)
    assert "a hexagonal hole, 6 mm across its flats" in result.message
    assert widths(solid(result)) == []


def test_the_thickness_of_a_hexagon_is_its_length() -> None:
    answer = plan(
        piece("plate", "hexagon", (40, 15, 3)),
        cuts=(cut("bore", "plate", "top", "round_hole", 6),),
    )
    found = solid(made("a hexagon 40 mm wide, 15 mm thick, with a 6 mm hexagonal hole", answer))
    assert size_of(found) == pytest.approx([40, 46.2, 15], abs=0.05)


def test_a_hook_has_room_behind_its_tip() -> None:
    answer = plan(
        piece("bridge", "block", (30, 41, 5)),
        piece("front_plate", "block", (30, 5, 60), on="bridge", side="front", place="top_edge"),
        piece("back_plate", "block", (30, 5, 60), on="bridge", side="back", place="top_edge"),
        piece("hook_arm", "block", (30, 12, 8), on="front_plate", side="front",
              place="bottom_edge"),
        piece("hook_tip", "block", (30, 15, 12), on="hook_arm", side="top", place="front_edge"),
    )  # fmt: skip
    text = "something that hangs over the top of a 40 mm thick door and has a hook for a bag"
    found = solid(made(text, answer))
    assert size_of(found)[1] == 41 + 2 * 5 + 30


def test_a_key_handle_is_a_handle() -> None:
    answer = plan(piece("body", "hexagon", (40, 40, 15)))
    assert "Not done" not in made("a hexagonal key handle, 40 mm wide", answer).message


def test_a_pocket_for_a_nut_has_the_size_of_the_nut() -> None:
    answer = plan(
        piece("knob", "round", (40, 40, 20)),
        cuts=(cut("nut_pocket", "knob", "bottom", "round_hole", 8),),
    )
    result = made("a round knob of 40 mm with a hexagonal pocket for an M8 nut", answer)
    assert "13.3 mm across its flats" in result.message
    full = 3.1416 * 20**2 * 20
    assert full - volume(solid(result)) == pytest.approx(0.866 * 13.3**2 * 7.1, rel=0.03)


def test_an_edge_without_a_side_goes_all_around() -> None:
    answer = plan(
        piece("plate", "block", (130, 130, 4)),
        piece("rim_wall", "block", (130, 2, 10), on="plate"),
    )
    result = made("a plate for a pot, 130 mm wide, with a 10 mm high edge", answer)
    found = solid(result)
    assert size_of(found) == [130, 130, 14]
    assert volume(found) < 0.5 * 130 * 130 * 14
    assert volume(found) > 130 * 130 * 4 + 9000


def test_a_plate_with_slots_is_no_ring() -> None:
    answer = plan(
        piece("plate", "round", (100, 3, 3), inside="open_both", wall=2),
        cuts=(
            cut("slots", "plate", "top", "slot", 15, count=8, arrange="circle", open_at="front"),
            cut("screws", "plate", "top", "screw_hole", 4, count=3, arrange="row"),
        ),
    )
    result = made("a 100 mm round plate with eight slots and three screw holes", answer)
    assert size_of(solid(result)) == [100, 100, 3]
    assert "8 slots" in result.message
    assert "Not done" not in result.message


def test_a_wall_holder_is_open_at_the_front() -> None:
    answer = plan(
        piece("plate", "block", (100, 30, 6)),
        cuts=(
            cut("slot", "plate", "front", "slot", 25, open_at="front"),
            cut("screws", "plate", "back", "screw_hole", 4, count=2, arrange="two_sides"),
        ),
    )
    text = "a wall holder for a broom with a 25 mm thick handle, open at the front, two screws"
    result = made(text, answer)
    found = solid(result)
    assert fit.places(found, "front", 5, (25, 26)) == 1
    assert size_of(found)[2] > 20, "the screws go through an upright plate"
    assert "Not done" not in result.message


def test_slots_at_both_ends() -> None:
    answer = plan(
        piece("plate", "block", (60, 40, 8)),
        cuts=(
            cut("left_slot", "plate", "top", "slot", 10, open_at="front"),
            cut("right_slot", "plate", "top", "slot", 10, open_at="back"),
        ),
    )
    found = solid(made("a plate, 60 x 40 x 8 mm, with a 10 mm slot at each end", answer))
    assert fit.places(found, "left", 3, (10, 10.5)) == 1
    assert fit.places(found, "right", 3, (10, 10.5)) == 1


def test_a_cut_as_large_as_the_plate_is_left_out() -> None:
    answer = plan(
        piece("plate", "block", (130, 130, 4)),
        cuts=(cut("recess", "plate", "top", "rectangle", 130),),
    )
    assert volume(solid(made("a plate, 130 mm wide", answer))) == pytest.approx(130 * 130 * 4)


def test_a_tilt_is_named_as_not_done() -> None:
    answer = plan(
        piece("base", "block", (150, 80, 10)),
        piece("back", "block", (150, 8, 120), on="base", place="back_edge"),
    )
    result = made("a stand for a tablet, tilted to the back, 150 mm wide", answer)
    assert "Not done as you asked: the tilt" in result.message


def test_a_name_keeps_the_thing_and_drops_the_promise() -> None:
    assert part_name("A clip to hold a 12 mm tube on a wall with one screw.") == "Clip"


def test_a_box_with_inner_sizes_has_all_its_walls() -> None:
    answer = plan(
        piece("bottom", "block", (76.2, 50.8, 2)),
        piece("back_wall", "block", (76.2, 2, 38.1), on="bottom", place="back_edge"),
    )
    text = 'Small open box, inside 3" by 2" and 1.5" deep, walls 2 mm'
    assert size_of(solid(made(text, answer))) == pytest.approx([80.2, 54.8, 40.1], abs=0.05)


def test_a_box_that_is_open_at_one_side_keeps_its_walls() -> None:
    answer = plan(
        piece("bottom", "block", (80, 50, 3)),
        piece("back_wall", "block", (80, 3, 40), on="bottom", place="back_edge"),
    )
    text = "a box, 80 x 50 mm inside, open at the front"
    assert volume(solid(made(text, answer))) < 80 * 50 * 3 + 80 * 3 * 40 + 1000


def test_a_hollow_box_gets_no_second_wall_on_top() -> None:
    answer = plan(
        piece("bottom", "block", (76.2, 50.8, 38.1), inside="open_top", wall=2),
        piece("back_wall", "block", (76.2, 2, 38.1), on="bottom", place="back_edge"),
    )
    text = 'Small open box, inside 3" by 2" and 1.5" deep, walls 2 mm'
    assert size_of(solid(made(text, answer))) == pytest.approx([80.2, 54.8, 40.1], abs=0.05)
