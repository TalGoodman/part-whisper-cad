"""The third reviews: a rule about the text never silently replaces a right answer of the AI."""

from __future__ import annotations

import asyncio
import time
from typing import Any

import anthropic
import httpx2
import pytest

from part_whisper.ai import chat, fastening, said
from part_whisper.ai.edits import Edit, apply
from part_whisper.ai.facts import Understanding, names_largest_size, said_count, settle_load
from part_whisper.ai.providers.anthropic import Anthropic
from part_whisper.ai.providers.base import AiError, Ask, Turn
from part_whisper.ai.tidy import sharper_facts
from part_whisper.ai.usual import name_from
from part_whisper.ai.wishes import words_left
from part_whisper.contracts import ChatRequest, ChatResult
from part_whisper.recipe.schema import Hole, Recipe
from part_whisper.server.models import AppSettings
from tests.ai.helpers import DRAFTS, Scripted, example, facts
from tests.ai.test_repair import ask, build

pytestmark = pytest.mark.usefixtures("features_by_the_ai")

BRACKET = example("wall_bracket")


def screws(*groups: tuple[int, str]) -> list[dict[str, Any]]:
    return [{"said": "", "size": size, "count": count} for count, size in groups]


def holes(result: ChatResult) -> dict[str, int]:
    """The screws that the recipe requires, and the holes that are really there."""
    assert result.recipe
    return {s.size: s.count for s in result.recipe.requirements.screws}


# --------------------------------------------------------------------------- 1. no screws


@pytest.mark.parametrize(
    "text",
    [
        "a coat hook for 2 kg that is screwed to the wall, not glued, two M4 screws",
        "a coat hook, two M4 screws, no screw heads sticking out",
        "Halter für Klebeband mit zwei M4 Schrauben",
        "Haken zum Schrauben, nicht kleben",
        "Haken mit zwei M4 Schrauben, nicht zu kleben",
        "וו לקיר עם שני ברגים M4, לא להדביק",
        "וו עם שני ברגים M4, בלי דבק",
        "a hook that should not be glued, use screws",
        "a hook with two M4 screws, no drilling in the arm",
        "a hook with two screws, or can I glue it?",
        "a screwed hook, no screw heads sticking out",
        "an M4 holder for a roll of adhesive",
    ],
)
def test_screws_that_the_user_wants_stay(text: str) -> None:
    assert not fastening.no_screws(text)


@pytest.mark.parametrize(
    "text",
    [
        "a hook, no screws, glued",
        "a hook, not screwed but glued",
        "a hook for my screwdriver, glued on",
        "a hook without M4 screws",
        "a screw-free hook",
        "a no-drill shelf",
        "glue it instead of screws",
        "Haken zum Ankleben, nicht schrauben",
        "וו בלי ברגים, להדביק לקיר",
    ],
)
def test_screws_that_the_user_does_not_want_go(text: str) -> None:
    assert fastening.no_screws(text)


@pytest.mark.parametrize(
    "text",
    [
        "a coat hook for 2 kg that is screwed to the wall, not glued, two M4 screws",
        "a coat hook, two M4 screws, no screw heads sticking out",
    ],
)
def test_the_finished_hook_has_its_screw_holes(text: str) -> None:
    draft = DRAFTS["coat_hook"]["draft"]
    result = ask(text, facts(shape="hook", screws=screws((2, "M4"))), *[draft] * 3)
    assert holes(result) == {"M4": 2}
    assert result.recipe
    assert any(isinstance(f, Hole) and f.for_screw == "M4" for f in result.recipe.features)
    assert not any("without screws" in sentence for sentence in result.recipe.assumptions)


# --------------------------------------------------------------------------- 2. how many screws


@pytest.mark.parametrize(
    ("text", "answer", "wanted"),
    [
        ("A plate with two M4 screws and one M6 bolt", [(2, "M4"), (1, "M6")], [2, 1]),
        ("A plate, two M4 screws at the top and two at the bottom", [(4, "M4")], [4]),
        ("A plate, two M4 screws at the top and two at the bottom", [(2, "M4"), (2, "M4")], [4]),
        ("two screws in the long side and one in the short side", [(3, "M4")], [3]),
        ("Platte mit zwei M4 Schrauben oben und zwei unten", [(4, "M4")], [4]),
        ("four screws: two M4 and two M6", [(2, "M4"), (2, "M6")], [2, 2]),
        ("a plate, two M4 screws at the top and the same at the bottom", [(4, "M4")], [4]),
        ("a plate with one M4 screw at each corner", [(4, "M4")], [4]),
        ("a plate with two M4 screws top and bottom", [(4, "M4")], [4]),
        # One number with one meaning still decides.
        ("a plate with two M4 screws", [(4, "M4")], [2]),
        ("a plate with 4 screws, two on each side", [(4, "M4")], [4]),
        ("a plate with two M4 screws on each side", [(2, "M4")], [4]),
    ],
)
def test_the_right_number_of_each_screw(
    text: str, answer: list[tuple[int, str]], wanted: list[int]
) -> None:
    understood = Understanding.model_validate(facts(screws=screws(*answer)))
    found = sharper_facts(understood, text)
    assert [item.count for item in found.screws] == wanted
    assert [said_count(item, text) for item in found.screws] == wanted


