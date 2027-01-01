"""The checks of free_shapes.json notice a part that misses its point, and accept a good one.

The bad parts are the ones that a trial with untuned descriptions has really given.
"""

from __future__ import annotations

from typing import Any

import pytest
from evals.run import Case, judge, load_cases

from evals import fit
from part_whisper.ai.by_pieces import compiled
from part_whisper.ai.describe import describe, part_name
from part_whisper.ai.draft import Draft, complete
from part_whisper.ai.pieces import compile_plan
from part_whisper.ai.plan import Plan
from part_whisper.contracts import ChatResult
from part_whisper.geometry import build_part
from part_whisper.geometry import describe as measure
from tests.ai.test_by_pieces import cut, made, piece, plan, solid, understood

CASES = {case.id: case for case in load_cases(only="free_shapes")}
CAP = piece("cap", "block", (34, 34, 14), inside="open_bottom", wall=2)


def verdict(case: Case, answer: dict[str, Any], *, repaired: bool) -> set[str]:
    """The checks that fail. A bad part is made without the rules that would repair it."""
    text = case.message if repaired else "a thing"
    screws = [{"said": "six M4", "size": "M4", "count": 6}] if "six M4" in text else []
    facts = understood(text, screws=screws)
    made = (
        compiled(Plan.model_validate(answer), facts, text)[0]
        if repaired
        else compile_plan(Plan.model_validate(answer), text)
    )
    recipe, _ = complete(Draft.model_validate(made.draft), facts, text)
    built = measure(build_part(recipe))
    assert built.ok
    found = judge(
        case,
        ChatResult(
            kind="recipe",
            message=describe(recipe, built, part_name("")) + " letters" * ("sign" in case.id),
            recipe=recipe,
        ),
        built,
    )
    return {check["check"] for check in found["checks"] if check["state"] != "passed"}


BAD: list[tuple[str, dict[str, Any], str]] = [
    ("bookend", plan(piece("block", "block", (80, 40, 120))), "filled"),
    (
        "cable_comb",
        plan(piece("plate", "block", (80, 30, 5)),
             cuts=(cut("s", "plate", "top", "slot", 6.4, length=20, count=5, arrange="row"),)),
        "places",
    ),
    (
        "door_sign",
        plan(piece("sign", "block", (120, 40, 4)),
             cuts=(cut("name", "sign", "top", "rectangle", 20, length=80),)),
        "filled",
    ),
    (
        "drill_guide",
        plan(piece("block", "block", (40, 25, 20)),
             cuts=(cut("h", "block", "top", "round_hole", 4, 5, count=2, arrange="row"),)),
        "holes",
    ),
    ("funnel", plan(piece("cup", "round", (80, 80, 60), inside="open_top", wall=2)), "funnel"),
    ("motor_mount", plan(piece("plate", "block", (60, 60, 5))), "hole_square"),
    (
        "t_plate",
        plan(piece("bar", "block", (60, 15, 3)),
             piece("leg", "block", (15, 45, 3), on="bar", side="back", place="left_edge"),
             cuts=(cut("h", "bar", "top", "screw_hole", 4, count=4, arrange="row"),)),
        "outline",
    ),
    ("tube_cap", plan(piece("c", "round", (34, 34, 14), inside="open_bottom", wall=2)), "corners"),
    ("steps", plan(piece("tower", "block", (60, 30, 60))), "stairs"),
    (
        "switch_plate",
        plan(piece("cube", "block", (80, 80, 64)),
             cuts=(cut("h", "cube", "front", "round_hole", 60),)),
        "thin",
    ),
    (
        "card_holder",
        plan(piece("block", "block", (60, 40, 15)),
             cuts=(cut("s", "block", "top", "slot", 1.6, length=6, depth=8),)),
        "place_length",
    ),
    (
        "corner_guard",
        plan(piece("a", "block", (40, 3, 3)), piece("b", "block", (3, 40, 3), on="a", side="back")),
        "corner_walls",
    ),
]  # fmt: skip


@pytest.mark.parametrize(("name", "answer", "check"), BAD, ids=[name for name, _, _ in BAD])
def test_a_part_that_misses_its_point_fails(name: str, answer: dict[str, Any], check: str) -> None:
    assert check in verdict(CASES[name], answer, repaired=False)


GOOD: list[tuple[str, dict[str, Any]]] = [
    (
        "bookend",
        plan(piece("foot", "block", (100, 80, 4)),
             piece("wall", "block", (100, 4, 116), on="foot", side="top", place="back_edge")),
    ),
    ("funnel", plan(piece("cone", "cone", (80, 80, 60), top_width=10, inside="open_both", wall=2))),
    ("motor_mount", plan(piece("plate", "block", (60, 60, 5)))),
    (
        "t_plate",
        plan(piece("plate", "block", (70, 70, 3)),
             cuts=(cut("h", "plate", "top", "screw_hole", 4, count=6, arrange="grid"),)),
    ),
    (
        "cable_comb",
        plan(piece("plate", "block", (80, 30, 5)),
             cuts=(cut("s", "plate", "top", "slot", 6, count=5, arrange="row", open_at="front",
                       for_thing=True),)),
    ),
    (
        "steps",
        plan(piece("step1", "block", (60, 30, 20)),
             piece("step2", "block", (60, 30, 20), on="step1"),
             piece("step3", "block", (60, 30, 20), on="step2")),
    ),
    (
        "drill_guide",
        plan(piece("block", "block", (40, 20, 20)),
             cuts=(cut("h", "block", "top", "round_hole", 4, 5, 6, count=3, arrange="row"),)),
    ),
    (
        "switch_plate",
        plan(piece("plate", "block", (80, 80, 4)),
             cuts=(cut("h", "plate", "top", "round_hole", 60),)),
    ),
    (
        "corner_guard",
        plan(piece("x", "block", (40, 40, 3)),
             piece("y", "block", (40, 3, 40), on="x", side="top", place="back_edge"),
             piece("z", "block", (3, 40, 40), on="x", side="top", place="left_edge")),
    ),
]  # fmt: skip


@pytest.mark.parametrize(("name", "answer"), GOOD, ids=[name for name, _ in GOOD])
def test_a_good_part_passes(name: str, answer: dict[str, Any]) -> None:
    assert verdict(CASES[name], answer, repaired=True) == set()


def test_legs_are_counted_in_a_level_cut() -> None:
    answer = plan(
        piece("top", "block", (80, 50, 4)),
        piece("legs", "round", (6, 6, 38), on="top", side="bottom", count=4, arrange="corners"),
    )
    found = solid(made("a small table with four legs", answer))
    assert fit.separate(found, 0.2) == 4
    assert fit.separate(found, 0.97) == 1
