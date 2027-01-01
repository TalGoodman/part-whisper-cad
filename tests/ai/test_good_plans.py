"""Plans that are right as they are. Our own rules repair weak plans and must leave these alone.

Every case comes from the fourth code review or the security review. The plans are made up, and the
parts are really built and measured.
"""

from __future__ import annotations

import asyncio
import random
import time
from contextlib import suppress
from typing import Any

import numpy as np
import pytest

from evals import fit
from part_whisper.ai import chat, inner, pieces, said, sense
from part_whisper.ai.by_pieces import compiled
from part_whisper.ai.describe import describe, part_name
from part_whisper.ai.draft import Draft, DraftProblem
from part_whisper.ai.facts import SaidScrews, load_requirement, said_count, settle_load
from part_whisper.ai.fastening import no_screws
from part_whisper.ai.plan import Cut, Piece, Plan
from part_whisper.ai.scan import Scan
from part_whisper.ai.standards import standards_in
from part_whisper.contracts import BuildResult, ChatRequest, ChatResult
from part_whisper.recipe.schema import Recipe
from part_whisper.server.models import AppSettings
from tests.ai.helpers import Scripted, example, facts
from tests.ai.test_by_pieces import (
    build_part,
    cut,
    made,
    piece,
    plan,
    size_of,
    solid,
    understood,
    widths,
)
from tests.ai.test_repair import ask, build
from tests.ai.test_usual import size as said_size

SCREWS = {"said": "screws", "size": "M4", "count": 2}


def better(text: str, answer: dict[str, Any], **more: Any) -> Plan:
    """The plan after all rules."""
    return sense.sensible(
        Plan.model_validate(answer), understood(text, **more), text, standards_in(text)
    )


def names(of: Plan) -> set[str]:
    return {p.id for p in of.pieces}


def round_holes(result: ChatResult, width: float) -> list[Any]:
    found = solid(result).measurements
    assert found
    return [h for h in found.holes if abs(h.diameter - width) < 0.6]


def around(result: BuildResult, radius: float) -> int:
    """How many arms a walk around the middle meets at this distance."""
    assert result.mesh
    turns = np.linspace(0, 2 * np.pi, 720, endpoint=False)
    spots = radius * np.column_stack([np.cos(turns), np.sin(turns)])
    full = [bool(line) for line in Scan.of(result.mesh).material(2, spots)]
    return sum(one and not before for before, one in zip([full[-1], *full], full, strict=False))


# --------------------------------------------------------------------------- reading sizes (1)


@pytest.mark.parametrize(
    ("text", "sizes"),
    [
        ("a ring 70 mm in diameter inside", [70]),
        ("a box, 70 mm in width inside", [70]),
        ("a box 3 in wide inside", [76.2]),
        ('a box, inside 3" by 2"', [76.2, 50.8]),
        ("a box, 92 x 64 mm inside", [92, 64]),
        ("a box 9 cm x 6 cm inside", [90, 60]),
        ("a 100 x 60 x 40 mm open box for 2 mm clear plastic", []),
        ("a slot for a 6 mm clear acrylic sheet", []),
        ("a gate with 30 mm clear width", [30]),
        ("a frame with a clear opening of 40 x 30 mm", [40, 30]),
    ],
)
def test_sizes_of_the_inside(text: str, sizes: list[float]) -> None:
    assert inner.inner_sizes(text) == pytest.approx(sizes)


def test_a_ring_of_70_mm_is_no_ring_of_70_inches() -> None:
    answer = plan(piece("ring", "round", (80, 80, 20), inside="open_both", wall=5))
    assert size_of(solid(made("a ring, 70 mm in diameter inside", answer))) == [80, 80, 20]


def test_a_box_for_clear_plastic_keeps_its_depth() -> None:
    answer = plan(piece("box", "block", (100, 60, 40), inside="open_top", wall=2))
    found = solid(made("a 100 x 60 x 40 mm open box for 2 mm clear plastic", answer))
    assert size_of(found) == [100, 60, 40]


@pytest.mark.parametrize(
    "reader",
    [
        inner.inner_sizes,
        inner.things_to_take,
        said.board_edge,
        said.frame_width,
        said.goes_over,
        lambda text: better(text, plan(piece("plate", "round", (60, 60, 8)))),
    ],
)
@pytest.mark.parametrize("before", ["", "a square hole of ", "a ball of ", "for ", "a frame "])
def test_long_rows_of_digits_are_read_quickly(reader: Any, before: str) -> None:
    started = time.perf_counter()
    reader(before + "1" * 3900 + " mm x")
    reader(before + "1 " * 1900 + "mm x")
    assert time.perf_counter() - started < 1.0


# --------------------------------------------------------------------------- edge of a board (2)


def test_a_hook_for_the_edge_of_a_desk_keeps_its_arm() -> None:
    answer = plan(
        piece("plate", "block", (30, 5, 60)),
        piece("arm", "block", (30, 60, 6), on="plate", side="front", place="bottom_edge"),
        piece("tip", "block", (30, 5, 15), on="arm", side="top", place="front_edge"),
    )
    text = "a headphone hook that is pushed onto the edge of a 25 mm thick desk, arm 60 mm long"
    result = made(text, answer, sizes=[said_size("thickness", 25), said_size("arm_length", 60)])
    found = solid(result)
    assert fit.places(found, "back", 5, (25, 26), out=True) == 1
    assert size_of(found)[1] >= 100, "the jaws at the back and the arm at the front"
    assert "Not done" not in result.message