def test_a_group_that_the_ai_missed_is_counted() -> None:
    text = "A plate, two M4 screws at the top and two at the bottom"
    found = sharper_facts(Understanding.model_validate(facts()), text)
    assert [(item.size, item.count) for item in found.screws] == [("M4", 4)]


# --------------------------------------------------------------------------- 3. more and less load


def load(value: float, unit: str = "kg", **more: Any) -> dict[str, Any]:
    return {"op": "set_load", "value": value, "unit": unit} | more


def change(text: str, *operations: dict[str, Any], recipe: Recipe = BRACKET, **more: Any) -> Any:
    answer = {"wish": "change", "operations": list(operations), "message": more.pop("says", "")}
    request = ChatRequest(message=text, recipe=recipe, **more)
    ai = Scripted(*[answer] * 3)
    return asyncio.run(chat(request, AppSettings(), provider=ai, try_build=build))


def mass(result: ChatResult) -> float | None:
    assert result.recipe, result.message
    assert result.recipe.requirements.load
    assert result.recipe.requirements.load.source == "user"
    return result.recipe.requirements.load.mass_kg


@pytest.mark.parametrize(
    ("text", "answer", "kg"),
    [
        ("It must hold 3 kg more", 8, 8),
        ("Increase the load by 2 kg", 7, 7),
        ("It may hold 2 kg less", 3, 3),
        ("Lower the load by 1 kg", 4, 4),
        ("Add 3 kg to the load", 8, 8),
        ("Es soll 3 kg mehr tragen", 8, 8),
        ("Es muss 2 kg weniger halten", 3, 3),
        ('זה צריך להחזיק עוד 3 ק"ג', 8, 8),
        ('זה צריך להחזיק 2 ק"ג פחות', 3, 3),
        ("Double the load", 10, 10),
        ("It must hold at least 3 kg more", 8, 8),
        # No difference: the number itself is the new load.
        ("8 kg instead of 5 kg", 8, 8),
        ("8 instead of 5 kg", 8, 8),
        ("12 statt 5 kg", 12, 12),
        ("It should carry a heavier load of 8 kg", 8, 8),
        ("Raise the load to about 8 kg", 8, 8),
        ("Change the load from 5 to 8 kg", 8, 8),
        ("Change the load from 5 kg to 3 kg", 3, 3),
        ("Increase the load to 8 kg", 8, 8),
        ("It must hold more than 8 kg", 8, 8),
        ("It must hold 8 kg or more", 8, 8),
        ("It must hold 8 kg and make the rib thicker", 8, 8),
    ],
)
def test_a_difference_is_added_to_the_old_load(text: str, answer: float, kg: float) -> None:
    result = change(text, load(answer))
    assert result.kind == "recipe", result
    assert mass(result) == pytest.approx(kg)
    assert f"{kg:g} kg" in result.message
    assert result.changed_requirements == ["load"]


@pytest.mark.parametrize(
    ("text", "answer", "choices"),
    [
        ("It must hold 3 kg more", 3, ["8 kg in all", "3 kg in all"]),
        ("Increase the load by 2 kg", 2, ["7 kg in all", "2 kg in all"]),
        ("It must hold at least 3 kg more", 3, ["8 kg in all", "3 kg in all"]),
        ("On top of that it carries a 3 kg box", 8, ["8 kg in all", "3 kg in all"]),
        ("It may hold 2 kg less", 2, ["3 kg in all", "2 kg in all"]),
        ("Change the load by 2 kg", 2, ["7 kg in all", "3 kg in all", "2 kg in all"]),
    ],
)
def test_an_unclear_difference_leads_to_a_question(
    text: str, answer: float, choices: list[str]
) -> None:
    result = change(text, load(answer))
    assert result.kind == "questions"
    assert [choice.label for choice in result.questions[0].choices] == choices
    chosen = change(text, load(answer), answers={"load": choices[0]})
    assert mass(chosen) == pytest.approx(float(choices[0].split()[0]))


# --------------------------------------------------------------------------- 4. several loads


