"""Forms that small models describe almost right: bores, pulleys, dishes, angles, tables, plates."""

from __future__ import annotations

from typing import Any

import pytest

from part_whisper.ai.facts import SaidScrews, said_count
from part_whisper.ai.usual import name_from
from part_whisper.contracts import BuildResult
from tests.ai.test_by_pieces import cut, made, piece, plan, size_of, solid, widths
from tests.ai.test_usual import size as said_size


def volume(built: BuildResult) -> float:
    assert built.measurements is not None
    return built.measurements.volume_mm3


def test_a_small_bore_makes_a_disc_and_no_thin_ring() -> None:
    answer = plan(
        piece("disc", "round", (50, 50, 8), inside="open_both", wall=3),
        cuts=(cut("bore", "disc", "top", "round_hole", 6),),
    )
    found = solid(made("a round disc of 50 mm with a 6 mm bore", answer))
    assert widths(found) == pytest.approx([6], abs=0.1)
    assert volume(found) > 0.9 * 3.1416 * 25**2 * 8


def test_a_groove_around_the_edge_makes_a_pulley() -> None:
    answer = plan(
        piece("disc", "round", (50, 50, 4)),
        cuts=(
            cut("bore", "disc", "top", "round_hole", 6),
            cut("groove", "disc", "top", "groove", 4, arrange="circle"),
        ),
    )
    result = made("a disc of 50 mm with a 6 mm bore and a groove around its edge", answer)
    found = solid(result)
    assert size_of(found) == [50, 50, 7]
    assert volume(found) < 0.9 * 3.1416 * 25**2 * 7
    assert "Not done" not in result.message


def test_a_dish_has_a_rim_and_a_floor() -> None:
    answer = plan(
        piece("base", "block", (150, 100, 20)),
        cuts=(cut("slots", "base", "bottom", "slot", 8, count=4, arrange="row", open_at="front"),),
    )
    result = made("a soap dish with slots at the bottom so that water runs out", answer)
    found = solid(result)
    assert size_of(found) == [150, 100, 20]
    assert volume(found) < 0.4 * 150 * 100 * 20
    assert "open from end to end" not in result.message


def test_a_stand_for_a_bowl_is_no_bowl() -> None:
    answer = plan(piece("base", "block", (100, 100, 20)))
    assert volume(solid(made("a stand for a bowl", answer))) == pytest.approx(200000, rel=0.02)


@pytest.mark.parametrize(
    ("text", "holes"),
    [
        (
            "A corner bracket, two legs of 50 mm, 30 mm wide, 4 mm thick, two M5 holes in each leg",
            4,
        ),
        ("Ein Eckwinkel, zwei Schenkel von 50 mm, 30 mm breit, 4 mm dick, je zwei Löcher M5", 4),
    ],
)
def test_an_angle_stands_up(text: str, holes: int) -> None:
    answer = plan(
        piece("leg_left", "block", (30, 50, 4)),
        piece("leg_right", "block", (30, 50, 4), on="leg_left", side="right"),
        cuts=(
            cut("holes_left", "leg_left", "top", "screw_hole", 5, count=2, arrange="row"),
            cut("holes_right", "leg_right", "top", "screw_hole", 5, count=2, arrange="row"),
        ),
    )
    sizes = [said_size("length", 50), said_size("width", 30), said_size("thickness", 4)]
    found = solid(made(text, answer, sizes=sizes))
    assert size_of(found) == [30, 50, 50]
    assert len(widths(found)) == holes


def test_an_angle_has_the_height_and_the_depth_of_the_text() -> None:
    answer = plan(
        piece("vertical", "block", (40, 5, 60)),
        piece("horizontal", "block", (30, 40, 5), on="vertical", side="right"),
    )
    sizes = [said_size("height", 60), said_size("depth", 40), said_size("width", 30),
             said_size("thickness", 5)]  # fmt: skip
    text = "L-angle 60 mm high, 40 mm deep, 30 mm wide, 5 mm thick"
    assert size_of(solid(made(text, answer, sizes=sizes))) == [30, 40, 60]


def test_a_spacer_has_one_hole_in_its_middle() -> None:
    answer = plan(
        piece("block", "block", (20, 20, 15)),
        cuts=(cut("holes", "block", "top", "screw_hole", 4, count=4, arrange="grid"),),
    )
    screws = [{"said": "M4", "size": "M4", "count": 4}]
    found = solid(made("spacer M4 15 long", answer, screws=screws))
    assert widths(found) == pytest.approx([4.5], abs=0.1)


def test_a_spacer_ring_has_exactly_the_sizes_of_the_text() -> None:
    ring = piece("ring", "round", (42.5, 42.5, 8), inside="open_both", wall=3, thing_inside=30)
    sizes = [said_size("outer_diameter", 42.5), said_size("inner_diameter", 30),
             said_size("height", 8)]  # fmt: skip
    text = "Distanzring, außen 42,5 mm, innen 30 mm, 8 mm hoch"
    result = made(text, plan(ring), sizes=sizes)
    assert size_of(solid(result)) == [42.5, 42.5, 8]
    assert widths(solid(result)) == pytest.approx([30], abs=0.01)
    assert "Not done" not in result.message