def test_a_pen_holder_for_the_edge_of_a_desk_keeps_its_holes() -> None:
    answer = plan(
        piece("holder", "block", (90, 30, 40)),
        cuts=(cut("pens", "holder", "top", "round_hole", 12, count=5, arrange="row", depth=35),),
    )
    text = "a pen holder with five 12 mm holes that clips onto the edge of a 20 mm thick desk"
    result = made(text, answer, sizes=[said_size("thickness", 20)])
    assert len(round_holes(result, 12)) == 5
    assert fit.places(solid(result), "back", 5, (20, 21), out=True) == 1


@pytest.mark.parametrize(
    "socket",
    [
        cut("front_socket", "divider", "front", "round_hole", 19),
        cut("shelf_socket", "divider", "front", "rectangle", 19, open_at="bottom"),
    ],
    ids=["hole", "slot from below"],
)
def test_a_hole_for_the_board_becomes_the_clip(socket: dict[str, Any]) -> None:
    """Seen: a divider with a hole of 19.4 mm in its middle, and the clip beside it."""
    answer = plan(piece("divider", "block", (25, 19, 100)), cuts=(socket,))
    text = (
        "A divider that is pushed onto the front edge of a 19 mm thick shelf board and stands up "
        "100 mm."
    )
    result = made(text, answer, sizes=[said_size("thickness", 19)])
    found = solid(result)
    assert fit.places(found, "back", 5, (19, 20), out=True) == 1
    assert widths(found) == []
    assert 100 <= size_of(found)[2] <= 135
    section = fit.extent_at(found, 0.8)
    assert section
    assert min(section) <= 12


ROUNDED = "A key tag, 50 x 20 mm, 3 mm thick, with round ends and a 5 mm hole at one end."
KEY_HOLE = cut("key_hole", "tag", "front", "round_hole", 5)


@pytest.mark.parametrize(
    "answer",
    [
        plan(
            piece("tag", "block", (20, 50, 3), inside="open_both", wall=1.5),
            cuts=(cut("rounded_corners", "tag", "front", "rectangle", 20, count=2,
                      arrange="corners"), KEY_HOLE),
        ),
        plan(
            piece("tag", "block", (50, 20, 3)),
            cuts=(cut("end_radius_cuts", "tag", "top", "round_hole", 10, count=2,
                      arrange="two_sides"), KEY_HOLE),
        ),
        plan(
            piece("tag", "block", (20, 50, 3)),
            piece("end_caps", "round", (14, 14, 3), on="tag", side="front", count=2,
                  arrange="corners"),
            cuts=(KEY_HOLE,),
        ),
    ],
    ids=["corners", "holes", "pieces"],
)  # fmt: skip
def test_round_ends_are_no_holes_and_no_pieces(answer: dict[str, Any]) -> None:
    result = made(ROUNDED, answer)
    found = solid(result)
    assert widths(found) == [5]
    assert sorted(size_of(found)) == [3, 20, 50]
    assert found.measurements
    assert found.measurements.volume_mm3 < 50 * 20 * 3 - 200


def test_a_clip_that_has_its_slot_stays() -> None:
    answer = plan(
        piece("body", "block", (40, 50, 40)),
        piece("arm", "block", (20, 60, 8), on="body", side="front", place="top_edge"),
        cuts=(cut("slot", "body", "right", "rectangle", 25.5, length=40, open_at="back"),),
    )
    text = "a hook pushed onto the edge of a 25 mm thick desk, arm 60 mm"
    after = better(text, answer, sizes=[said_size("thickness", 25)])
    assert {"body", "arm"} <= names(after) <= {"body", "arm", "tip"}


# --------------------------------------------------------------------------- how deep holes go (3)


def rack(**more: Any) -> dict[str, Any]:
    return plan(
        piece("floor", "block", (160, 60, 5)),
        piece("sides", "block", (5, 60, 80), on="floor", count=2, arrange="two_sides"),
        piece("upper_shelf", "block", (160, 60, 5), on="sides", side="top"),
        cuts=(
            cut("tubes", "upper_shelf", "top", "round_hole", 17, count=6, arrange="row", **more),
        ),
    )


def test_holes_of_a_shelf_do_not_go_through_the_floor() -> None:
    answer = plan(
        piece("floor", "block", (160, 60, 5)),
        piece("left_side", "block", (5, 60, 80), on="floor", place="left_edge"),
        piece("right_side", "block", (5, 60, 80), on="floor", place="right_edge"),
        piece("upper_shelf", "block", (155, 60, 5), on="left_side", side="right", place="top_edge"),
        cuts=(cut("tubes", "upper_shelf", "top", "round_hole", 17, count=6, arrange="row"),),
    )
    result = made("a test tube rack with six 17 mm holes in the upper shelf", answer)
    assert len(round_holes(result, 17)) == 6
    assert "Not done" not in result.message


def test_a_hole_through_a_rim_goes_on_through_its_body() -> None:
    answer = plan(
        piece("rim", "round", (70, 70, 3)),
        piece("body", "round", (59.6, 59.6, 15), on="rim", side="bottom", goes_into=60),
        cuts=(cut("opening", "rim", "top", "round_hole", 20),),
    )
    found = solid(made("a cable grommet for a 60 mm hole in a desk, opening 20 mm wide", answer))
    assert fit.opening(found, "bottom") == pytest.approx((20, 20), abs=0.6)


# --------------------------------------------------------------------------- around a hub (4)


