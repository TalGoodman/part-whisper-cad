"""The question which load is meant: shown in German and Hebrew, answered with the English words.

A wrong reading of the answer could break a part, so these tests go through the whole chat.
`web/tests/unit/ui.test.tsx` checks the click itself.
"""

from __future__ import annotations

import asyncio

import pytest

from part_whisper.ai import chat, said
from part_whisper.ai.facts import own_weight_choice
from part_whisper.ai.service import LOAD, load_question
from part_whisper.contracts import ChatRequest, ChatResult
from part_whisper.i18n import gaps, translate
from part_whisper.i18n.catalog import TRANSLATED
from part_whisper.recipe.schema import Recipe
from part_whisper.server.models import AppSettings
from tests.ai.helpers import Scripted, example, facts
from tests.ai.test_by_pieces import piece, plan
from tests.ai.test_repair import build

OWN = "It may weigh at most 200 g itself"
BOTH = "5 kg, and it may weigh at most 3 kg itself"


def plain(text: str, language: str) -> str:
    """Without the marks for the direction and with common spaces"""
    shown = translate(text, language)  # pyright: ignore[reportArgumentType]
    return shown.translate({0x2066: None, 0x2068: None, 0x2069: None, 0xA0: " "})


def change(answer: str = "") -> ChatResult:
    """A bracket for 50 kg, and a message that can be about the load or about the part itself"""
    data = example("wall_bracket").model_dump(mode="json")
    data["requirements"]["load"] |= {"said": "50 kg", "mass_kg": 50, "source": "user"}
    edit = {"wish": "change", "message": "Done.", "operations": [
        {"op": "set_load", "value": 0.2, "unit": "kg", "direction": "down"}]}  # fmt: skip
    request = ChatRequest(
        message="Max weight 200 g",
        recipe=Recipe.model_validate(data),
        answers={LOAD: answer} if answer else {},
    )
    return asyncio.run(
        chat(request, AppSettings(), provider=Scripted(*[edit] * 3), try_build=build)
    )


def new_part(answer: str = "") -> ChatResult:
    """A new hook with two weights in the text"""
    text = "A hook for a coat, should weigh around 3 kg. It must hold 5 kg"
    load = {"said": "5 kg", "value": 5, "unit": "kg", "direction": "down"}
    request = ChatRequest(message=text, recipe=None, answers={LOAD: answer} if answer else {})
    answers = [facts(shape="outline", task=text, load=load)]
    answers += [plan(piece("plate", "block", (80, 60, 8)))] * 3
    return asyncio.run(chat(request, AppSettings(), provider=Scripted(*answers), try_build=build))


def choices(result: ChatResult) -> list[str]:
    assert result.kind == "questions", result.message
    (question,) = result.questions
    assert question.id == LOAD
    for language in TRANSLATED:
        for text in (result.message, question.text, *(c.label for c in question.choices)):
            assert gaps(text, language) == (), text
            assert translate(text, language) != text
    return [choice.id for choice in question.choices]


def test_the_id_of_a_choice_stays_english() -> None:
    """The browser sends the id back, and shows the label in the language of the user."""
    for choice in load_question(["5 kg", OWN, BOTH]).choices:
        assert choice.id == choice.label


@pytest.mark.parametrize(
    ("text", "german", "hebrew"),
    [
        (OWN, "Das Teil selbst darf höchstens 200 g wiegen",
         "לחלק עצמו מותר לשקול לכל היותר 200 g"),
        (BOTH, "5 kg, und das Teil selbst darf höchstens 3 kg wiegen",
         "5 kg, ולחלק עצמו מותר לשקול לכל היותר 3 kg"),
        ("200 g in all", "200 g insgesamt", "200 g בסך הכול"),
        ("The strength check uses 5 kg.", "Die Festigkeitsprüfung rechnet mit 5 kg.",
         "בדיקת החוזק מחושבת עם עומס של 5 kg."),
        ("The strength check uses 11 lb (4.99 kg).",
         "Die Festigkeitsprüfung rechnet mit 11 lb (4,99 kg).",
         "בדיקת החוזק מחושבת עם עומס של 11 lb (4.99 kg)."),
        ("Not done as you asked: the weight of 3 kg (taken for the part itself, so no load is "
         "checked).",
         "Nicht so umgesetzt, wie Sie es wollten: das Gewicht von 3 kg (als Gewicht des Teils "
         "selbst verstanden, deshalb wird keine Last geprüft).",
         "לא בוצע כפי שביקשת: המשקל 3 kg (הובן כמשקל של החלק עצמו, ולכן לא נבדק שום עומס)."),
    ],
)  # fmt: skip
def test_words_about_the_load_are_exact(text: str, german: str, hebrew: str) -> None:
    assert plain(text, "de") == german
    assert plain(text, "he") == hebrew


def test_a_change_understands_each_choice() -> None:
    assert choices(change()) == ["200 g in all", OWN]
    carried = change("200 g in all")
    assert carried.recipe
    assert carried.recipe.requirements.load
    assert carried.recipe.requirements.load.mass_kg == 0.2
    own = change(OWN)
    assert own.kind == "not_understood"  # nothing has changed, so the 50 kg stay
    for language in TRANSLATED:
        assert gaps(own.message, language) == ()


def test_a_new_part_understands_the_load_in_all() -> None:
    assert choices(new_part()) == [BOTH, "8 kg in all"]
    together = new_part("8 kg in all").recipe
    assert together
    assert together.requirements.load
    assert together.requirements.load.mass_kg == 8


@pytest.mark.xfail(
    strict=True,
    reason="facts.settle_load drops the load when the answer names it and the own weight, too",
)
def test_a_new_part_keeps_the_load_beside_its_own_weight() -> None:
    both = new_part(BOTH).recipe
    assert both
    assert both.requirements.load
    assert both.requirements.load.mass_kg == 5


def test_the_german_words_mean_the_same_to_the_program() -> None:
    """Somebody can also type what the button says. Hebrew is not read this way yet."""
    (weight,) = said.weights("200 g")
    text = plain(own_weight_choice(weight), "de")
    assert said.own_weight(text) == "200 g"
    assert said.weights(text) == ()