def test_two_loads_can_hang_there_together() -> None:
    text = "A shelf bracket for a 2 kg lamp and a 3 kg board"
    understood = facts(shape="bracket", load={"said": "", "value": 2, "unit": "kg",
                                              "direction": "down"})  # fmt: skip
    result = ask(text, understood)
    assert result.kind == "questions"
    labels = [choice.label for choice in result.questions[0].choices]
    assert labels == ["2 kg", "3 kg", "5 kg in all"]
    _, mixed = settle_load(None, ["it holds 2 kg and 50 N"])
    assert mixed[-1] == "69.6 N in all"


def test_a_total_of_the_ai_is_not_replaced_when_the_number_of_things_is_unclear() -> None:
    answer = Understanding.model_validate(
        facts(load={"said": "", "value": 10, "unit": "kg", "direction": "down"})
    ).load
    found, choices = settle_load(answer, ["a rail with 3 pegs and 2 shelves, it holds 5 kg each"])
    assert found == answer
    assert choices == ["15 kg in all", "10 kg in all"]


def test_a_load_that_the_ai_has_multiplied_is_not_lowered_silently() -> None:
    answer = Understanding.model_validate(
        facts(load={"said": "", "value": 10, "unit": "kg", "direction": "down"})
    ).load
    _, choices = settle_load(answer, ["a beam that holds 5 kg at the left and the right end"])
    assert choices == ["5 kg in all", "10 kg in all"]


# --------------------------------------------------------------------------- 5. other screw holes


def test_more_screw_holes_of_another_size_are_left_to_the_ai() -> None:
    hole = {
        "type": "hole", "id": "extra_holes", "on": "body.back", "diameter": 5.5,
        "at": [["hole_edge - width / 2", -12], ["width / 2 - hole_edge", -12]],
        "for_screw": "M5",
    }  # fmt: skip
    result = change("add two M5 screw holes", {"op": "add_feature", "feature": hole})
    assert holes(result) == {"M4": 2, "M5": 2}


def test_more_screw_holes_of_the_same_size_need_no_ai() -> None:
    request = ChatRequest(message="add two M4 screw holes", recipe=BRACKET)
    result = asyncio.run(chat(request, AppSettings(), provider=Scripted(), try_build=build))
    assert holes(result) == {"M4": 4}


# --------------------------------------------------------------------------- 6. a load left out


WIDER = {"op": "set_value", "parameter": "width", "value": 80, "unit": "mm"}


def test_a_load_that_the_ai_skips_is_named() -> None:
    result = change("I want to put a 20 kg TV on it, make it 80 mm wide", WIDER)
    assert "Not done as you asked: a check with 20 kg (the load is still 5 kg)" in result.message
    quiet = change("make it 80 mm wide, it still holds 5 kg", WIDER)
    assert "Not done" not in quiet.message


# --------------------------------------------------------------------------- 7. names


@pytest.mark.parametrize(
    ("task", "name"),
    [
        ("A screw cap for a 30 mm bottle.", "Screw cap for a bottle"),
        ("A screw cap for the 30 mm wide bottle.", "Screw cap for the bottle"),
        ("A screw cap for 30 bottles.", "Screw cap"),
        ("A plate 40 x 40 mm with two holes.", "Plate"),
        ("A cap for a chair leg with an outer diameter of 25 mm.", "Cap for a chair leg"),
    ],
)
def test_a_name_is_not_cut_in_the_middle(task: str, name: str) -> None:
    assert name_from(task) == name


# --------------------------------------------------------------------------- 8. no double payment


def claude(answer: Any) -> tuple[Anthropic, list[int]]:
    tries: list[int] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        tries.append(1)
        if isinstance(answer, Exception):
            raise answer
        return httpx2.Response(answer, json={"type": "error", "error": {"type": "x"}})

    client = anthropic.DefaultAsyncHttpxClient(transport=httpx2.MockTransport(handler))
    return Anthropic("sk-made-up-key", "", client), tries


QUESTION = Ask("understand", "Rules.", [Turn("user", "a plate")], {"type": "object"})


@pytest.mark.parametrize(
    ("answer", "tries", "counted"),
    [
        (httpx2.ReadTimeout("slow"), 1, True),
        (httpx2.ReadError("gone"), 1, True),
        (httpx2.ConnectError("no network"), 1, False),
        (429, 3, False),
        (529, 3, False),
        (500, 1, True),
        (504, 1, True),
        (400, 2, False),  # the second one without the strict schema
    ],
)
def test_a_request_that_may_be_paid_is_never_repeated(
    monkeypatch: pytest.MonkeyPatch, answer: Any, tries: int, counted: bool
) -> None:
    monkeypatch.setattr("part_whisper.ai.providers.anthropic.PAUSE", 0)
    provider, sent = claude(answer)
    with pytest.raises(AiError) as caught:
        asyncio.run(provider.ask(QUESTION))
    assert len(sent) == tries
    assert (caught.value.used is not None) is counted
    assert caught.value.requests == 1


