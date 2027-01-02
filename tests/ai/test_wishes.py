"""The words of the user decide: sizes in a list, square things, screws, loads and extra wishes.

The answers of the AI are made up. The parts are really built and measured.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from part_whisper.ai import chat, fastening, said
from part_whisper.ai.edits import Edit, apply
from part_whisper.ai.facts import Shape, Understanding
from part_whisper.ai.prompts import edit_task
from part_whisper.ai.scan import look_along
from part_whisper.ai.tidy import sharper_facts
from part_whisper.ai.usual import kind_of, usual_design
from part_whisper.ai.wishes import words_left
from part_whisper.contracts import ChatRequest, ChatResult
from part_whisper.geometry import build_part, describe
from part_whisper.recipe.schema import Hole, Recipe
from part_whisper.server.models import AppSettings
from tests.ai.helpers import DRAFTS, Scripted, example, facts
from tests.ai.test_repair import ask, build, built, draft
from tests.ai.test_usual import screws, size

pytestmark = pytest.mark.usefixtures("features_by_the_ai")


def made(result: ChatResult) -> Recipe:
    assert result.recipe is not None, result.message
    return result.recipe


def holes_in(recipe: Recipe) -> list[Hole]:
    return [f for f in recipe.features if isinstance(f, Hole) and f.for_screw]


# --------------------------------------------------------------------------- lists of sizes


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("a box 80 x 60 x 40 mm", (80, 60, 40)),
        ("open box, 8 x 6 x 4 cm", (80, 60, 40)),
        ('Kiste 3" x 2" x 1"', (76.2, 50.8, 25.4)),
        ('קופסה 80 על 60 על 40 מ"מ', (80, 60, 40)),
        ("box 40 x 80 x 60 mm (H x W x D)", (80, 60, 40)),
        ("plate 100 x 60", None),
    ],
)
def test_three_numbers_are_width_depth_and_height(
    text: str, expected: tuple[float, ...] | None
) -> None:
    found = said.triple(text)
    assert (found.sizes if found else None) == expected
    assert said.area(text) is None or expected is None


def test_a_box_has_its_sizes_in_the_order_of_the_text() -> None:
    wrong = [size("height", 80), size("width", 60), size("depth", 40)]
    result = ask("a box 80 x 60 x 40 mm", facts(shape="box", sizes=wrong))
    assert built(result).measurements.size == pytest.approx([80, 60, 40], abs=0.01)  # type: ignore[union-attr]


def test_a_block_in_another_order_goes_back_to_the_ai() -> None:
    def block(*order: str) -> dict[str, Any]:
        body = {"type": "block", "id": "body", "size": list(order)}
        return draft([body], width=50, depth=30, height=20)

    wrong, right = block("height", "width", "depth"), block("width", "depth", "height")
    result = ask("Block 50 x 30 x 20 mm", facts(shape="block"), wrong, right)
    assert built(result).measurements.size == pytest.approx([50, 30, 20], abs=0.01)  # type: ignore[union-attr]


# --------------------------------------------------------------------------- square things


@pytest.mark.parametrize(
    ("text", "shape", "sizes"),
    [
        ("a square cap for a 25 x 25 mm tube", "cap", [size("tube", 25)]),
        ("Kappe für ein Vierkantrohr 25 mm", "cap", [size("width", 25)]),
        ('פקק מרובע לחור 25 מ"מ', "plug", [size("hole", 25)]),
        ("plug for a 40 x 20 mm hole", "plug", [size("hole", 40), size("hole", 20)]),
        ("a square coaster, 9 cm", "cup", [size("width", 9, "cm")]),
    ],
)
def test_square_things_are_not_round(text: str, shape: Shape, sizes: list[dict[str, Any]]) -> None:
    recipe = made(ask(text, facts(shape=shape, sizes=sizes)))
    assert not [f for f in recipe.features if f.type == "cylinder"]
    part = asyncio.run(build(recipe))
    assert part.ok
    assert part.measurements
    assert not [row for row in part.rows if row.status == "not_met"]


def test_a_square_cap_fits_over_its_tube() -> None:
    result = ask("a square cap for a 25 x 25 mm tube", facts(shape="cap", sizes=[size("tube", 25)]))
    values = made(result).values()
    assert values["box_length"] == values["box_width"] == 25
    inside = next(f for f in made(result).features if f.id == "inside")
    assert inside.size == ["box_length + gap", "box_width + gap"]  # type: ignore[union-attr]


# --------------------------------------------------------------------------- no screws


@pytest.mark.parametrize(
    "text",
    [
        "no screws",
        "without screws",
        "glued on",
        "sticky back",
        "fixed with double sided tape",
        "no drilling",
        "ohne Schrauben",
        "zum Ankleben",
        "mit Klebeband",
        "ohne zu bohren",
        "בלי ברגים",
        "ללא קידוח",
        "להדבקה על הקיר",
    ],
)
def test_no_screws_in_three_languages(text: str) -> None:
    assert fastening.no_screws(text)


@pytest.mark.parametrize(
    "text",
    ["two M4 screws", "holder for my glue gun", "a tray for sticky notes", "holder for tape",
     "not too large, two screws"],
)  # fmt: skip
def test_things_that_only_sound_like_glue(text: str) -> None:
    assert not fastening.no_screws(text)


@pytest.mark.parametrize(
    ("text", "shape"),
    [
        ("a coat hook, glued on, no screws", "hook"),
        ("Halter für ein 15 mm Rohr, zum Ankleben", "clip"),
        ("holder for 3 brushes on the wall, each 9 mm thick, no drilling", "rack"),
    ],
)
def test_without_screws_there_are_no_screw_holes(text: str, shape: Shape) -> None:
    sizes = {"clip": [size("pipe", 15)], "rack": [size("thickness", 9)]}.get(shape, [])
    for guess in ([], screws(2)):
        result = ask(text, facts(shape=shape, sizes=sizes, screws=guess))
        recipe = made(result)
        assert not holes_in(recipe)
        assert not recipe.requirements.screws
        assert "screw" not in recipe.summary
        assert any("no screw holes" in line for line in recipe.assumptions)


def test_the_ai_may_not_add_screw_holes_either() -> None:
    plate = {"type": "block", "id": "body", "size": ["width", "depth", "height"]}
    hole = {"type": "hole", "id": "screw_holes", "on": "body.top", "at": [["-20", 0], [20, 0]],
            "diameter": "hole", "for_screw": "M4"}  # fmt: skip
    answer = draft([plate, hole], width=80, depth=40, height=5, hole=4.5)
    result = ask("a name plate 80 mm wide, glued to the door", facts(shape="plate"), answer)
    assert not holes_in(made(result))


def test_screws_that_nobody_named_are_an_assumption() -> None:
    silent = made(ask("a coat hook", facts(shape="hook")))
    assert any("M4, because you named no screws" in line for line in silent.assumptions)
    some = made(ask("a coat hook with two screws", facts(shape="hook", screws=screws(2, "M6"))))
    assert any("M4, because you named no size" in line for line in some.assumptions)
    named = made(ask("a coat hook with two M4 screws", facts(shape="hook", screws=screws(2))))
    assert not any("because you named" in line for line in named.assumptions)


# --------------------------------------------------------------------------- sizes of screws


@pytest.mark.parametrize(
    ("text", "count", "thickness", "hole"),
    [
        ("two 1/4 inch bolts", 2, 6.35, "M6"),
        ("two 5 mm screws", 2, 5, "M5"),
        ("two No. 8 screws", 2, 4.166, "M4"),
        ("four #10 wood screws", 4, 4.826, "M5"),
        ("zwei 4 mm Schrauben", 2, 4, "M4"),
        ("2 Schrauben 3,5 x 40 mm", 2, 3.5, "M4"),
        ("4x M3 screws", 4, 3, "M3"),
        ("mit vier Löchern für M5-Schrauben", 4, 5, "M5"),
        ("4 countersunk M3 holes", 4, 3, "M3"),
        ("שני ברגים M4", 2, 4, "M4"),
        ("1/4 inch bolts", None, 6.35, "M6"),
        ("two M12 bolts", 2, 12, None),
        ("two M4 screws 96 mm apart", 2, 4, "M4"),
        ("15 mm Rohr zum Anschrauben, zwei M4 Schrauben", 2, 4, "M4"),
        ("a 20 mm pipe with two M5 screws", 2, 5, "M5"),
    ],
)
def test_a_size_is_no_count(text: str, count: int | None, thickness: float, hole: str) -> None:
    assert said.count_before(text, said.SCREWS) == count
    (found,) = said.screw_sizes(text)
    assert found.diameter == pytest.approx(thickness, abs=0.01)
    assert fastening.hole_for(found.diameter) == hole


def test_every_screw_fits_through_the_hole_that_is_chosen_for_it() -> None:
    from part_whisper.ai.finish import CLEARANCE

    for tenth in range(10, 105):
        size = fastening.hole_for(tenth / 10)
        assert size is not None
        assert CLEARANCE[size][1] > tenth / 10


def test_the_screws_of_the_user_are_not_replaced() -> None:
    understood = facts(shape="hook", screws=screws(2, "M6"))
    result = ask("a coat hook with two 1/4 inch bolts", understood)
    recipe = made(result)
    (holes,) = holes_in(recipe)
    assert (holes.for_screw, len(holes.at)) == ("M6", 2)
    assert recipe.values()["hole_diameter"] > 6.35
    assert any("1/4 inch" in line and "M6" in line for line in recipe.assumptions)
    assert recipe.requirements.screws[0].count == 2


def test_screws_that_are_too_thick_are_named() -> None:
    understood = facts(shape="hook", screws=screws(2, "M10"))
    result = ask("a coat hook with two M12 screws", understood, DRAFTS["coat_hook"]["draft"])
    assert "M12" in result.message
    assert "Not done" in result.message


# --------------------------------------------------------------------------- a new load in the chat


def flange() -> Recipe:
    """A part that is pulled up, over its whole face, and only for a short time."""
    recipe = example("flange")
    load = {"force_n": 200, "direction": [0, 0, 1], "area": "whole_face", "constant": False}
    data = recipe.model_dump()
    data["requirements"]["load"] = load
    data["assumptions"] = ["A force of 200 N pulls at the flange.", "The pipe is round."]
    return Recipe.model_validate(data)


def new_load(text: str, value: float, unit: str = "N", direction: str = "down") -> tuple[Any, str]:
    operation = {"op": "set_load", "value": value, "unit": unit, "direction": direction}
    edit = Edit.model_validate({"wish": "change", "operations": [operation]})
    return apply(flange(), edit, text)


def test_a_new_load_keeps_its_direction() -> None:
    new, sentence = new_load("the force is 800 N now", 800)
    load = new.requirements.load
    assert (load.force_n, load.direction) == (800, [0, 0, 1])
    assert (load.area, load.constant) == ("whole_face", False)
    assert "800 N" in sentence
    assert "up" in sentence


def test_a_new_direction_needs_a_word_of_the_user() -> None:
    new, sentence = new_load("the force is 800 N now and it presses down", 800)
    assert new.requirements.load.direction == [0, 0, -1]
    assert "down" in sentence


def test_assumptions_about_the_old_load_go() -> None:
    new, _ = new_load("the force is 800 N now", 800)
    assert not any("200 N" in line for line in new.assumptions)
    assert "The pipe is round." in new.assumptions


def test_the_ai_sees_the_whole_load() -> None:
    task = edit_task(flange(), "the force is 800 N now", [])
    assert '"load_direction":"up"' in task
    assert "whole_face" in task


# --------------------------------------------------------------------------- every word counts


def left(text: str, **changes: Any) -> list[str]:
    understood = Understanding.model_validate(facts(shape="outline", task="") | changes)
    return words_left(understood.model_copy(update={"shape": kind_of(understood, text)}), text)


@pytest.mark.parametrize(
    "text",
    [
        "a cup with two handles",
        "a cup with a loop",
        "a tray with three feet",
        "a cup with feet",
        "a tray with a handle on each side",
        "a towel hook with a loop",
        "a cup without a bottom",
        "a ceiling hook",
        "a folding hook",
        "a cup for 60 pens",
        "a pen cup with a spout",
        "a coaster shaped like a leaf",
        "a door wedge with a rubber strip",
        "a phone stand that turns",
        "a hook with a shelf on top",
        "a lid for a jar with a hole for a straw",
        "a phone stand and a pen cup",
        "Becher mit zwei Henkeln",
        "Klapphaken für die Wand",
        "Deckenhaken",
        "Becher ohne Boden",
        "כוס עם לולאה",
        "וו לתקרה",
        "כוס בלי תחתית",
    ],
)
def test_wishes_that_our_designs_do_not_know(text: str) -> None:
    assert left(text)


@pytest.mark.parametrize(
    "text",
    [
        "a lid for a jam jar, 64 mm",
        "a cup with a handle",
        "a tray with feet",
        "Becher mit Henkel",
        "כוס עם ידית",
        "door wedge, 9 cm long",
        "hook for a bath towel, holds 2 kg, two M4 screws",
        "coat hook with two M4 screw holes, glued on",
        "holder for 5 screwdrivers on the wall, each 7 mm thick",
        "a coaster with a small rim, 9 cm",
        "soap dish 12 x 8 cm with holes in the bottom so the water runs out",
        "Becher für Stifte, 7 cm breit und 9 cm hoch",
        "Kappe für ein Stuhlbein, das Rohr ist außen 25 mm dick",
        'כוס לעפרונות, קוטר 7 ס"מ',
        "וו למעיל עם שני ברגים",
        'מכסה לקופסה, הקופסה מבחוץ 100 על 60 מ"מ',
    ],
)
def test_usual_words_are_understood(text: str) -> None:
    assert left(text) == []


@pytest.mark.parametrize(
    ("text", "shape"),
    [
        ("rail with 30 hooks", "hook"),
        ("rail with 5000 hooks", "hook"),
        ("holder for 61 pens, each 9 mm thick", "rack"),
        ("holder for 5000 pens, each 9 mm thick", "rack"),
    ],
)
def test_a_count_that_is_too_large_never_becomes_one(text: str, shape: Shape) -> None:
    sizes = [size("thickness", 9)] if shape == "rack" else []
    understood = Understanding.model_validate(facts(shape=shape, sizes=sizes))
    assert usual_design(sharper_facts(understood, text), text) is None


def cup() -> dict[str, Any]:
    return DRAFTS["cup"]["draft"]


def test_a_loop_is_sent_back_once_and_then_named() -> None:
    understood = facts(shape="cup", sizes=[size("width", 6, "cm")])
    ai = Scripted(understood, cup(), cup(), cup())
    request = ChatRequest(message="a cup 6 cm wide with a loop")
    result = asyncio.run(chat(request, AppSettings(), provider=ai, try_build=build))
    assert "loop" in ai.asked[2].turns[-1].text
    assert "Not done as you asked: a loop" in result.message
    assert len(ai.asked) == 3


def test_a_handle_that_is_there_is_not_missed() -> None:
    answer = cup()
    grip = {"type": "block", "id": "handle", "size": ["grip", 8, 40], "at": [32, 0, 25]}
    answer = answer | {
        "features": [answer["features"][0], grip, answer["features"][1]],
        "parameters": [
            *answer["parameters"],
            {"id": "grip", "label": "Handle", "value": 20, "unit": "mm"},
        ],
    }
    understood = facts(shape="cup", sizes=[size("width", 6, "cm")])
    result = ask("a cup 6 cm wide with a handle", understood, answer)
    assert "Not done" not in result.message


def test_no_bottom_means_open() -> None:
    understood = facts(shape="cup", sizes=[size("width", 6, "cm")])
    result = ask("a cup 6 cm wide without a bottom", understood, cup(), cup(), cup())
    part = built(result)
    ends = look_along(part, 2)
    assert ends
    assert ends.open > 0 or "open at the bottom" in result.message


def test_too_few_hooks_are_named() -> None:
    answer = DRAFTS["coat_hook"]["draft"]
    understood = facts(shape="hook", sizes=[size("width", 18)])
    result = ask("rail with 30 hooks, 18 mm wide", understood, answer, answer, answer)
    assert "30 hooks" in result.message


@pytest.mark.parametrize(
    ("text", "task"),
    [
        ("a cup 6 cm wide with a rubber strip", "A cup."),
        ("Becher, 6 cm breit, mit Gummistreifen", "A cup with a rubber strip."),
    ],
)
def test_an_unknown_extra_is_named_for_a_look(text: str, task: str) -> None:
    understood = facts(shape="cup", sizes=[size("width", 6, "cm")], task=task)
    result = ask(text, understood, cup(), cup(), cup())
    assert "Please check yourself: rubber strip." in result.message


def test_a_known_extra_needs_no_look() -> None:
    understood = facts(shape="cup", sizes=[size("width", 6, "cm")])
    result = ask("a cup 6 cm wide with a wall of 2.5 mm", understood, cup(), cup(), cup())
    assert "check yourself" not in result.message


@pytest.mark.parametrize(
    ("text", "shape", "sizes", "outside", "feature"),
    [
        ("mug with a handle, 8 cm wide and 9 cm high", "cup",
         [size("width", 8, "cm"), size("height", 9, "cm")], (None, 80, 90), "handle_grip"),
        ("a coaster without a rim, 10 cm, 5 mm thick", "round",
         [size("width", 10, "cm"), size("thickness", 5)], (100, 100, 5), "body"),
        ("soap dish 11 x 7 cm, with four feet and no holes", "box",
         [size("width", 11, "cm"), size("depth", 7, "cm")], (110, 70, None), "feet"),
        ("square cup for pens, 7 x 7 cm, height 9 cm", "cup",
         [size("width", 7, "cm"), size("depth", 7, "cm"), size("height", 9, "cm")],
         (70, 70, 90), "inside"),
    ],
)  # fmt: skip
def test_our_own_designs_with_an_extra(
    text: str, shape: str, sizes: list[Any], outside: tuple[Any, ...], feature: str
) -> None:
    result = ask(text, facts(shape=shape, sizes=sizes))
    assert result.recipe
    assert feature in {f.id for f in result.recipe.features}
    assert "Not done" not in result.message
    built = describe(build_part(result.recipe))
    assert built.ok
    assert built.measurements
    for real, wanted in zip(built.measurements.size, outside, strict=True):
        assert wanted is None or real == pytest.approx(wanted)


def test_a_flat_coaster_is_solid() -> None:
    sizes = [size("width", 10, "cm"), size("thickness", 5)]
    result = ask("a coaster without a rim, 10 cm, 5 mm thick", facts(shape="round", sizes=sizes))
    assert result.recipe
    assert [f.type for f in result.recipe.features] == ["cylinder"]


@pytest.mark.parametrize("count", [40, 37, 60])
def test_a_rack_for_many_things_has_a_hole_for_each(count: int) -> None:
    result = ask(f"holder for {count} pencils", facts(shape="rack"))
    assert result.recipe
    assert len(describe(build_part(result.recipe)).measurements.holes) == count  # type: ignore[union-attr]


def test_a_round_handle_from_behind_is_a_knob() -> None:
    understood = facts(
        shape="round",
        task="A round drawer handle with a diameter of 25 mm and one M4 screw hole at the back.",
        sizes=[size("diameter", 25)],
        screws=[{"said": "בורג M4 אחד", "size": "M4", "count": 1}],
    )
    result = ask('ידית עגולה למגירה, קוטר 25 מ"מ, עם בורג M4 אחד מאחור', understood)
    assert result.recipe


def test_a_round_part_for_a_square_wish_is_named() -> None:
    understood = facts(shape="cup", sizes=[size("width", 6, "cm")])
    text = "a square cup 6 cm wide with a slot for a spoon"
    result = ask(text, understood, cup(), cup(), cup())
    assert "a square shape (the part is round)" in result.message


@pytest.mark.parametrize(
    ("text", "units"),
    [
        ("a dish with 4 feet", [None]),
        ("a dish on two feet", [None]),
        ("a shelf 4 feet wide", ["ft"]),
        ("a pole with 4 feet length", ["ft"]),
    ],
)
def test_the_feet_of_a_thing_are_no_length(text: str, units: list[str | None]) -> None:
    assert [mention.unit for mention in said.mentions(text)] == units


def test_a_distance_between_holes_means_two_screws() -> None:
    understood = facts(
        shape="bracket",
        sizes=[size("hole_spacing", 96)],
        screws=[{"said": "M4", "size": "M4", "count": 1}],
    )
    result = ask("Griff für eine Schublade, Lochabstand 96 mm, M4", understood)
    assert result.recipe
    assert [screw.count for screw in result.recipe.requirements.screws] == [2]


@pytest.mark.parametrize(
    "text",
    [
        "a lid for a jar with 80 mm outside diameter, with a 10 mm hole in the middle for a straw",
        "Deckel für ein Glas, 80 mm, mit einem 10 mm Loch in der Mitte",
    ],
)
def test_a_lid_with_a_hole_in_the_middle_is_still_a_lid(text: str) -> None:
    result = ask(text, facts(shape="cap", sizes=[size("diameter", 80), size("hole_diameter", 10)]))
    assert result.recipe
    built = describe(build_part(result.recipe))
    assert built.measurements
    assert sorted(hole.diameter for hole in built.measurements.holes) == pytest.approx([10, 80.4])


# --------------------------------------------------------------------------- what the model showed


@pytest.mark.parametrize(
    ("text", "count"),
    [
        ("add two more screw holes", 4),
        ("please add 2 more M4 screw holes.", 4),
        ("füge zwei weitere Schraubenlöcher hinzu", 4),
    ],
)
def test_more_screw_holes_are_the_old_ones_mirrored(text: str, count: int) -> None:
    ai = Scripted()
    request = ChatRequest(message=text, recipe=example("wall_bracket"))
    result = asyncio.run(chat(request, AppSettings(), provider=ai, try_build=build))
    assert ai.asked == []
    assert result.recipe
    assert [screws.count for screws in result.recipe.requirements.screws] == [count]
    assert str(count) in result.message
    built = describe(build_part(result.recipe))
    assert built.measurements
    assert len(built.measurements.holes) == count
    assert {row.status for row in built.rows} == {"met"}


def test_screw_holes_at_a_named_place_go_to_the_ai() -> None:
    ai = Scripted({"wish": "unclear", "operations": [], "message": "Where?"})
    text = "add two more screw holes in the shelf"
    request = ChatRequest(message=text, recipe=example("wall_bracket"))
    asyncio.run(chat(request, AppSettings(), provider=ai, try_build=build))
    assert len(ai.asked) == 1


def test_a_row_of_hooks_for_a_heavy_load_is_still_a_row_of_hooks() -> None:
    load = {"said": "5 kg on each hook", "value": 5, "unit": "kg", "direction": "down"}
    result = ask("a rail with 3 hooks, 5 kg on each hook", facts(shape="hook", load=load))
    assert result.recipe
    assert result.recipe.requirements.load
    assert result.recipe.requirements.load.mass_kg == 15
    assert "3 hooks" in result.message


def test_a_hole_larger_than_the_plate_is_no_part() -> None:
    sizes = [size("width", 40), size("height", 40), size("hole_diameter", 60)]
    text = "A flat plate 40 x 40 mm with a round hole of 60 mm through its face"
    result = ask(text, facts(shape="plate", sizes=sizes))
    assert result.kind == "not_understood"
    assert "A hole of 60 mm does not fit into a part of 40 x 40 mm" in result.message
