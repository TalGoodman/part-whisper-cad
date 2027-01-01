"""Sentences of users with the meaning that a careful reader gives them.

A reviewer wrote the collection without running the code. It keeps a rule for one sentence from
breaking another one: whoever changes a rule in `said.py` sees all the others here. To add a
sentence, decide what it means first, and run the code only then.

The fields: `load` and `own` (the limit for the weight of the part) hold a weight, "none" or "ask".
`screws` and `holes` are numbers, `plain` are widths of holes that are for no screw, `screw_holes`
are sizes that are for one, `through` says how far a hole goes, and `counts` are other things.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from part_whisper.ai import said, sense
from part_whisper.ai.facts import SaidLoad, SaidScrews, newtons, said_count, settle_load
from part_whisper.ai.guard import ROOMS, missing_counts
from part_whisper.ai.plan import Plan
from part_whisper.ai.wishes import holes_in_all, weights_left_out
from tests.ai.test_by_pieces import cut, piece, plan

SENTENCES: list[dict[str, Any]] = json.loads(
    (Path(__file__).parent / "data" / "sentences.json").read_text(encoding="utf-8")
)


def _with(field: str, useful: Callable[[Any], bool] = bool) -> Any:
    found = [entry for entry in SENTENCES if field in entry and useful(entry[field])]
    return pytest.mark.parametrize("entry", found, ids=[entry["text"][:70] for entry in found])


def _load(weight: str) -> SaidLoad:
    number, unit = weight.split()
    value = float(number)
    if unit == "oz":
        value, unit = round(value * 28.35, 1), "g"
    return SaidLoad.model_validate(
        {"said": weight, "value": value, "unit": unit, "direction": "down"}
    )


def _same(one: SaidLoad, two: SaidLoad) -> bool:
    return abs(newtons(one) - newtons(two)) <= 0.03 * newtons(two)


def _accepted(load: str | list[str]) -> list[str]:
    return [load] if isinstance(load, str) else load


def _weights(load: str | list[str]) -> list[str]:
    return [answer for answer in _accepted(load) if answer not in {"none", "ask"}]


def test_the_collection_is_complete() -> None:
    assert len(SENTENCES) >= 349
    assert len({entry["text"] for entry in SENTENCES}) == len(SENTENCES)


@_with("load", lambda load: bool(_weights(load)))
def test_a_load_is_never_lost_and_never_wrong(entry: dict[str, Any]) -> None:
    """The AI has read the right load, and our code may not take it away or change it."""
    weights = _weights(entry["load"])
    load, choices = settle_load(_load(weights[0]), [entry["text"]])
    if choices:
        assert "ask" in _accepted(entry["load"]), choices
    else:
        assert load
        assert any(_same(load, _load(weight)) for weight in weights)


@_with("own", lambda own: own != "none")
def test_a_weight_limit_is_no_load_and_is_named(entry: dict[str, Any]) -> None:
    """The AI has taken the weight limit for the load."""
    own = _load(entry["own"])
    load, choices = settle_load(own, [entry["text"]])
    assert choices or not (load and _same(load, own))
    assert weights_left_out(entry["text"], None)


@_with("load", lambda load: _accepted(load) == ["ask"])
def test_an_unclear_weight_gets_a_question(entry: dict[str, Any]) -> None:
    weight = said.weights(entry["text"])[0]
    assert settle_load(_load(f"{weight.value:g} {weight.unit}"), [entry["text"]])[1]


@_with("screws")
def test_the_number_of_screws(entry: dict[str, Any]) -> None:
    for size, number in entry["screws"].items():
        for guess in {number, 1, 2, 3, 4} if isinstance(number, int) else {1, 2}:
            screws = SaidScrews(said=f"{size} screws", size=size, count=guess)
            count = said_count(screws, entry["text"])
            # None: the text names no number, and the one of the AI stays.
            assert count in ({number, None} if isinstance(number, int) else {guess, None})


@_with("holes")
def test_the_number_of_holes(entry: dict[str, Any]) -> None:
    wanted = {float(size): number for size, number in entry["holes"].items()}
    found = holes_in_all(entry["text"])
    for size, number in found.items():
        near = [count for width, count in wanted.items() if abs(width - size) < 0.1]
        assert near == [number]
    holes = tuple(
        cut(f"holes_{i}", "plate", "top", "round_hole", size, count=number)
        for i, (size, number) in enumerate(wanted.items())
    )
    answer = Plan.model_validate(plan(piece("plate", "block", (200, 100, 5)), cuts=holes))
    assert [m for m in missing_counts(answer, entry["text"]) if "hole" in m[1]] == []


def _kind(text: str, width: float) -> str:
    answer = Plan.model_validate(
        plan(
            piece("plate", "block", (200, 100, 5)),
            cuts=(cut("hole", "plate", "top", "screw_hole", width),),
        )
    )
    sense._right_kinds(answer, text, set())
    return answer.cuts[0].kind


@_with("plain")
def test_plain_holes_keep_their_width(entry: dict[str, Any]) -> None:
    assert {_kind(entry["text"], width) for width in entry["plain"]} == {"round_hole"}


@_with("screw_holes")
def test_screw_holes_get_room_for_the_screw(entry: dict[str, Any]) -> None:
    sizes = [float(str(size).removeprefix("M")) for size in entry["screw_holes"]]
    assert {_kind(entry["text"], width) for width in sizes} == {"screw_hole"}


@_with("through")
def test_how_far_a_hole_goes(entry: dict[str, Any]) -> None:
    sizes = [*entry.get("plain", ()), *said.lengths_mm(entry["text"]), 10]
    answer = Plan.model_validate(
        plan(
            piece("back", "block", (140, 6, 60)),
            piece("arm", "block", (8, 60, 30), on="back", side="front", count=2),
            cuts=(cut("rod_hole", "arm", "left", "round_hole", sizes[0]),),
        )
    )
    sense._through_both(answer, entry["text"])
    assert answer.cuts[0].goes_on == {"pair": "pair", "all": "all", "first": ""}[entry["through"]]


@_with("counts")
def test_things_are_counted_in_all_places(entry: dict[str, Any]) -> None:
    for thing, number in entry["counts"].items():
        if number < 2 or ROOMS.search(thing):
            continue  # rooms need walls: see test_by_pieces.py
        name = thing.removesuffix("s")
        answer = Plan.model_validate(
            plan(
                piece("plate", "block", (200, 8, 120)),
                piece(name, "round", (8, 30, 8), on="plate", side="front", count=number),
                cuts=(cut(f"{name}_cut", "plate", "top", "slot", 6, count=number),),
            )
        )
        missing = [m for m in missing_counts(answer, entry["text"]) if m[1].startswith(name[:4])]
        assert missing == []
