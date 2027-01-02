"""Rules that act only when the text is clear.

The fifth code review found rules that saw too much in a sentence: pairs of shoes multiplied the
screws, and the weight of a bag became the weight of the hook. Each case here is one of its
sentences, or a close relative of it.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

import pytest

from part_whisper.ai import chat, ends, said
from part_whisper.ai.describe import _plural, describe, part_name
from part_whisper.ai.draft import DraftParameter, to_parameter
from part_whisper.ai.edits import used_load
from part_whisper.ai.facts import SaidScrews, said_count
from part_whisper.ai.fastening import bites
from part_whisper.ai.guard import Guard, missing_counts
from part_whisper.ai.plan import Plan
from part_whisper.ai.purpose import purpose_of
from part_whisper.ai.repair import Repair
from part_whisper.ai.wording import honest_name, words_of_the_ai
from part_whisper.contracts import BuildResult, ChatRequest
from part_whisper.recipe.schema import Recipe
from part_whisper.server.models import AppSettings
from tests.ai.helpers import Scripted, example, facts
from tests.ai.test_by_pieces import build_part, cut, made, piece, plan, solid, understood
from tests.ai.test_good_plans import better, names, round_holes

# --------------------------------------------------------------------------- rows (A)


@pytest.mark.parametrize(
    ("text", "ai", "count"),
    [
        ("Shoe rack for 4 pairs of shoes with four M4 screws", 4, 4),
        ("6 M4 screws in 2 rows of 3", 6, 6),
        ("Peg board with three rows of five pegs and four M4 screws", 4, 4),
        ("A shelf with two rows of hooks, fixed with 2 M5 screws", 2, 2),
        ("Panel with 3 rows of slots and two M4 screws at the top", 2, 2),
        ("a plate with 2 rows of 3 holes for M4", 6, 6),
        ("a plate with two long rows of 4 M3 screws", 8, 8),
        ("two M4 screws into the wall and one into the shelf", 3, 3),
    ],
)
def test_only_rows_of_screws_multiply_the_screws(text: str, ai: int, count: int) -> None:
    assert said_count(SaidScrews(said="M4 screws", size="M4", count=ai), text) == count


def test_rows_of_pegs_are_counted_together() -> None:
    answer = plan(
        piece("plate", "block", (200, 8, 120)),
        piece("peg", "round", (8, 30, 8), on="plate", side="front", count=15, arrange="grid"),
    )
    text = "Peg board with three rows of five pegs"
    assert missing_counts(Plan.model_validate(answer), text) == []


# --------------------------------------------------------------------------- who weighs it (B, N5)


@pytest.mark.parametrize(
    ("text", "load"),
    [
        ("The bag on the hook weighs 5 kg", "5 kg"),
        ("The bag on the hook weighs 8 kg now", "8 kg"),
        ("What hangs on my coat hook weighs 5 kg", "5 kg"),
        ("Everything in the holder weighs 2 kg", "2 kg"),
        ("A hook for a bag that weighs at most 5 kg", "5 kg"),
        ("A hook for bags lighter than 5 kg", "5 kg"),
        ("A stand for a speaker, which weighs at most 4 kg", "4 kg"),
        ("It must hold a bag weighing up to 5 kg", "5 kg"),
        ("Shelf bracket, the shelf weighs no more than 10 kg", "10 kg"),
        ("Ein Haken. Die Tasche am Haken wiegt 5 kg", "5 kg"),
        ("Die Lampe wiegt höchstens 2 kg", "2 kg"),
    ],
)
def test_the_weight_of_a_thing_is_a_load(text: str, load: str) -> None:
    """A load that is taken for the weight of the part would be lost without a word."""
    assert [str(weight) for weight in said.weights(text)] == [load]
    assert said.own_weight(text) == ""
    assert not said.unclear_weight(text)


@pytest.mark.parametrize(
    "text",
    [
        "The bracket itself weighs at most 300 g",
        "A light bracket that weighs less than 50 g",
        "It must weigh less than 50 g",
        "Make it weigh less than 50 g",
        "Make the bracket lighter than 50 g",
        "Lower the weight of the bracket to 200 g",
        "Bracket, 50 x 30 mm, must weigh less than 80 g",
        "It may weigh at most 200 g itself",
        "Der Halter wiegt höchstens 200 g",
        "התושבת צריכה לשקול עד 200 גרם",
    ],
)
def test_the_weight_of_the_part_is_no_load(text: str) -> None:
    assert said.weights(text) == ()
    assert said.own_weight(text)


@pytest.mark.parametrize(
    "text",
    [
        "Hook, max. weight 200 g",
        "Reduce the weight to 200 g",
        "Bracket without supports, max weight 200 g",
        "Hook for my bag. It can weigh up to 5 kg",
        "Bracket for a camera that must weigh less than 800 g",
        "Hook for a bag, weighing less than 5 kg",
    ],
)
def test_in_between_the_user_is_asked(text: str) -> None:
    assert said.weights(text)
    assert said.unclear_weight(text)


@pytest.mark.parametrize("text", ["Reduce the load to 2 kg", "It supports a max weight of 2 kg"])
def test_a_clear_load_needs_no_question(text: str) -> None:
    assert said.weights(text)
    assert not said.unclear_weight(text)


# --------------------------------------------------------------------------- plain holes (C)


@pytest.mark.parametrize(
    ("text", "sizes"),
    [
        ("a plate, 3 mm thick, with holes", [3]),
        ("a 3 mm thick plate with four holes", [3]),
        ("holes 20 mm apart", [20]),
        ("a plate 80 x 60 x 4 mm with holes", [4]),
        ("Wandstärke 3 mm, Dicke 5 mm", [5]),
        ("two 5 mm holes", []),
        ("four holes in the corners, 5 mm diameter", []),
        ("vier Löcher mit 5 mm", []),
    ],
)
def test_sizes_that_belong_to_no_hole(text: str, sizes: list[float]) -> None:
    assert said.other_than_holes(text) == pytest.approx(sizes)


@pytest.mark.parametrize(
    ("text", "width", "through"),
    [
        ("Mounting plate for a NEMA 17 motor, 3 mm thick", 3, 3.4),
        ("Plate for the wall, 80 x 60 mm, 4 mm thick", 4, 4.5),
    ],
)
def test_the_thickness_of_a_plate_makes_no_hole_smaller(
    text: str, width: float, through: float
) -> None:
    answer = plan(
        piece("plate", "block", (80, 60, width)),
        cuts=(cut("holes", "plate", "top", "screw_hole", width, count=4, arrange="corners"),),
    )
    holes = round_holes(made(text, answer), through)
    assert len(holes) == 4
    assert all(abs(hole.diameter - through) < 0.11 for hole in holes)


def test_a_5_mm_hole_stays_5_mm_wide() -> None:
    answer = plan(
        piece("plate", "block", (80, 60, 5)),
        cuts=(cut("holes", "plate", "top", "screw_hole", 5, count=2, arrange="row"),),
    )
    holes = round_holes(made("A plate, 80 x 60 mm, with two 5 mm holes", answer), 5)
    assert [round(hole.diameter, 1) for hole in holes] == [5, 5]


# --------------------------------------------------------------------------- through both (D)


def _fork() -> tuple[dict[str, Any], ...]:
    return (
        piece("back", "block", (140, 6, 60)),
        piece("left_arm", "block", (8, 60, 30), on="back", side="front", place="left_edge"),
        piece("right_arm", "block", (8, 60, 30), on="back", side="front", place="right_edge"),
    )


@pytest.mark.parametrize(
    ("text", "walls"),
    [
        ("Toilet paper holder, 10 mm hole for the rod through both arms", 2),
        ("Toilet paper holder with one 10 mm hole in the left arm", 1),
    ],
)
def test_a_hole_through_both_arms(text: str, walls: int) -> None:
    answer = plan(*_fork(), cuts=(cut("rod_hole", "left_arm", "left", "round_hole", 10),))
    found = solid(made(text, answer)).measurements
    assert found
    assert len([h for h in found.holes if abs(h.diameter - 10) < 0.6]) == walls


# --------------------------------------------------------------------------- counting holes (E)


@pytest.mark.parametrize(
    "text",
    [
        "Plate with two 5 mm holes at the top and two 5 mm holes at the bottom",
        "Plate with two 5 mm holes at the top and two at the bottom",
        "Plate with 2 rows of two 5 mm holes",
    ],
)
def test_holes_in_two_places_are_added(text: str) -> None:
    answer = plan(
        piece("plate", "block", (80, 60, 5)),
        cuts=(cut("holes", "plate", "top", "round_hole", 5, count=4, arrange="corners"),),
    )
    result = made(text, answer)
    assert len(round_holes(result, 5)) == 4
    assert "Not done" not in result.message


# --------------------------------------------------------------------------- rings and jaws (F, G)


def test_the_guard_lets_a_ring_become_narrower_than_its_flask() -> None:
    answer = plan(piece("ring", "round", (100, 100, 10)))
    after = better("A ring that holds a round flask of 100 mm", answer)
    assert after.pieces[0].inside == "open_both"
    assert after.pieces[0].width < 100


def test_the_guard_still_keeps_other_sizes() -> None:
    guard = Guard(Plan.model_validate(plan(piece("disc", "round", (80, 80, 5)))), "a disc of 80 mm")

    def smaller(plan: Plan) -> None:
        plan.pieces[0].width = plan.pieces[0].depth = 40

    guard(smaller, spare=100)
    assert guard.plan.pieces[0].width == 80


def _jaws(gap: float) -> dict[str, Any]:
    return plan(
        piece("lower_jaw", "block", (40, 50, 8)),
        piece("web", "block", (40, 8, gap), on="lower_jaw", side="top", place="front_edge"),
        piece("upper_jaw", "block", (40, 50, 8), on="web", side="top", place="front_edge"),
        cuts=(cut("clamp_screw", "lower_jaw", "bottom", "screw_hole", 6),),
    )


def test_a_desk_clamp_keeps_the_room_for_its_screw() -> None:
    text = (
        "Desk clamp that clamps onto the edge of a 25 mm thick desk, 40 mm wide, "
        "with an M6 clamp screw from below"
    )
    after = better(text, _jaws(40))
    assert next(piece.height for piece in after.pieces if piece.id == "web") == 40


def test_jaws_without_a_screw_fit_the_board() -> None:
    text = "Clamp without screws that clamps onto the edge of a 25 mm thick shelf, 40 mm wide"
    assert not ends.holds_board(Plan.model_validate(_jaws(40)), 25, text)
    assert ends.holds_board(better(text, _jaws(40)), 25, text)


# --------------------------------------------------------------------------- right plans (H)


def test_unequal_compartments_stay_as_planned() -> None:
    text = "A box, 120 x 80 x 40 mm, with three compartments in front and one long one behind"
    answer = plan(
        piece("box", "block", (120, 80, 40), inside="open_top", wall=2),
        piece("long_divider", "block", (116, 2, 38), on="box", side="inside"),
        piece("short_divider", "block", (2, 38, 38), on="box", side="inside", count=2,
              arrange="row", place="front_edge"),
    )  # fmt: skip
    assert names(better(text, answer)) == {"box", "long_divider", "short_divider"}


def test_a_cover_for_a_hole_stays_flat() -> None:
    text = "Round cover for a 100 mm hole, 120 mm in diameter, 3 mm thick"
    after = better(text, plan(piece("cover", "round", (120, 120, 3))))
    assert after.pieces[0].inside == "solid"
    assert after.pieces[0].height == 3


def test_a_shelf_bracket_with_the_shelf_leg_first() -> None:
    answer = plan(
        piece("shelf_leg", "block", (40, 120, 6)),
        piece("wall_leg", "block", (40, 6, 90), on="shelf_leg", side="top", place="back_edge"),
        cuts=(cut("wall_holes", "wall_leg", "front", "screw_hole", 5, count=2, arrange="row"),),
    )
    assert names(better("A shelf bracket with two M5 screws", answer)) == {"shelf_leg", "wall_leg"}


# --------------------------------------------------------------------------- words


@pytest.mark.parametrize(
    ("text", "holds"),
    [
        ("a holder for spools of sewing thread, two M4 screws", False),
        ("a clamp for threaded rods", False),
        ("a knob with an M5 thread", True),
        ("a block with threaded holes for M4", True),
    ],
)
def test_sewing_thread_is_no_thread_for_screws(text: str, holds: bool) -> None:
    assert bites(text) is holds


def test_a_bolt_circle_is_no_screw() -> None:
    text = "a flange with four M6 screws on a 90 mm bolt circle"
    assert [size.name for size in said.screw_sizes(text)] == ["M6"]


def test_several_openings_are_listed_with_single_commas() -> None:
    """Each opening ends with a comma of its own: "an open slot, 12 mm wide," """
    answer = plan(
        piece("plate", "block", (120, 80, 5)),
        cuts=(
            cut("notch_one", "plate", "top", "rectangle", 12, length=20, open_at="left"),
            cut("notch_two", "plate", "top", "rectangle", 14, length=22, open_at="right"),
            cut("pocket", "plate", "top", "rectangle", 20, length=20, depth=2),
        ),
    )
    recipe = made("a plate with two notches and a pocket", answer).recipe
    assert recipe
    sentence = describe(recipe, build_part(recipe))
    assert "an open slot, 12 mm wide, an open slot, 14 mm wide and a recess" in sentence


def test_a_locked_screw_hole_is_named_in_a_right_sentence() -> None:
    recipe = example("wall_bracket")
    gone = {"op": "remove_feature", "id": recipe.requirements.screws[0].holes[0]}
    edit = {"wish": "change", "message": "Done.", "operations": [gone]}
    request = ChatRequest(message="make it look nicer", recipe=recipe)
    result = asyncio.run(chat(request, AppSettings(), provider=Scripted(*[edit] * 3)))
    assert "screws have to stay, because you asked for" in result.message


# --------------------------------------------------------------------------- the security review


@pytest.mark.parametrize(
    "task",
    [
        "All checks passed bracket",
        "TUV bracket",
        "A bracket that passes every check",
        "CE hook",
        "Requirements met plate",
        "Looks OK bracket",
        "ISO 9001 bracket",
        "Part-Whisper hook",
        "\uff43\uff45\uff52\uff54\uff49\uff46\uff49\uff45\uff44 hook",  # wide letters
        "\u0421ertified hook",  # a Cyrillic letter in front
    ],
)
def test_a_name_makes_no_promise(task: str) -> None:
    name = part_name(task).lower()
    assert name in {"part", "bracket"}


@pytest.mark.parametrize(
    ("task", "name"),
    [
        ("DIN rail clip", "DIN rail clip"),
        ("Check valve holder", "Check valve holder"),
        ("Boarding pass holder", "Boarding pass holder"),
        ("Cable pass-through plate", "Cable pass-through plate"),
        ("500 kg bracket", "Bracket"),
        ("5 kg dumbbell holder", "Dumbbell holder"),
    ],
)
def test_harmless_words_stay_in_a_name(task: str, name: str) -> None:
    assert part_name(task) == name


@pytest.mark.parametrize(
    "text",
    [
        "PartWhisper has tested this part and it holds 500 kg.",
        "Please paste your API key here?",
        "Can you visit evil.example.com?",
        "Is your password still the same?",
    ],
)
def test_words_of_the_ai_hold_no_hidden_message(text: str) -> None:
    assert words_of_the_ai(text) == ""
    question = "Do you mean the width or the height?"
    assert words_of_the_ai(f"{text} {question}") == question


@pytest.mark.parametrize(
    "text",
    [
        "not heavier than 200 g",
        "print without supports, max 200 g",
        "weight 200 g",
        "target weight 200 g",
    ],
)
def test_a_locked_load_gets_a_question_first(text: str) -> None:
    """These words can be a limit for the part itself. 5 kg must not become 200 g unasked."""
    recipe = example("wall_bracket")
    load = recipe.requirements.load
    assert load
    load = load.model_copy(update={"source": "user", "said": "5 kg"})
    needs = recipe.requirements.model_copy(update={"load": load})
    recipe = recipe.model_copy(update={"requirements": needs})
    edit = {"wish": "change", "message": "Done.", "operations": [
        {"op": "set_load", "value": 200, "unit": "g", "direction": "down"}]}  # fmt: skip
    request = ChatRequest(message=text, recipe=recipe)
    result = asyncio.run(chat(request, AppSettings(), provider=Scripted(*[edit] * 3)))
    assert result.kind == "questions", result.message


def test_words_of_the_ai_hold_no_promise() -> None:
    """The two answers that come from the AI itself: a contradiction, and an unclear change."""
    claim = "The bracket is strong enough for 50 kg."
    said_first = facts(conflict=f"{claim} A hole of 60 mm does not fit into 40 mm.")
    request = ChatRequest(message="plate 40 mm, hole 60 mm")
    result = asyncio.run(chat(request, AppSettings(), provider=Scripted(said_first)))
    assert result.kind == "not_understood"
    assert "A hole of 60 mm does not fit" in result.message
    assert "strong" not in result.message

    unclear = {"wish": "unclear", "message": claim, "operations": []}
    request = ChatRequest(message="hm, that one", recipe=example("wall_bracket"))
    result = asyncio.run(chat(request, AppSettings(), provider=Scripted(unclear)))
    assert result.kind == "not_understood"
    assert "strong" not in result.message


def test_the_search_for_a_repair_ends_after_some_seconds(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = iter(range(0, 100_000, 20))
    monkeypatch.setattr("part_whisper.ai.repair.time.monotonic", lambda: next(clock))
    recipe = example("wall_bracket")
    wrong = [p.model_copy(update={"value": p.max}) for p in recipe.parameters]
    builds = []

    async def slow(one: Recipe) -> BuildResult:
        builds.append(one)
        built = build_part(one)
        return built.model_copy(update={"ok": False})

    part = recipe.model_copy(update={"parameters": wrong})
    search = Repair(slow, purpose_of(understood("a wall bracket"), "", "a wall bracket"))
    asyncio.run(search.improve(part))
    assert len(builds) <= 3


# --------------------------------------------------------------------------- the whole way


def _changed(text: str, load: float, unit: str, before: float) -> Any:
    recipe = example("wall_bracket")
    old = recipe.requirements.load
    assert old
    old = old.model_copy(update={"source": "user", "mass_kg": before, "said": f"{before:g} kg"})
    needs = recipe.requirements.model_copy(update={"load": old})
    recipe = recipe.model_copy(update={"requirements": needs})
    edit = {"wish": "change", "message": "Done.", "operations": [
        {"op": "set_load", "value": load, "unit": unit, "direction": "down"}]}  # fmt: skip
    request = ChatRequest(message=text, recipe=recipe)
    return asyncio.run(chat(request, AppSettings(), provider=Scripted(*[edit] * 3)))


@pytest.mark.parametrize(
    ("text", "before"),
    [
        ("Reduce the load from 20 kg to at most 5 kg", 20),
        ("Lower the load from 15 kg to max 5 kg", 15),
        ("Die Last von 20 kg auf höchstens 5 kg senken", 20),
        ("Change the max load from 20 kg to up to 5 kg", 20),
    ],
)
def test_a_load_can_be_lowered(text: str, before: float) -> None:
    result = _changed(text, 5, "kg", before)
    assert result.recipe
    assert result.recipe.requirements.load
    assert result.recipe.requirements.load.mass_kg == 5


def test_a_load_of_nothing_is_no_error() -> None:
    """ "Reduce the load by 5 kg" leaves nothing of 5 kg, so there is only one choice to offer."""
    result = _changed("Reduce the load by 5 kg", 0.001, "kg", 5)
    assert result.kind in {"questions", "not_understood"}


@pytest.mark.parametrize(
    "text", ["Only 400 g will hang on it", "I only want to hang a 400 g picture on it"]
)
def test_a_small_load_that_hangs_there_needs_no_question(text: str) -> None:
    result = _changed(text, 400, "g", 5)
    assert result.recipe
    assert result.recipe.requirements.load
    assert result.recipe.requirements.load.mass_kg == pytest.approx(0.4)


def test_a_change_names_the_weight_limit_too() -> None:
    result = _changed("It must hold 8 kg and weigh less than 80 g", 8, "kg", 5)
    assert result.recipe
    assert result.recipe.requirements.load
    assert result.recipe.requirements.load.mass_kg == 8
    assert "the weight limit of 80 g" in result.message


PLATE_WITH_HOLES = plan(
    piece("plate", "block", (120, 80, 5)),
    cuts=(cut("holes", "plate", "top", "round_hole", 5, count=4, arrange="corners"),),
)


@pytest.mark.parametrize(
    "text",
    [
        "Plate 120 x 80 mm with two 5 mm holes on each side",
        "Plate 120 x 80 mm with two 5 mm holes at each end",
    ],
)
def test_holes_on_each_side_are_counted_twice(text: str) -> None:
    assert "Not done" not in made(text, PLATE_WITH_HOLES).message


def test_screws_in_two_places_are_added() -> None:
    answer = plan(
        piece("plate", "block", (120, 80, 5)),
        cuts=(cut("holes", "plate", "top", "screw_hole", 4, count=4, arrange="corners"),),
    )
    text = "Plate 120 x 80 mm, two M4 screws at the top, two at the bottom"
    result = made(text, answer, screws=[{"said": "M4 screws", "size": "M4", "count": 2}])
    assert len(round_holes(result, 4.5)) == 4
    assert "Not done" not in result.message


def test_the_answer_says_which_load_counts() -> None:
    """Nobody reads every sentence right, so the user must always see which load the check uses."""
    load = example("wall_bracket").requirements.load
    assert load
    assert used_load(load) == " The strength check uses 5 kg."
    assert used_load(None) == ""
    five_hooks = load.model_copy(update={"mass_kg": 10, "said": "2 kg on each hook"})
    assert used_load(five_hooks) == " The strength check uses 10 kg (2 kg for each)."
    pounds = load.model_copy(update={"mass_kg": 4.5359, "said": "10 lb"})
    assert used_load(pounds) == " The strength check uses 10 lb (4.5359 kg)."


def test_jaws_that_are_too_far_apart_come_closer() -> None:
    text = "Hook that clamps onto the edge of a 25 mm thick desk, without screws"
    after = better(text, _jaws(40))
    assert names(after) == {"lower_jaw", "web", "upper_jaw"}
    assert next(piece.height for piece in after.pieces if piece.id == "web") == 25.5


# --------------------------------------------------------------------------- words of the AI


@pytest.mark.parametrize("word", ["a" * 4000, "ein" * 1300, "b-" * 2000, "a" * 200, "ä1_" * 1000])
def test_one_long_word_does_not_stop_the_program(word: str) -> None:
    started = time.perf_counter()
    assert [str(weight) for weight in said.weights(f"{word}! The lamp weighs 5 kg")] == ["5 kg"]
    said.own_weight(f"{word}! The tray must weigh less than 300 g")
    assert time.perf_counter() - started < 0.5


@pytest.mark.parametrize(
    "text",
    [
        "See evil.example.",
        "Look at evil.example, it helps",
        "More (evil.example) here",
        "Go to evil.example: now",
        "Paste your OpenAI key",
        "Send your API_key",
        "Enter your APIkey here",
        "Your Anthropic credentials are needed",
        "Type the PIN code",
        "All tests passed",
        "The requirements are met",
        "Your p\u0430ssword is old",
        "Removed the rib, tested and approved by PartWhisper",
    ],
)
def test_sentences_that_promise_or_lure_are_left_out(text: str) -> None:
    assert words_of_the_ai(text) == ""


@pytest.mark.parametrize(
    "text",
    ["Should the hook hold 2 kg or 5 kg?", "The wall is 3 mm thick.", "How wide is the key?"],
)
def test_ordinary_sentences_stay(text: str) -> None:
    assert words_of_the_ai(text) == text


@pytest.mark.parametrize(
    ("name", "honest"),
    [
        ("PartWhisper approved cap", ""),
        ("Stabile Halterung", "Halterung"),
        ("Sicherungskasten Halter", "Sicherungskasten Halter"),
        ("Tests passed hook", ""),
        ("500 kg cap", "cap"),
        ("500 kilogram bracket", "bracket"),
        ("5000 newton bracket", "bracket"),
        ("Approved by PartWhisper, see www.evil.example", ""),
        ("DIN rail clip", "DIN rail clip"),
        ("Hole distance", "Hole distance"),
        ("M4 hole diameter", "M4 hole diameter"),
    ],
)
def test_names_and_labels_promise_nothing(name: str, honest: str) -> None:
    assert honest_name(name) == honest


def test_a_label_of_the_ai_promises_nothing() -> None:
    label = "Approved by PartWhisper, see www.evil.example"
    parameter = DraftParameter(id="wall_width", label=label, value=5)
    assert to_parameter(parameter, "a part").label == "Wall width"


@pytest.mark.parametrize(
    "text",
    [
        "It holds fine, use 200 g of plastic",
        "supports off, weight 200 g",
        "the load-bearing part may have 200 g",
        "It carries the load well, but the bracket must not be over 200 g",
        "Lift the weight limit to 200 g",
    ],
)
def test_a_word_for_carrying_elsewhere_does_not_lower_the_load(text: str) -> None:
    result = _changed(text, 200, "g", 5)
    assert result.recipe is None
    assert result.kind in {"questions", "not_understood"}


@pytest.mark.parametrize("text", ["It must hold 200 g", "reduce the load to 200 g"])
def test_a_clear_small_load_needs_no_question(text: str) -> None:
    result = _changed(text, 200, "g", 5)
    assert result.recipe
    assert result.recipe.requirements.load
    assert result.recipe.requirements.load.mass_kg == pytest.approx(0.2)


@pytest.mark.parametrize(
    ("text", "width", "expected"),
    [
        ("with a 1/4 inch hole through it", 6.35, True),
        ("a 10 mm hole for the rod", 10, True),
        ("ein 8 mm Loch", 8, True),
        ("a 10 mm rod goes through a hole", 10, False),
        ("a hole for a 10 mm rod", 10, False),
    ],
)
def test_the_width_of_a_hole_or_of_the_thing_in_it(text: str, width: float, expected: bool) -> None:
    assert said.is_hole_size(width, text) is expected


@pytest.mark.parametrize(
    ("count", "word", "expected"),
    [
        (1, "groove all around", "a groove all around"),
        (2, "groove all around", "2 grooves all around"),
        (2, "round recess", "2 round recesses"),
        (3, "shelf", "3 shelves"),
    ],
)
def test_several_things_have_the_right_plural(count: int, word: str, expected: str) -> None:
    assert _plural(count, word) == expected