def test_a_spacer_with_three_sizes_is_a_block() -> None:
    ring = piece("ring", "round", (30, 30, 10), inside="open_both", wall=5, thing_inside=20)
    sizes = [said_size("hole diameter", 6)]
    text = "Abstandshalter 30 x 20 x 10 mm mit einem Loch 6 mm in der Mitte"
    found = solid(made(text, plan(ring), sizes=sizes))
    assert size_of(found) == [30, 20, 10]
    assert widths(found) == pytest.approx([6], abs=0.1)


def test_a_flat_angle_stays_flat() -> None:
    answer = plan(
        piece("one", "block", (20, 60, 4)),
        piece("two", "block", (40, 20, 4), on="one", side="right"),
    )
    assert size_of(solid(made("a flat corner bracket", answer)))[2] == 4


@pytest.mark.parametrize(
    ("text", "count"),
    [
        ("two legs with two holes in each leg", 4),
        ("zwei Schenkel, je zwei Löcher für M5", 4),
        ("two legs and two holes", 2),
        ("a plate with two holes", 2),
    ],
)
def test_holes_in_each_leg_are_counted_together(text: str, count: int) -> None:
    assert said_count(SaidScrews(said="", size="M5", count=2), text) == count


def test_a_table_stands_on_its_legs() -> None:
    answer = plan(
        piece("top", "block", (80, 50, 4)),
        piece("legs", "round", (6, 6, 38), on="top", side="top", count=4, arrange="corners"),
    )
    result = made("a small table with four legs, 80 x 50 mm, 45 mm high", answer)
    found = solid(result)
    assert size_of(found) == [80, 50, 45]
    assert "Not done" not in result.message


def test_a_plate_gets_both_sides_that_were_said() -> None:
    answer = plan(piece("plate", "block", (120, 8, 4)))
    assert size_of(solid(made("a sign, 120 x 40 mm", answer))) == [120, 40, 4]
    square = plan(piece("plate", "block", (80, 5, 18)))
    assert size_of(solid(made("a cover, 80 x 80 mm", square))) == [80, 5, 80]


def test_a_rod_of_the_part_needs_no_sleeve() -> None:
    answer = plan(
        piece("plate", "block", (60, 60, 8)),
        piece("sleeve", "round", (56, 56, 25), on="plate", inside="open_both", thing_inside=50),
        piece("rod", "round", (50, 70, 50), on="sleeve", side="inside"),
        cuts=(cut("s", "plate", "top", "screw_hole", 5, count=4, arrange="corners"),),
    )
    text = "a 50 mm thick rod, 70 mm long, on a square plate with four M5 holes"
    found = solid(made(text, answer))
    assert size_of(found)[2] == 78
    assert len(widths(found)) == 4


def test_a_deep_groove_makes_the_part_high_enough() -> None:
    answer = plan(
        piece("foot", "round", (140, 140, 15)),
        cuts=(cut("groove", "foot", "bottom", "groove", 8, depth=20),),
    )
    found = solid(made("a round lamp foot, 140 mm wide, with a 20 mm deep groove", answer))
    assert size_of(found) == [140, 140, 24]


@pytest.mark.parametrize(
    ("task", "name"),
    [
        ("A round disc of 50 mm diameter with a bore.", "Round disc"),
        ("A rectangular washer of 40 x 20 mm, 2 mm in thickness.", "Rectangular washer"),
        ("A cap for a 25 mm tube.", "Cap for a tube"),
    ],
)
def test_sizes_leave_no_loose_words_in_the_name(task: str, name: str) -> None:
    assert name_from(task) == name


WALL = "a wall bracket for a lamp, holding 5 kg, with two M4 screw holes, without supports"
    "a wall bracket for a lamp, holding 5 kg, with two M4 screw holes, printable without supports"
)


@pytest.mark.parametrize(
    "pieces",
    [
        (("foot", (80, 12, 6), {}), ("arm", (40, 12, 5), {"side": "top", "place": "front_edge"})),
        (("foot", (80, 6, 35), {}), ("arm", (40, 12, 6), {"side": "front"})),
        (("base", (100, 60, 8), {}), ("arm", (30, 25, 4), {"side": "front"})),
    ],
)
def test_a_wall_bracket_has_an_arm_that_reaches_away_from_the_wall(pieces: tuple[Any, ...]) -> None:
    (wall, size, _), (arm, arm_size, more) = pieces
    answer = plan(
        piece(wall, "block", size),
        piece(arm, "block", arm_size, on=wall, **more),
        cuts=(cut("screws", wall, "back", "screw_hole", 4, count=2, arrange="row"),),
    )
    found = solid(made(WALL, answer))
    wide, deep, high = size_of(found)
    assert deep >= 60
    assert high >= 60
    assert wide >= 40
    assert widths(found) == pytest.approx([4.5, 4.5], abs=0.05)


def test_a_wall_bracket_of_the_ai_with_a_long_arm_stays() -> None:
    answer = plan(
        piece("plate", "block", (50, 6, 70)),
        piece("arm", "block", (30, 90, 8), on="plate", side="front", place="middle"),
        cuts=(cut("screws", "plate", "front", "screw_hole", 4, count=2, arrange="row"),),
    )
    assert size_of(solid(made(WALL, answer)))[:2] == [50, 96]
