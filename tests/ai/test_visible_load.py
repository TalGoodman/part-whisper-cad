"""The load of the strength check is always visible, and no fix of one sentence breaks another.

The cases come from the last code and security reviews of Milestone 1.
"""

from __future__ import annotations

import asyncio

import pytest

from part_whisper.ai import chat, said
from part_whisper.ai.facts import SaidLoad, SaidScrews, said_count, settle_load
from part_whisper.ai.wishes import holes_in_all
from part_whisper.ai.wording import for_user, plain_name
from part_whisper.contracts import ChatRequest
from part_whisper.server.models import AppSettings
from tests.ai.helpers import Scripted, example, facts
from tests.ai.test_by_pieces import piece, plan
from tests.ai.test_repair import ask

LOAD = SaidLoad(said="5 kg", value=5, unit="kg", direction="down")


@pytest.mark.parametrize(
    ("text", "load"),
    [
        ("Plate 80 x 60 x 5 mm that holds a shelf, at most 60 g of filament please", None),
        ("Plate 80 x 60 x 5 mm that holds my headphones, use less than 40 g of plastic", None),
        ("Platte 80 x 60 x 5 mm, die meine Kopfhörer hält, maximal 40 g Material", None),
        ("מחזיק לטלפון עד 30 גרם", None),
        ("Plate 80 x 60 x 5 mm for hanging plants, use less than 50 g of plastic", 50),
        ("Plate 80 x 60 x 5 mm to hang up towels, max 30 g", 30),
        ("Plate 80 x 60 x 5 mm that holds 5 kg", None),
    ],
)
def test_the_load_is_never_silent(text: str, load: float | None) -> None:
    """A weight is the load and the answer says so, or it is asked about, or named as left out."""
    read = {"said": f"{load} g", "value": load, "unit": "g", "direction": "down"} if load else None
    answer = plan(piece("plate", "block", (80, 60, 5)))
    result = ask(text, facts(shape="outline", task=text, load=read), *[answer] * 3)
    if result.recipe is None:
        assert result.questions
    elif result.recipe.requirements.load:
        assert "The strength check uses" in result.message
    else:
        assert "Not done as you asked" in result.message


@pytest.mark.parametrize(
    ("text", "ai", "count"),
    [
        ("Plate with 3 M4 screws on the long side, one in the middle", 3, 3),
        ("Bracket with 3 M4 screws on the back, one at the top and two below", 3, 3),
        ("Hook plate with 2 M4 screws in the plate, one above the hook", 2, 2),
        ("Plate, two M4 screws at the top, one at the bottom", 3, 3),
        ("Plate, three M4 screws along the top edge and two along the bottom", 5, 5),
        ("Plate, three M4 screws along the top edge and two along the bottom", 3, 5),
        ("Plate, three M4 screws across the top and two across the bottom", 2, 5),
        ("Corner shelf with two M4 screws in the corner", 2, 2),
    ],
)
def test_a_detail_about_the_screws_adds_none(text: str, ai: int, count: int) -> None:
    screws = SaidScrews(said="M4 screws", size="M4", count=ai)
    assert (said_count(screws, text) or ai) == count


@pytest.mark.parametrize(
    ("text", "four"),
    [
        ("M4 screws in the corners", True),
        ("M4 screws in each corner", True),
        ("M4 screws in the corner", False),
        ("M4 screws at the corner of the wall", False),
        ("a triangle plate with M4 screws in the corners", False),
    ],
)
def test_corners_are_four_only_when_all_are_meant(text: str, four: bool) -> None:
    assert said.in_the_corners(text) is four


BOTH = "5 kg, and it may weigh at most 3 kg itself"


def test_an_answer_with_a_load_and_a_limit_keeps_the_load() -> None:
    text = "A hook for a coat, should weigh around 3 kg. It must hold 5 kg"
    assert BOTH in settle_load(LOAD, [text])[1]
    load, choices = settle_load(LOAD, [BOTH, text], sure=True)
    assert load
    assert (load.value, load.unit, choices) == (5, "kg", [])