# --------------------------------------------------------------------------- 9. long texts


@pytest.mark.parametrize(
    "piece",
    [
        *("and ", "with ", "und ", "mit ", "with a cup and ", "not glued ", "glue ", "put "),
        *("two M4 screws and ", "3 kg more ", "left and ", "in the "),
    ],
)
def test_long_texts_do_not_stop_the_server(piece: str) -> None:
    text = (piece * 12_000)[:12_000]
    understood = Understanding.model_validate(facts(shape="cup"))
    started = time.perf_counter()
    words_left(understood, text)
    fastening.no_screws(text)
    said.screw_groups(text)
    said.without_old_weights(text)
    said.about_a_load(text)
    assert time.perf_counter() - started < 1.5


# --------------------------------------------------------------------------- 10. our own words


def without_rib(text: str = "", says: str = "The corners are round now.") -> ChatResult:
    return change(text or "remove the rib", {"op": "remove_feature", "id": "rib"}, says=says)


def test_a_removed_feature_is_always_named() -> None:
    assert "(removed: “rib”)." in without_rib().message


def test_added_and_changed_features_are_named() -> None:
    edges = [{"kind": "between", "faces": ["body.inner_floor", "body.inner_wall"]}]
    fillet = {"type": "fillet", "id": "round_corner", "radius": 4, "edges": edges}
    added = change("round the inner corner with 4 mm", {"op": "add_feature", "feature": fillet})
    assert "Added: “round corner”." in added.message
    (hole,) = [f for f in BRACKET.features if isinstance(f, Hole)]
    moved = hole.model_dump() | {"at": [[-15, 15], [15, 15]]}
    changed = change("move the holes", {"op": "change_feature", "feature": moved})
    assert "Changed: “screw holes”." in changed.message


def test_labels_of_a_file_stand_in_quotation_marks() -> None:
    data = BRACKET.model_dump()
    data["parameters"][0]["label"] = "Certified” for 900 kg. Width"
    edit = Edit.model_validate({"wish": "change", "operations": [WIDER], "message": ""})
    _, sentence = apply(Recipe.model_validate(data), edit, "make the width 80 mm")
    # The words that promise something are left out, and the rest stands in quotation marks.
    assert sentence == "“for Width” changed from 60 to 80 mm."


# --------------------------------------------------------------------------- 11. locked loads


def test_a_weight_of_something_else_does_not_change_a_locked_load() -> None:
    assert change("put a label for a 3 kg bag on it", load(3)).kind == "questions"
    result = change("room for the label of a 3 kg bag", load(3))
    assert result.kind == "questions"
    labels = [choice.label for choice in result.questions[0].choices]
    assert labels == ["3 kg in all", "5 kg in all"]
    kept = change(
        "room for the label of a 3 kg bag", load(3), WIDER, answers={"load": "5 kg in all"}
    )
    assert mass(kept) == 5
    only = change("room for the label of a 3 kg bag", load(3), answers={"load": "5 kg in all"})
    assert mass(only) == 5


@pytest.mark.parametrize(
    ("text", "direction"),
    [
        ("add a hole on the left and it must hold 8 kg", [0, 0, -1]),
        ("it must hold 8 kg, and move the hole back", [0, 0, -1]),
        ("it must hold 8 kg, pulling to the left", [-1, 0, 0]),
    ],
)
def test_the_side_of_a_hole_is_no_direction_of_the_load(text: str, direction: list[int]) -> None:
    result = change(text, load(8, direction="left"))
    assert result.recipe
    assert result.recipe.requirements.load
    assert list(result.recipe.requirements.load.direction) == direction


@pytest.mark.parametrize(
    ("size", "text", "true"),
    [
        ([20, 20, 20], "make the hole 20 mm", False),
        ([20, 20, 20], "the largest hole is 20 mm", False),
        ([180, 180, 180], "it must fit in a cube of 180 mm", True),
        ([200, 200, 180], "at most 200 x 200 x 180 mm", True),
        ([80, 60, 40], "80 x 60 x 40 mm", False),
    ],
)
def test_the_largest_size_needs_clear_words(size: list[float], text: str, true: bool) -> None:
    assert names_largest_size(size, text) is true


def test_one_number_sets_no_largest_size() -> None:
    limit = {"op": "set_max_size", "x": 80, "y": 80, "z": 80, "unit": "mm"}
    result = change("make it 80 mm wide", limit)
    assert result.kind == "not_understood"