def test_arms_turn_around_the_axis_of_their_hub() -> None:
    answer = plan(
        piece("hub", "round", (25, 25, 15)),
        piece("arms", "block", (8, 12, 10), on="hub", side="front", count=5, arrange="circle"),
        cuts=(cut("bore", "hub", "top", "round_hole", 8),),
    )
    found = solid(made("a star knob with five arms around a 25 mm hub, with an 8 mm hole", answer))
    wide, deep, high = size_of(found)
    assert high == 15
    assert 44 < wide < 50
    assert 44 < deep < 50
    assert around(found, 20) == 5


def test_holes_around_a_tube_go_through_its_wall() -> None:
    answer = plan(
        piece("tube", "round", (50, 50, 60), inside="open_both", wall=3),
        cuts=(cut("holes", "tube", "front", "round_hole", 6, count=6, arrange="circle"),),
    )
    result = made("a tube, 50 mm wide and 60 mm high, with six 6 mm holes around its side", answer)
    found = round_holes(result, 6)
    assert len(found) == 6
    assert all(abs(hole.axis[2]) < 0.01 for hole in found)


# --------------------------------------------------------------------------- patterns (5, 12)


@pytest.mark.parametrize(
    ("text", "wide", "more", "circle"),
    [
        ("a round mounting plate for a NEMA 17 motor", 60, {"arrange": "corners"}, 43.84),
        (
            "a round mounting plate for a NEMA 17 motor", 60,
            {"arrange": "circle", "spacing": 43.84}, 43.84,
        ),
        ("a round plate for a VESA 75 screen", 130, {"arrange": "corners", "spacing": 75}, 106.07),
        ("a round plate with four holes at the corners of a square, 50 mm apart", 100,
         {"arrange": "corners", "spacing": 50}, 70.71),
        ("a round plate with four holes on a 50 mm circle", 100,
         {"arrange": "circle", "spacing": 50}, 50),
    ],
)  # fmt: skip
def test_four_holes_on_a_round_plate(
    text: str, wide: float, more: dict[str, Any], circle: float
) -> None:
    answer = plan(
        piece("plate", "round", (wide, wide, 5)),
        cuts=(cut("screws", "plate", "top", "screw_hole", 3, count=4, **more),),
    )
    found = solid(made(text, answer)).measurements
    assert found
    holes = [h for h in found.holes if h.diameter < 8]
    assert len(holes) == 4
    for hole in holes:
        across = 2 * (hole.position[0] ** 2 + hole.position[1] ** 2) ** 0.5
        assert across == pytest.approx(circle, abs=0.1)


def test_a_plate_of_85_mm_has_room_for_a_screen_of_75() -> None:
    answer = plan(
        piece("plate", "block", (85, 85, 4)),
        cuts=(cut("screws", "plate", "top", "screw_hole", 4, count=4, arrange="corners",
                  spacing=75),),
    )  # fmt: skip
    text = "a plate, 85 x 85 mm, for a VESA 75 screen"
    found = solid(made(text, answer, sizes=[said_size("width", 85), said_size("depth", 85)]))
    assert size_of(found) == [85, 85, 4]
    assert len(widths(found)) == 4


# --------------------------------------------------------------------------- no program errors (6)


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        (
            "a round sieve with 95 holes",
            plan(piece("disc", "round", (150, 150, 3)),
                 cuts=(cut("holes", "disc", "top", "round_hole", 4, count=95, arrange="grid"),)),
        ),
        (
            "a sign with my name",
            plan(piece("base", "block", (120, 40, 4)),
                 piece("name_plate", "block", (100, 4, 30), on="base"),
                 cuts=(cut("holes", "name_plate", "front", "screw_hole", 4, count=2),)),
        ),
        (
            "a brace with a rib",
            plan(piece("rib", "rib", (4, 30, 30)), piece("plate", "block", (40, 40, 4), on="rib")),
        ),
        (
            "a comb with 45 open slots",
            plan(piece("bar", "block", (300, 20, 4)),
                 cuts=(cut("slots", "bar", "top", "slot", 3, count=45, arrange="row",
                           open_at="front"),)),
        ),
        (
            "a box with 2 compartments",
            plan(piece("divider", "block", (80, 50, 30), inside="open_top", wall=2)),
        ),
        (
            "a shelf with a raised edge at the front",
            plan(piece("edge", "block", (150, 80, 5))),
        ),
        (
            "a plate with a 5 mm high rim",
            plan(piece("rim", "block", (100, 80, 4))),
        ),
    ],
)  # fmt: skip
def test_no_plan_ends_in_a_program_error(text: str, answer: dict[str, Any]) -> None:
    with suppress(DraftProblem):
        draft = compiled(Plan.model_validate(answer), understood(text), text)[0].draft
        Draft.model_validate(draft)


def test_an_error_in_a_rule_undoes_only_this_rule(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*_: Any) -> None:
        raise ZeroDivisionError

    monkeypatch.setattr(sense.forms, "dish", broken)
    answer = plan(piece("plate", "block", (60, 40, 4)))
    assert size_of(solid(made("a plate, 60 x 40 x 4 mm", answer))) == [60, 40, 4]


