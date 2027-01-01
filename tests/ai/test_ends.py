"""Ends and edges: tips, round ends, holes at one end, cross handles, sockets, rings, boards."""

from __future__ import annotations

import pytest

from evals import fit
from part_whisper.ai import said
from tests.ai.test_by_pieces import cut, made, piece, plan, size_of, solid, widths
from tests.ai.test_forms import volume
from tests.ai.test_usual import size as said_size


def test_a_strip_with_a_pointed_end_has_the_whole_length() -> None:
    answer = plan(
        piece("point", "point", (20, 30, 10)),
        piece("blade", "block", (20, 120, 4), on="point", place="front_edge"),
    )
    sizes = [said_size("length", 150), said_size("width", 20)]
    result = made("a label, 150 mm long and 20 mm wide, with a pointed end", answer, sizes=sizes)
    found = solid(result)
    assert size_of(found) == [20, 150, 4]
    outline = fit.outline(found)
    assert outline is not None
    assert outline[0] == 2, "two corners are there, at the other end is the tip"
    assert "Not done" not in result.message


def test_round_ends_and_a_hole_at_one_of_them() -> None:
    answer = plan(
        piece("tag", "block", (20, 50, 3)),
        cuts=(cut("hole", "tag", "front", "round_hole", 5, from_edge=25),),
    )
    text = "a tag, 50 x 20 mm, 3 mm thick, with round ends and a 5 mm hole at one end"
    found = solid(made(text, answer))
    assert size_of(found) == [20, 50, 3]
    assert widths(found) == pytest.approx([5], abs=0.05)
    assert found.measurements is not None
    assert abs(found.measurements.holes[0].position[1]) == pytest.approx(15, abs=0.1)
    outline = fit.outline(found)
    assert outline is not None
    assert outline[0] == 0


def test_a_cross_handle_lies_on_a_square_socket() -> None:
    answer = plan(
        piece("shaft", "block", (8, 8, 20)), piece("handle", "block", (8, 8, 60), on="shaft")
    )
    text = "a key to turn a tap: a tube with an 8 mm square hole and a 60 mm long cross handle"
    found = solid(made(text, answer))
    assert size_of(found)[0] == 60
    opening = fit.opening(found, "bottom")
    assert opening is not None
    assert opening == pytest.approx((8, 8), abs=0.05)
    assert widths(found) == []


def test_a_ring_is_open_and_narrower_than_the_ball_on_it() -> None:
    answer = plan(
        piece("hub", "round", (90, 90, 15)),
        piece("leg", "round", (20, 20, 80), on="hub", side="bottom", count=3, arrange="circle",
              spacing=90),
    )  # fmt: skip
    found = solid(made("a ring on three legs, so that a round flask of 80 mm can stand", answer))
    opening = fit.opening(found, "top")
    assert opening is not None
    assert 40 < opening[0] < 80
    assert fit.separate(found, 0.2) == 3


def test_many_holes_are_many() -> None:
    answer = plan(
        piece("cover", "round", (80, 3, 3)),
        cuts=(
            cut("screws", "cover", "top", "screw_hole", 4, count=4, arrange="corners"),
            cut("middle", "cover", "top", "round_hole", 76),
        ),
    )
    text = "a round cover for an 80 mm fan, 3 mm thick, with many holes for the air"
    found = solid(made(text, answer, sizes=[said_size("diameter", 80)]))
    assert size_of(found) == [80, 80, 3]
    assert len(widths(found)) >= 16


def test_a_part_for_the_edge_of_a_board_is_open_to_the_board() -> None:
    answer = plan(
        piece("shelf", "block", (300, 19, 5)),
        piece("divider", "block", (24, 19.5, 100), on="shelf", side="front", place="bottom_edge"),
    )
    text = "a divider that is pushed onto the front edge of a 19 mm thick shelf board, 100 mm high"
    result = made(text, answer, sizes=[said_size("thickness", 19)])
    found = solid(result)
    assert fit.places(found, "back", 5, (19, 20), out=True) == 1
    assert "Not done" not in result.message


@pytest.mark.parametrize(
    ("text", "size"),
    [
        ("slides on the edge of a 19 mm thick shelf", 19),
        ("clips to the edge of a 25 mm thick table", 25),
        ("a shelf board, 19 mm thick", None),
        ("a hook for a 40 mm thick door", None),
    ],
)
def test_the_edge_of_a_board(text: str, size: float | None) -> None:
    assert said.board_edge(text) == size


def test_slots_in_a_floor_leave_the_walls_closed() -> None:
    answer = plan(
        piece("tray", "block", (90, 40, 25), inside="open_top", wall=3),
        cuts=(cut("slots", "tray", "bottom", "slot", 10, count=3, arrange="row", open_at="front"),),
    )
    found = solid(made("a tray for a sponge, 90 x 40 mm, with slots in its bottom", answer))
    assert fit.long_openings(found) + volume(found) > 0
    assert fit.places(found, "front", 1, (9, 11)) == 0


def test_a_long_hexagon_stands_and_has_its_own_hole_only() -> None:
    answer = plan(
        piece("standoff", "hexagon", (10, 30, 10), inside="open_both", wall=2),
        cuts=(cut("hole", "standoff", "top", "round_hole", 4.5),),
    )
    text = "a hexagonal standoff, 10 mm across the flats, 30 mm long, with a 4.5 mm hole"
    found = solid(made(text, answer))
    assert size_of(found) == pytest.approx([10, 11.5, 30], abs=0.1)
    assert widths(found) == pytest.approx([4.5], abs=0.05)