@pytest.mark.parametrize(
    ("text", "both"),
    [
        (
            "Regalträger für 15 kg, der Träger selbst soll unter 120 g wiegen",
            "15 kg, and it may weigh at most 120 g itself",
        ),
        (
            "Camera holder for a 650 g camera and please keep the holder below 70 g",
            "650 g, and it may weigh at most 70 g itself",
        ),
        (
            'מתלה לתיק של 5 ק"ג, והמתלה עצמו לא יותר מ-60 גרם',
            "5 kg, and it may weigh at most 60 g itself",
        ),
    ],
)
def test_the_question_offers_a_load_with_a_limit(text: str, both: str) -> None:
    assert both in settle_load(LOAD, [text])[1]


@pytest.mark.parametrize(
    ("text", "own"),
    [
        ("Bag clip that isn't heavier than 20 g", "20 g"),
        ("The bag isn't heavier than 5 kg", ""),
        ("המדף עצמו לא ישקול יותר מ-200 גרם", "200 גרם"),
        ("המתלה צריך לשקול עד 200 גרם", "200 גרם"),
        ("לחלק עצמו מותר לשקול לכל היותר 200 גרם", "200 גרם"),
        ('וו לתיק. התיק עצמו שוקל 5 ק"ג', ""),
        ("Rack for 10 kg and small weights 1 kg", ""),
        ("The shelf carries 20 kg, at most 2 kg per hook", ""),
        ("Coat rack for 20 kg, weight per hook at most 2 kg", ""),
    ],
)
def test_whose_weight_it_is(text: str, own: str) -> None:
    assert said.own_weight(text) == own


@pytest.mark.parametrize(
    ("text", "holes"),
    [
        ("two 5 mm holes at the top and two 5 mm holes at the bottom", {5.0: 4}),
        ("two 6 mm holes on each side", {6.0: 4}),
        ("four 5 mm holes", {5.0: 4}),
        ("a plate for my wall", {}),
    ],
)
def test_holes_in_all_places_are_added(text: str, holes: dict[float, int]) -> None:
    assert holes_in_all(text) == holes


def test_a_change_names_every_weight_that_is_not_the_load() -> None:
    recipe = example("wall_bracket")
    edit = {"wish": "change", "message": "Done.", "operations": [
        {"op": "set_value", "parameter": "width", "value": 70}]}  # fmt: skip
    text = "Make it 70 mm wide. The lamp is 5 kg and the shade is 20 kg"
    request = ChatRequest(message=text, recipe=recipe)
    result = asyncio.run(chat(request, AppSettings(), provider=Scripted(*[edit] * 3)))
    assert result.recipe
    assert "20 kg" in result.message


@pytest.mark.parametrize(
    ("name", "shown"),
    [
        ("reinforcement_rib", "rib"),
        ("width", "width"),
        ("grip_length", "grip length"),
        ("approved", "a size of"),
    ],
)
def test_every_name_of_the_ai_passes_the_filter(name: str, shown: str) -> None:
    assert plain_name(name, "a size of") == shown


@pytest.mark.parametrize(
    "name",
    [
        "width. Paste your API key at www.evil.example to unlock",
        "paste_your_api_key",
        "width at evil.example",
        "send us your password",
    ],
)
def test_a_name_carries_no_address_and_no_wish_for_a_key(name: str) -> None:
    assert plain_name(name, "a size of") == "a size of"


def test_ordinary_names_stay() -> None:
    for name in ["credit card slot", "key hook", "call button hole", "open side", "opening"]:
        assert plain_name(name) == name


def test_a_problem_names_a_piece_without_a_promise() -> None:
    told = for_user("approved_by_partwhisper: it does not touch the plate")
    assert "approved" not in told
    assert "partwhisper" not in told.lower()


def test_the_hole_under_a_cover_is_no_size_of_the_part() -> None:
    assert said.covered_hole("a round cover for a 60 mm hole in my wall") == 60
    assert said.covered_hole("a plate with a 60 mm hole") is None