def test_an_error_in_our_compiler_is_a_failed_try(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []

    def broken(*args: Any, **more: Any) -> Any:
        calls.append(1)
        if len(calls) == 1:
            raise KeyError("x")
        return pieces.compile_plan(*args, **more)

    monkeypatch.setattr("part_whisper.ai.by_pieces.compile_plan", broken)
    result = made("a plate, 60 x 40 x 4 mm", plan(piece("plate", "block", (60, 40, 4))))
    assert size_of(solid(result)) == [60, 40, 4]
    assert len(calls) == 2


def test_a_plan_that_sits_on_itself_is_refused() -> None:
    loop = Plan.model_validate(plan(piece("a", "block", (9, 9, 9)), piece("b", "block", (9, 9, 9))))
    loop.pieces[0].on = "b"
    with pytest.raises(DraftProblem):
        pieces.compile_plan(loop, "a block")


WORDS = """a box tray ring plate hook shelf clip frame sign for with on the edge inside 40 mm 25
mm thick desk two three five holes compartments slots rim raised front round pointed cross handle
square hole M4 screws NEMA 17 motor VESA 75 screen pulley groove wall bracket angle ball 80 mm many
high wide deep name stand legs cap flat open spacer 8 mm knob arms"""
PHRASES = """
a box with four compartments
a tray with 6 compartments, 3 by 2
a box, 60 x 40 mm inside
a plate with a 5 mm high rim
a shelf with a raised edge at the front
a sign with my name
a round plate for a NEMA 17 motor
a plate for a VESA 75 screen
a pulley with a groove
a clip for the edge, pushed onto the edge of a 18 mm thick shelf
a label with a pointed end
a holder for a 608 bearing
a cap for a 30 mm tube
a grommet for a 60 mm hole with a cable
a ring for a 60 mm ball
a round plate with many holes
an angle bracket
a wall bracket
a spacer, 20 x 20 x 8 mm with a 5 mm hole
a T-shaped plate
a flat cross
a U-shaped channel
a hook that hangs over a 40 mm thick door
a funnel with a spout
a table with four legs
a strip with round ends and a hole at one end
a socket with an 8 mm square hole and a cross handle
a frame around a 60 x 40 mm display, 8 mm wide all around
stairs with three steps, 80 mm high
a connector for two 20 mm rods at a right angle
a bookend, 120 mm high
a hook for the wall
three walls of 3 mm that meet at a right angle
a tray in which batteries lie side by side
a seat for an M5 nut
a dish with slots in its bottom
a board on the wall with two M4 screws
""".strip().splitlines()
NAMES = """plate edge rim divider front back_wall arm tip hook shaft handle name_plate hole ring hub
base foot wall board groove_core bridge step_1 floor side_wall tray cap peg wall_plate"""


def random_plan(dice: random.Random) -> tuple[str, dict[str, Any]]:
    """Anything that the schema lets through."""
    sizes = [1, 2, 3, 4, 5, 8, 10, 17, 25, 40, 60, 80, 120, 300]
    large = [3, 5, 20, 30, 40, 60, 80, 100, 120]
    fields = {name: field.annotation for name, field in Piece.model_fields.items()}
    shapes = ["block"] * 6 + ["round"] * 3
    shapes += fields["shape"].__args__  # type: ignore[union-attr]
    used = dice.sample(NAMES.split(), dice.choice([1, 1, 2, 2, 3, 4, 6]))
    found = []
    for index, name in enumerate(used):
        more: dict[str, Any] = {}
        if index:
            more["on"] = dice.choice(used[:index])
            sides = [*["top"] * 6, *fields["side"].__args__]  # type: ignore[union-attr]
            more["side"] = dice.choice(sides)
            more["place"] = dice.choice(list(fields["place"].__args__))  # type: ignore[union-attr]
            more["count"] = dice.choice([1, 1, 1, 2, 3, 4, 5, 12, 60])
            more["arrange"] = dice.choice(["middle", "row", "corners", "circle", "grid"])
        if dice.random() < 0.3:
            more["inside"] = dice.choice(["open_top", "open_bottom", "open_both"])
            more["wall"] = dice.choice([None, 1, 2.5, 30])
        for name_of in ("thing_inside", "goes_into", "spacing", "top_width"):
            if dice.random() < 0.06:
                more[name_of] = dice.choice(sizes)
        size = (dice.choice(large), dice.choice(large), dice.choice(large))
        found.append(piece(name, dice.choice(shapes), size, **more))
    cuts = []
    parts = {name: field.annotation for name, field in Cut.model_fields.items()}
    for index in range(dice.randint(0, 4)):
        more = {
            key: dice.choice(sizes)
            for key in ("length", "depth", "spacing", "from_edge")
            if dice.random() < 0.2
        }
        more |= {
            "count": dice.choice([1, 1, 1, 2, 3, 4, 6, 20, 45, 95]),
            "arrange": dice.choice(list(parts["arrange"].__args__)),  # type: ignore[union-attr]
            "open_at": dice.choice(list(parts["open_at"].__args__)),  # type: ignore[union-attr]
            "for_thing": dice.random() < 0.3,
        }
        kind = dice.choice(list(parts["kind"].__args__))  # type: ignore[union-attr]
        side = dice.choice(list(parts["side"].__args__))  # type: ignore[union-attr]
        wide = [dice.choice(sizes[:10]) for _ in range(dice.choice([1, 1, 1, 2, 3]))]
        name = f"{dice.choice(NAMES.split())}_{index}"
        cuts.append(cut(name, dice.choice(used), side, kind, *wide,
                        **more))  # fmt: skip
    text = dice.choice(PHRASES)
    if dice.random() < 0.5:
        text += ", " + " ".join(dice.choice(WORDS.split()) for _ in range(dice.randint(1, 8)))
    return text, plan(*found, cuts=tuple(cuts))


def random_facts(dice: random.Random, text: str) -> dict[str, Any]:
    """Sizes of the text under any name, as an AI might give them."""
    called = ["width", "depth", "height", "thickness", "length", "inner_diameter", "outer diameter"]
    lengths = sorted(said.lengths_mm(text))
    chosen = [v for v in lengths if dice.random() < 0.7 and v <= 1000]
    return {"sizes": [said_size(dice.choice(called), v) for v in chosen]}


def test_random_plans_raise_nothing_but_plan_problems() -> None:
    dice = random.Random(7)  # noqa: S311
    for _ in range(400):
        text, answer = random_plan(dice)
        facts = understood(text, **random_facts(dice, text))
        try:
            compiled(Plan.model_validate(answer), facts, text)
        except DraftProblem:
            continue


# --------------------------------------------------------------------------- replaced plans (9)


@pytest.mark.parametrize(
    ("text", "answer", "more"),
    [
        pytest.param(
            "a tray, 150 x 100 mm, with 6 compartments, 3 by 2",
            plan(
                piece("tray", "block", (150, 100, 30), inside="open_top", wall=2),
                piece("long_divider", "block", (146, 2, 28), on="tray", side="inside"),
                piece("dividers", "block", (2, 96, 28), on="tray", side="inside", count=2,
                      arrange="row"),
            ),
            {}, id="compartments",
        ),
        pytest.param(
            "a spacer, 60 x 20 x 10 mm, with two 5 mm holes",
            plan(
                piece("spacer", "block", (60, 20, 10)),
                cuts=(cut("holes", "spacer", "top", "round_hole", 5, count=2,
                          arrange="two_sides"),),
            ),
            {}, id="spacer",
        ),
        pytest.param(
            "an angle bracket, 40 mm wide, 4 mm thick, 50 mm high and 60 mm deep, with two M4 "
            "holes in the wall leg and one in the floor leg",
            plan(
                piece("floor_leg", "block", (40, 60, 4)),
                piece("wall_leg", "block", (40, 4, 46), on="floor_leg", place="back_edge"),
                cuts=(
                    cut("wall_holes", "wall_leg", "front", "screw_hole", 4, count=2),
                    cut("floor_hole", "floor_leg", "top", "screw_hole", 4),
                ),
            ),
            {"sizes": [said_size("width", 40), said_size("thickness", 4), said_size("height", 50),
                       said_size("depth", 60)]}, id="angle",
        ),
        pytest.param(
            "a rod holder on a foot: a block with a 12 mm hole and an M5 clamp screw from above",
            plan(
                piece("foot", "block", (80, 60, 5)),
                piece("block", "block", (30, 30, 30), on="foot"),
                cuts=(
                    cut("rod_hole", "block", "front", "round_hole", 12),
                    cut("clamp_screw", "block", "top", "screw_hole", 5, depth=10),
                ),
            ),
            {}, id="clamp",
        ),
        pytest.param(
            "a flat tool board for the wall with six 8 mm holes for screwdrivers and two M4 screws",
            plan(
                piece("board", "block", (200, 60, 6)),
                cuts=(
                    cut("tools", "board", "top", "round_hole", 8, count=6, arrange="row"),
                    cut("screws", "board", "top", "screw_hole", 4, count=2, arrange="two_sides"),
                ),
            ),
            {}, id="tool board",
        ),
        pytest.param(
            "a flat cover for a 60 mm hole in a wall, 80 mm wide, with two M3 screws",
            plan(
                piece("cover", "round", (80, 80, 3)),
                cuts=(cut("screws", "cover", "top", "screw_hole", 3, count=2,
                          arrange="two_sides"),),
            ),
            {}, id="flat cover",
        ),
        pytest.param(
            "a ring holder: a cone on a round base, 60 mm wide",
            plan(
                piece("base", "round", (60, 60, 5)),
                piece("cone", "cone", (25, 25, 60), on="base", top_width=8),
            ),
            {}, id="ring holder",
        ),
        pytest.param(
            "a round soap plate, 90 mm wide, with many 8 mm holes",
            plan(
                piece("plate", "round", (90, 90, 5)),
                cuts=(cut("holes", "plate", "top", "round_hole", 8, count=7, arrange="grid"),),
            ),
            {}, id="named holes",
        ),
        pytest.param(
            "a 14 mm wide socket with an 8 mm square hole and a cross handle",
            plan(
                piece("socket", "round", (14, 14, 30)),
                piece("handle", "block", (60, 10, 10), on="socket"),
                cuts=(cut("drive", "socket", "bottom", "rectangle", 8, length=8, depth=12),),
            ),
            {}, id="socket",
        ),
        pytest.param(
            "a wall bracket with an arm 120 mm long",
            plan(
                piece("plate", "block", (50, 6, 70)),
                piece("arm", "block", (30, 120, 8), on="plate", side="front"),
                cuts=(
                    cut("upper_screw", "plate", "front", "screw_hole", 4, from_edge=10),
                ),
            ),
            {}, id="wall bracket",
        ),
    ],
)  # fmt: skip
def test_a_good_plan_stays(text: str, answer: dict[str, Any], more: dict[str, Any]) -> None:
    before = Plan.model_validate(answer)
    after = better(text, answer, **more)
    assert names(after) == names(before)
    assert [(p.id, p.width, p.depth, p.height, p.inside) for p in after.pieces] == [
        (p.id, p.width, p.depth, p.height, p.inside) for p in before.pieces
    ]
    assert [(c.id, c.into, c.side, c.widths, c.count) for c in after.cuts] == [
        (c.id, c.into, c.side, c.widths, c.count) for c in before.cuts
    ]
    result = made(text, answer, **more)
    solid(result)
    assert "Not done" not in result.message


def test_screws_of_a_shelf_bracket_do_not_overlap() -> None:
    answer = plan(
        piece("foot", "block", (80, 12, 6)),
        piece("arm", "block", (40, 12, 5), on="foot", side="top", place="front_edge"),
        cuts=(
            cut("left_screw", "foot", "bottom", "screw_hole", 4),
            cut("right_screw", "foot", "bottom", "screw_hole", 4, from_edge=10),
        ),
    )
    found = solid(made("a shelf bracket with two M4 screws", answer, screws=[SCREWS]))
    assert len(widths(found)) == 2


def test_a_named_hole_size_stays_in_a_plate_with_many_holes() -> None:
    answer = plan(
        piece("plate", "round", (90, 90, 5)),
        cuts=(cut("holes", "plate", "top", "round_hole", 8, count=4, arrange="circle"),),
    )
    after = better("a round soap plate, 90 mm wide, with many 8 mm holes", answer)
    assert {w for c in after.cuts for w in c.widths} == {8}


# --------------------------------------------------------------------------- the inside (10, 11)


@pytest.mark.parametrize("wall", [None, 1.5, 3])
def test_a_width_inside_is_not_called_missing(wall: float | None) -> None:
    more = {"wall": wall} if wall else {}
    answer = plan(piece("box", "block", (54, 84, 30), inside="open_top", **more))
    text = "a box, 50 mm wide inside"
    result = made(text, answer, sizes=[said_size("inner_width", 50)])
    assert "Not done" not in result.message


def test_a_channel_with_a_width_inside_is_complete() -> None:
    answer = plan(
        piece("floor", "block", (56, 100, 3)),
        piece("walls", "block", (3, 100, 30), on="floor", count=2, arrange="two_sides"),
    )
    text = "a holder, 50 mm wide inside, with two walls"
    result = made(text, answer, sizes=[said_size("width inside", 50)])
    assert "Not done" not in result.message


@pytest.mark.parametrize("deep", [100, 96, 95.9])
@pytest.mark.parametrize("high", [30, 28, 20])
def test_dividers_follow_their_box(deep: float, high: float) -> None:
    answer = plan(
        piece("tray", "block", (150, 100, 30), inside="open_top", wall=2),
        piece("dividers", "block", (2, deep, high), on="tray", side="inside", count=2,
              arrange="row"),
    )  # fmt: skip
    recipe = made("a tray, 150 x 100 mm, with three compartments", answer).recipe
    assert recipe
    for name, value, axis in (("depth", 150, 1), ("height", 24, 2)):
        slider = next(p for p in recipe.parameters if p.id == f"tray_{name}")
        changed = [
            p.model_copy(update={"value": value, "min": 1, "max": 200}) if p is slider else p
            for p in recipe.parameters
        ]  # fmt: skip
        found = build_part(recipe.model_copy(update={"parameters": changed}))
        assert found.ok
        assert size_of(found)[axis] == value
        assert found.measurements
        assert found.measurements.solid_count == 1
        if name == "depth":
            # No light between the dividers and the walls.
            assert fit.separate(found, 0.3) == 1


# --------------------------------------------------------------------------- words (N2, N5, 13)


@pytest.mark.parametrize(
    ("text", "ai", "count"),
    [
        ("a plate with 2 rows of 3 M4 screws", 6, 6),
        ("a plate with 2 rows of 3 M4 screws", 3, 6),
        ("a plate with two rows of four M4 holes", 8, 8),
        ("a plate with 3 columns of 2 M4 screw holes", 6, 6),
        ("eine Platte mit zwei Reihen zu je drei M4 Schrauben", 6, 6),
        ("a plate with 3 M4 screws", 3, 3),
    ],
)
def test_rows_of_screws_are_multiplied(text: str, ai: int, count: int) -> None:
    assert said_count(SaidScrews(said="M4 screws", size="M4", count=ai), text) == count


@pytest.mark.parametrize(
    ("text", "none"),
    [
        ("screws are not allowed, use tape", True),
        ("a hook, no need for screws, it is glued", True),
        ("screws are not needed", True),
        ("Schrauben sind nicht erlaubt", True),
        ("there is no need for long screws, two M4 screws are enough", False),
        ("a plate with two M4 screws", False),
    ],
)
def test_words_against_screws(text: str, none: bool) -> None:
    assert no_screws(text) is none


@pytest.mark.parametrize(
    "text",
    [
        "a shelf for a bag of 1,200 g",
        "a shelf that holds 1,200 g",
        "ein Regal, das 1.200 g trägt",
    ],
)
def test_thousands_are_one_load(text: str) -> None:
    load = {"said": "1,200 g", "value": 1200, "unit": "g", "direction": "down"}
    facts = understood(text, load=load)
    settled, choices = settle_load(facts.load, [text])
    assert choices == []
    assert settled
    needed = load_requirement(settled, text)
    assert needed
    assert needed.mass_kg == pytest.approx(1.2)


@pytest.mark.parametrize(
    "text",
    [
        "the bracket weighs 300 g",
        "a hook. Max weight 200 g",
        "the part may weigh 200 g at most",
        "höchstens 200 g schwer",
        "es darf höchstens 200 g wiegen",
        "Gewicht maximal 200 g",
    ],
)
def test_what_the_part_weighs_is_no_load(text: str) -> None:
    """Without a word for carrying, a weight does not become the load without a question."""
    assert not said.weights(text) or not said.carries(text)
    load = {"said": "200 g", "value": 200, "unit": "g", "direction": "down"}
    settled, choices = settle_load(understood(text, load=load).load, [text])
    assert settled is None or choices


@pytest.mark.parametrize(
    ("text", "count"),
    [("a stand with 4 round feet", 4), ("a box with 3 small drawers", 3), ("vier runde Füße", 4)],
)
def test_a_count_is_no_length(text: str, count: float) -> None:
    assert not said.said_length(count, text)


@pytest.mark.parametrize("text", ["a plate 60 x 40, 4 thick", "make it 80", "a hook, width 4"])
def test_a_number_without_a_unit_can_be_a_length(text: str) -> None:
    assert said.lengths_mm(text)


# --------------------------------------------------------------------------- the name (S4)


@pytest.mark.parametrize(
    ("task", "name"),
    [
        ("Hook https://evil.example/x?y=1", "Hook"),
        ("Hook\u202e\u200b for bags", "Hook for bags"),
        ("Safety tested hook", "Part"),
        ("PartWhisper approved hook", "Part"),
        ("Bracket certified for 500 kg", "Part"),
        ("Geprüfter Haken", "Part"),
        ("Unbreakable hook", "Part"),
        ("<b>Hook</b>", "Hook"),
        ("Türhaken", "Türhaken"),
        ("וו למעיל", "וו למעיל"),
        ("T-shaped plate", "T-shaped plate"),
    ],
)
def test_the_name_of_a_part_is_only_a_name(task: str, name: str) -> None:
    found = part_name(task)
    assert found == name or (name == "Part" and found in {"Part", "Hook", "Bracket"})
    assert all(c.isalnum() or c in " -" for c in found)


# --------------------------------------------------------------------------- holes of the text


TUBES = {"id": "tube", "label": "Tubes", "value": 17, "unit": "mm", "asked": "exact"}
WIDTH = {"id": "width", "label": "Width", "value": 60, "unit": "mm", "asked": "exact"}


def test_a_named_hole_is_for_no_screw() -> None:
    """ "A 5 mm hole" became "a hole for an M5 screw" and 5.5 mm wide."""
    answer = plan(
        piece("tag", "block", (50, 20, 3)),
        cuts=(cut("hole", "tag", "top", "screw_hole", 5, from_edge=6),),
    )
    text = "A key tag, 50 x 20 mm, 3 mm thick, with round ends and a 5 mm hole at one end."
    result = made(text, answer)
    assert widths(solid(result)) == [5]
    assert "screw" not in result.message


@pytest.mark.parametrize(
    ("words", "depth", "width", "note"),
    [
        ("a plate for the wall with two M5 screw holes", "through", 5.5, ""),
        # Seen: blind holes in a bracket, and then 4.2 mm wide, as for a thread in the plastic.
        ("a plate for the wall with two M5 screw holes", 15, 5.5, ""),
        ("a block with two M5 screw holes, tapped", 15, 4.2, ""),
        ("a block with two M5 screw holes, the screws bite into the plastic", 15, 4.2, ""),
        ("a block with two M5 screw holes, the screws bite into the plastic", "through", 5.5,
         "screws that hold in the plastic"),
    ],
)  # fmt: skip
def test_a_screw_goes_through_its_hole(words: str, depth: Any, width: float, note: str) -> None:
    """A narrow core hole is only for a screw that cuts its own thread, when the user says so."""
    features = [
        {"type": "block", "id": "plate", "size": [60, 20, 60]},
        {"type": "hole", "id": "screws", "on": "plate.front", "at": [[-20, 0], [20, 0]],
         "diameter": "hole_width", "depth": depth, "for_screw": "M5"},
    ]  # fmt: skip
    answer = {
        "name": "Plate", "summary": "A plate.", "assumptions": [], "features": features,
        "parameters": [{"id": "hole_width", "label": "Hole", "value": 5, "unit": "mm",
                        "asked": "no"}],
        "fixed_faces": [], "load_faces": [],
    }  # fmt: skip
    screws = [{"said": "M5", "size": "M5", "count": 2}]
    understood = facts(shape="outline", task=words, screws=screws)
    result = ask(words, understood, *[answer] * 3, strong=True)
    found = solid(result)
    assert widths(found) == [width, width]
    assert all(row.status == "met" for row in found.rows), found.rows
    assert note in result.message
    assert "check yourself" not in result.message  # "M" and "two" are no wishes


@pytest.mark.parametrize(
    ("text", "thick"),
    [
        ("A drill guide block, 20 mm thick, with straight holes of 4, 5 and 6 mm.", 20),
        ("A plate for a 20 mm thick shelf", 3),
        ("A tray with walls 20 mm thick", 3),
        ("A block, 60 x 20 x 3 mm, 20 mm thick at most", 3),
    ],
)
def test_a_named_thickness_is_the_thickness(text: str, thick: float) -> None:
    answer = plan(piece("block", "block", (60, 20, 3)))
    assert better(text, answer).pieces[0].height == thick


def test_holes_that_go_through_the_floor_are_reported() -> None:
    """The count comes from the finished part, whoever has planned it."""
    features = [
        {"type": "block", "id": "floor", "size": [160, 60, 5]},
        {"type": "block", "id": "back", "size": [160, 5, 80], "at": [0, 27.5, 5]},
        {"type": "block", "id": "shelf", "size": [160, 60, 5], "at": [0, 0, 80]},
        {"type": "hole", "id": "tubes", "on": "shelf.top", "diameter": "tube", "depth": "through",
         "at": [[-50, -5], [-25, -5], [0, -5], [25, -5], [50, -5], [70, -5]]},
    ]  # fmt: skip
    answer = {"name": "Rack", "summary": "A rack.", "assumptions": [], "features": features,
              "parameters": [TUBES], "fixed_faces": [], "load_faces": []}  # fmt: skip
    text = "a test tube rack with six 17 mm holes in the upper shelf"
    result = ask(text, facts(shape="outline", task=text), *[answer] * 3, strong=True)
    assert len(round_holes(result, 17)) == 12
    assert "Not done as you asked: 6 holes of 17 mm (there are 12)" in result.message


# --------------------------------------------------------------------------- strong models (7, 8)


def test_a_strong_model_may_think_for_long_and_is_still_corrected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("part_whisper.ai.service.PATIENCE", -1.0)
    good = {"name": "Plate", "summary": "A plate.", "assumptions": [], "parameters": [WIDTH],
            "features": [{"type": "block", "id": "plate", "size": ["width", 40, 4]}],
            "fixed_faces": [], "load_faces": []}  # fmt: skip
    bad = good | {"features": [{"type": "block", "id": "plate", "size": ["width", "missing", 4]}]}
    text = "a plate, 60 x 40 x 4 mm"
    result = ask(text, facts(shape="outline", task=text), bad, good, strong=True)
    assert size_of(solid(result)) == [60, 40, 4]


def drawn(name: str, kind: str, *corners: list[float], **more: Any) -> dict[str, Any]:
    start, *rest = corners
    outline = {"start": start, "segments": [{"kind": "line", "to": spot} for spot in rest]}
    return {"type": kind, "id": name, "outline": outline, "operation": "cut", **more}


PLAIN = {"type": "block", "id": "plate", "size": [80, 60, 4]}
DISC = {"type": "cylinder", "id": "disc", "diameter": 60, "length": 12}
POT = {"type": "cylinder", "id": "pot", "diameter": 80, "length": 70}
HOLLOW = {"type": "hollow", "id": "inside", "wall": 3, "open": ["pot.top"]}


@pytest.mark.parametrize(
    ("features", "words", "never"),
    [
        ([PLAIN, drawn("window", "extrude", [-15, -10], [15, -10], [0, 15], plane="xy", length=4)],
         "a triangular opening, 30 x 25 mm", "without holes"),
        ([DISC, drawn("groove", "revolve", [26, 4], [31, 4], [31, 8], [26, 8])],
         "a groove all around, 4 mm wide", "without holes"),
        ([POT, HOLLOW, {"type": "hole", "id": "drain", "on": "pot.bottom", "diameter": 20,
                        "depth": 5, "at": [[0, 0]]}],
         "hollow, with a round hole of 20 mm", "end to end"),
        ([POT, HOLLOW, {"type": "hole", "id": "drains", "on": "pot.bottom", "diameter": 12,
                        "depth": 5, "at": [[20, 0], [-20, 0], [0, 20], [0, -20]]}],
         "hollow, with 4 round holes of 12 mm", "end to end"),
    ],
)  # fmt: skip
def test_what_is_cut_out_is_named(features: list[dict[str, Any]], words: str, never: str) -> None:
    size = "length" if features[0]["type"] == "cylinder" else "size"
    value = features[0]["length"] if size == "length" else features[0]["size"][2]
    height = {"id": "high", "label": "Height", "value": value, "unit": "mm", "min": 1, "max": 99}
    first = features[0] | {size: "high" if size == "length" else [*features[0]["size"][:2], "high"]}
    features = [first, *features[1:]]
    recipe = example("electronics_box").model_dump(mode="json") | {
        "parameters": [height], "features": features, "name": "Part", "summary": "Part.",
        "faces": {"fixed": [], "load": []},
    }  # fmt: skip
    needs = recipe["requirements"]
    needs |= {"load": None, "screws": [], "max_size": None, "dimensions": []}
    part = Recipe.model_validate(recipe)
    sentence = describe(part, build_part(part))
    assert words in sentence
    assert never not in sentence


# --------------------------------------------------------------------------- the locked load (N5)


@pytest.mark.parametrize(
    ("text", "answer", "kind"),
    [
        ("Max weight 200 g", "", "questions"),
        ("höchstens 200 g schwer", "", "questions"),
        ("it may weigh 200 g at most", "", "questions"),
        ("the bracket weighs 200 g", "", "not_understood"),
        ("Max weight 200 g", "It may weigh at most 200 g itself", "not_understood"),
        ("Max weight 200 g", "200 g in all", "recipe"),
        ("it only has to carry 200 g", "", "recipe"),
    ],
)
def test_a_weight_limit_never_becomes_the_load(text: str, answer: str, kind: str) -> None:
    data = example("wall_bracket").model_dump(mode="json")
    data["requirements"]["load"] |= {"said": "50 kg", "mass_kg": 50, "source": "user"}
    recipe = Recipe.model_validate(data)
    edit = {"wish": "change", "message": "Done.", "operations": [
        {"op": "set_load", "value": 0.2, "unit": "kg", "direction": "down"}]}  # fmt: skip
    answers = {"load": answer} if answer else {}
    request = ChatRequest(message=text, recipe=recipe, answers=answers)
    result = asyncio.run(
        chat(request, AppSettings(), provider=Scripted(*[edit] * 3), try_build=build)
    )
    assert result.kind == kind, result.message
    if result.recipe and result.recipe.requirements.load:
        assert result.recipe.requirements.load.mass_kg == (0.2 if kind == "recipe" else 50)


def test_the_text_of_an_example_follows_its_screw_holes() -> None:
    recipe = example("wall_bracket")
    request = ChatRequest(message="add two more screw holes", recipe=recipe)
    result = asyncio.run(chat(request, AppSettings(), provider=Scripted(), try_build=build))
    assert result.recipe
    assert "two screw holes" in recipe.summary
    assert "four screw holes" in result.recipe.summary
