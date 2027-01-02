"""The load of the strength check is always visible, and no fix of one sentence breaks another.

The cases come from the last code and security reviews of Milestone 1.
"""

from __future__ import annotations

import asyncio

import pytest

from part_whisper.ai import chat, replies, said
from part_whisper.ai.edits import _weights_left_out
from part_whisper.ai.facts import SaidLoad, SaidScrews, said_count, settle_load
from part_whisper.ai.wishes import holes_in_all, own_weight_left_out, weights_left_out
from part_whisper.ai.wording import for_user, honest_name, plain_name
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
        "enter the secret key",
    ],
)
def test_a_name_carries_no_address_and_no_wish_for_a_key(name: str) -> None:
    assert plain_name(name, "a size of") == "a size of"


@pytest.mark.parametrize("name", ["All tests passed", "requirements_met", "looks_ok"])
def test_harmless_words_promise_nothing_together(name: str) -> None:
    shown = plain_name(name, "a size of")
    assert shown == "a size of" or "passed" not in shown
    assert "met" not in shown


def test_a_label_asks_for_nothing() -> None:
    assert honest_name("Paste your API key here") == ""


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


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("a hook that holds two and a half kg", 2.5),
        ("a hook for a bag of a kilo and a half", 1.5),
        ("ein Haken für 2 und ein halbes kg", 2.5),
        ("a shelf for twelve bottles of water", 12),
    ],
)
def test_a_weight_that_our_code_cannot_read_stays_as_the_ai_reads_it(
    text: str, value: float
) -> None:
    read = SaidLoad(said=text, value=value, unit="kg", direction="down")
    load, choices = settle_load(read, [text])
    assert load
    assert (load.value, choices) == (value, [])


def test_two_screws_above_it_are_two_of_the_four() -> None:
    screws = SaidScrews(said="4 M4 screws", size="M4", count=4)
    text = "Arm with 4 M4 screws on the wall plate, two above the arm and two below it"
    assert said_count(screws, text) == 4


def test_the_answer_with_all_weights_together_leaves_nothing_out() -> None:
    text = "A hook for a coat, should weigh around 3 kg. It must hold 5 kg. 8 kg in all"
    old = example("wall_bracket").requirements.load
    assert old
    assert own_weight_left_out(text, old.model_copy(update={"mass_kg": 8})) == ""
    assert "3 kg" in own_weight_left_out(text[:-13], old)


@pytest.mark.parametrize(
    ("text", "weights"),
    [
        ("a 3 kg board and a 0.5 kg lamp", ["3 kg", "0.5 kg"]),
        ("half a kilo", ["0.5 kg"]),
        ("5 kg and a half-round edge", ["5 kg"]),
        ("between 3 and 8 kg", ["8 kg"]),
        ("two and a half kg", []),
        ("a kilo and a half", []),
    ],
)
def test_half_a_kilo_and_a_half_more(text: str, weights: list[str]) -> None:
    assert [str(weight) for weight in said.weights(text)] == weights


@pytest.mark.parametrize(
    "name",
    ["approved_by_PartWhisper", "Paste_your_API_key_here", "tested_and_certified", "TUV_approved"],
)
def test_underscores_hide_nothing_in_a_name(name: str) -> None:
    assert honest_name(name) == ""


def test_a_weight_with_a_half_is_never_lost_without_a_word() -> None:
    """Our code does not read "twelve and a half kg". When the AI passes over it too, one sentence
    asks for a plain number."""
    text = "Make it 80 mm wide and let it hold twelve and a half kg"
    recipe = example("wall_bracket")
    assert "and a half" in _weights_left_out(recipe, recipe, text)
    load = recipe.requirements.load
    assert load
    more = recipe.requirements.model_copy(
        update={"load": load.model_copy(update={"mass_kg": 12.5, "said": "twelve and a half kg"})}
    )
    assert _weights_left_out(recipe, recipe.model_copy(update={"requirements": more}), text) == ""
    left = [missing.for_user for missing in weights_left_out(text, None)]
    assert any("and a half" in words for words in left)
    assert not weights_left_out(text, more.load)


@pytest.mark.parametrize("text", ["A hook that holds 99999999 kg", "A hook that holds 999999999 N"])
def test_a_senseless_load_gets_a_clear_answer(text: str) -> None:
    result = ask(text, facts(shape="hook"))
    assert (result.kind, result.message) == ("not_understood", replies.LOAD_TOO_LARGE)
