"""Usual things are built from our own designs. The parts are really built and measured here."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from part_whisper.ai import chat
from part_whisper.ai.facts import Shape, Understanding
from part_whisper.ai.said import area
from part_whisper.ai.scan import Scan, look_along
from part_whisper.ai.tidy import asks_hole, sharper_facts
from part_whisper.ai.usual import kind_of, name_from, usual_design
from part_whisper.checks import run_checks
from part_whisper.contracts import BuildResult, ChatRequest, CheckSettings
from part_whisper.geometry import build_part
from part_whisper.recipe.schema import Recipe
from part_whisper.server.models import AppSettings
from tests.ai.helpers import Scripted, facts
from tests.ai.test_repair import ask, build


def size(of: str, value: float, unit: str = "mm") -> dict[str, Any]:
    return {"said": str(value), "of": of, "value": value, "unit": unit}


def screws(count: int, name: str = "M4") -> list[dict[str, Any]]:
    return [{"said": f"{count} {name}", "size": name, "count": count}]


def kilos(value: float) -> dict[str, Any]:
    return {"said": f"{value} kg", "value": value, "unit": "kg", "direction": "down"}


CASES: list[tuple[str, dict[str, Any]]] = [
    ("lid for a 64 mm glass", facts(shape="cap", sizes=[size("glass diameter", 64)])),
    (
        "Deckel für eine Kiste 12 x 8 cm",
        facts(shape="lid", sizes=[size("length", 12, "cm"), size("width", 8, "cm")]),
    ),
    ("plug for a 28 mm hole", facts(shape="plug", sizes=[size("diameter", 28)])),
    (
        "adapter from a 50 mm pipe to a 32 mm pipe",
        facts(shape="adapter", sizes=[size("diameter", 50), size("diameter", 32)]),
    ),
    (
        "adapter, one end goes into a 35 mm hose, the other into a 30 mm hose",
        facts(shape="adapter", sizes=[size("diameter", 35), size("diameter", 30)]),
    ),
    ("spacer 18x5.3x7", facts(shape="round")),
    (
        "wedge 12 cm long and 3 cm high",
        facts(shape="wedge", sizes=[size("length", 12, "cm"), size("height", 3, "cm")]),
    ),
    (
        "foot 35 mm wide, one M6 screw",
        facts(shape="foot", sizes=[size("width", 35)], screws=screws(1, "M6")),
    ),
    ("knob for a 6 mm shaft", facts(shape="knob", sizes=[size("shaft diameter", 6)])),
    ("knob with one M5 screw", facts(shape="knob", screws=screws(1, "M5"))),
    (
        "handle, two M4 screws 64 mm apart",
        facts(shape="handle", sizes=[size("distance", 64)], screws=screws(2)),
    ),
    (
        "divider 30 cm long and 8 cm high",
        facts(shape="divider", sizes=[size("length", 30, "cm"), size("height", 8, "cm")]),
    ),
    (
        "clip for a 32 mm pipe, two M5 screws",
        facts(shape="clip", sizes=[size("pipe diameter", 32)], screws=screws(2, "M5")),
    ),
    (
        "stand for a phone 80 mm wide and 11 mm thick",
        facts(shape="stand", sizes=[size("width", 80), size("thickness", 11)]),
    ),
    ("holder for 8 pens, each 10 mm thick", facts(shape="rack", sizes=[size("thickness", 10)])),
    (
        "wall holder for 3 brushes, 9 mm thick, two M4 screws",
        facts(shape="rack", sizes=[size("thickness", 9)], screws=screws(2)),
    ),
    ("coaster 95 mm", facts(shape="cup", sizes=[size("diameter", 95)], task="A round coaster.")),
    (
        "tray 20 x 12 cm with holes in the bottom",
        facts(shape="box", sizes=[size("width", 20, "cm"), size("depth", 12, "cm")]),
    ),
    ("a coat hook for the wall", facts(shape="hook")),
    ("Haken 25 mm breit", facts(shape="hook", sizes=[size("width", 25)])),
    ("מתלה עם שלושה ווים", facts(shape="hook", screws=screws(3, "M3"))),
    ("rail with 4 hooks, two M4 screws", facts(shape="hook", screws=screws(2))),
    (
        "angle to join two boards, four M5 screws",
        facts(shape="bracket", screws=screws(4, "M5"), task="A corner bracket."),
    ),
    (
        "holder for my headphones, 4 screws, should hold 1 kg",
        facts(
            shape="hook",
            screws=screws(4),
            load={"said": "1 kg", "value": 1, "unit": "kg", "direction": "down"},
        ),
    ),
    (
        "foot 60 mm wide and 30 mm high",
        facts(shape="foot", sizes=[size("width", 60), size("height", 30)]),
    ),
    ("an egg cup", facts(shape="cup")),
    (
        'open box, inside 3" by 2" and 1.5" deep, walls 2 mm',
        facts(
            shape="box",
            sizes=[
                size("width", 3, "in"),
                size("height", 2, "in"),
                size("depth", 1.5, "in"),
                size("wall thickness", 2),
            ],
        ),
    ),
    (
        "Wandhaken, 25 mm breit, mit zwei Löchern für M4-Schrauben",
        facts(shape="hook", sizes=[size("width", 25)], screws=screws(2)),
    ),
    ("holder for 4 AA batteries", facts(shape="rack")),
    (
        "A wall bracket holding 5 kg, with two M4 screw holes, 3D-printable without supports",
        facts(shape="bracket", screws=screws(2), load=kilos(5)),
    ),
    (
        "A bracket for the wall that carries 8 kg, with three M5 screw holes",
        facts(shape="bracket", screws=screws(3, "M5"), load=kilos(8)),
    ),
    (
        "wall bracket 90 mm wide with four M6 screws",
        facts(shape="bracket", sizes=[size("width", 90)], screws=screws(4, "M6")),
    ),
    (
        "Wandwinkel, der 5 kg trägt, mit zwei M4-Löchern",
        facts(shape="bracket", screws=screws(2), load=kilos(5)),
    ),
    ('זוויתן לקיר שמחזיק 5 ק"ג', facts(shape="bracket", load=kilos(5))),
    ("a bracket for my shelf", facts(shape="bracket")),
    (
        "Regalwinkel 20 cm lang für 10 kg, zwei M5 Schrauben",
        facts(
            shape="bracket",
            sizes=[size("length", 20, "cm")],
            screws=screws(2, "M5"),
            load=kilos(10),
        ),
    ),
]  # fmt: skip


@pytest.mark.parametrize(("text", "understood"), CASES, ids=[text for text, _ in CASES])
def test_usual_things_need_no_design_by_the_ai(text: str, understood: dict[str, Any]) -> None:
    # There is only one prepared answer, so a second request would fail.
    result = ask(text, understood)
    assert result.kind == "recipe", result.message
    assert result.recipe is not None
    part = asyncio.run(build(result.recipe))
    assert part.ok
    bad = [(row.asked, row.status, row.detail) for row in part.rows if row.status != "met"]
    # The gap of a stand lies between two slopes of one outline. That can't be measured yet.
    assert understood["shape"] == "stand" or not bad
    named = {
        round(s["value"] * {"cm": 10, "in": 25.4}.get(s["unit"], 1), 4) for s in understood["sizes"]
    }
    locked = {p.value for p in result.recipe.parameters if p.locked}
    assert locked <= named | {18, 5.3, 7}
    assert part.measurements
    assert part.measurements.solid_count == 1
    for axis in range(3):
        assert 3 < part.measurements.size[axis] < 400


def test_a_wish_that_is_not_usual_goes_to_the_ai() -> None:
    lid = Understanding.model_validate(
        facts(shape="cap", sizes=[size("glass diameter", 64)], task="A lid for a glass.")
    )
    assert usual_design(lid, "lid for a 64 mm glass")
    for more in (
        "with a hole for a straw",
        "with rounded edges",
        "with a slot",
        "mit Gravur",
        "and a 20 mm high handle",
    ):
        assert usual_design(lid, f"lid for a 64 mm glass {more}") is None


@pytest.mark.parametrize(
    ("text", "said", "kind"),
    [
        ("Türkeil 8 cm", "block", "wedge"),
        ("דיסקית 20x5x2", "plate", "round"),
        ("Handyhalter für den Tisch", "outline", "stand"),
        ("וו למעיל", "plate", "hook"),
        ("knob for a shaft", "cap", "knob"),
        ("Halter für ein Rohr", "bracket", "clip"),
        ("holder for my headphones", "stand", "hook"),
        ("ידית עגולה למגירה", "handle", "knob"),
        ("Deckel für ein Marmeladenglas", "round", "cap"),
        ("holder for 6 batteries", "box", "rack"),
        ("a wall bracket for a shelf", "bracket", "bracket"),
        ("a plate 60 x 40", "plate", "plate"),
        # A word of the text supports the AI, so its choice stays.
        ("tray with a handle", "box", "box"),
    ],
)
def test_clear_words_decide_the_kind(text: str, said: Shape, kind: Shape) -> None:
    understood = Understanding(wish="part", shape=said, task="A part.")
    assert kind_of(understood, text) == kind


def test_screws_without_a_size_are_m4_and_their_number_counts() -> None:
    understood = Understanding.model_validate(facts(shape="hook", screws=screws(1, "M3")))
    sharper = sharper_facts(understood, "hook with 4 screws")
    assert [(s.size, s.count) for s in sharper.screws] == [("M4", 4)]
    named = sharper_facts(understood, "hook with four M3 screws")
    assert [(s.size, s.count) for s in named.screws] == [("M3", 4)]
    both = sharper_facts(understood, "clip with one screw on each side")
    assert [(s.size, s.count) for s in both.screws] == [("M4", 2)]


def test_known_things_need_no_question() -> None:
    open_question = {"about": "use", "text": "Where is it used?", "choices": ["Home", "Work"]}
    understood = facts(shape="rack", wish="unclear", questions=[open_question])
    assert ask("Halter für 9 Bleistifte", understood).kind == "recipe"
    jar = facts(shape="cap", wish="unclear", questions=[open_question])
    assert ask("a lid for a jar", jar).kind == "questions"


@pytest.mark.parametrize(
    ("task", "name"),
    [
        ("A cap for a chair leg with an outer diameter of 25 mm.", "Cap for a chair leg"),
        ("A wedge.", "Wedge"),
        ("", ""),
    ],
)
def test_the_name_comes_from_the_task(task: str, name: str) -> None:
    assert name_from(task) == name


def test_a_look_through_a_part() -> None:
    def seen(text: str, understood: dict[str, Any]) -> BuildResult:
        recipe: Recipe | None = ask(text, understood).recipe
        assert recipe
        return asyncio.run(build(recipe))

    ring = look_along(seen("spacer 18x15x7", facts(shape="round")), 2)
    assert ring
    assert ring.open > 0.8
    cap = seen(CASES[0][0], CASES[0][1])
    assert cap.mesh
    scan = Scan.of(cap.mesh)
    # One layer of material in the middle: the top.
    (line,) = scan.material(2, (scan.low + scan.high)[None, :2] / 2)
    assert len(line) == 1
    assert line[0][1] - line[0][0] == pytest.approx(2, abs=0.01)
    assert Scripted(facts()).model


def test_what_must_fit_follows_its_slider_and_goes_with_it() -> None:
    made = ask(CASES[0][0], CASES[0][1]).recipe
    assert made
    (wanted,) = made.requirements.dimensions
    assert wanted.at_least == "rod"
    wider = {"op": "set_value", "parameter": "rod", "value": 70, "unit": "mm"}
    plain = {
        "op": "change_feature",
        "feature": {
            "type": "hole",
            "id": "recess",
            "on": "body.bottom",
            "at": [[0, 0]],
            "diameter": "inside",
            "depth": "height - wall",
        },
        "parameters": [{"id": "inside", "label": "Inside", "value": 50, "unit": "mm"}],
    }
    for operations, expected in (([wider], "70 mm"), ([plain], None)):
        answer = {"wish": "change", "operations": operations, "message": "Done."}
        request = ChatRequest(message="for a 70 mm glass, 50 mm inside", recipe=made)
        new = asyncio.run(
            chat(request, AppSettings(), provider=Scripted(answer), try_build=build)
        ).recipe
        assert new
        rows = [r.asked for r in asyncio.run(build(new)).rows]
        if expected:
            assert any(expected in row for row in rows), rows


def test_a_row_of_hooks_has_as_many_hooks_as_asked() -> None:
    for text, count in (("rail with 4 hooks", 4), ("מתלה עם שלושה ווים", 3)):
        recipe = ask(text, facts(shape="hook")).recipe
        assert recipe
        assert recipe.feature("hooks").count == count  # type: ignore[union-attr]


def test_usual_sizes_of_things_are_shown_as_assumed() -> None:
    recipe = ask("holder for 4 AA batteries", facts(shape="rack")).recipe
    assert recipe
    assert recipe.parameter("marker").value == 14.5
    assert not any(p.locked for p in recipe.parameters)
    assert any("An AA battery is usually" in line for line in recipe.assumptions)


def test_a_size_keeps_the_name_it_has_in_the_text() -> None:
    wrong = Understanding.model_validate(facts(shape="stand", sizes=[size("height", 10)]))
    assert sharper_facts(wrong, "the tablet is 10 mm thick").sizes[0].of == "thickness"


def test_a_figure_is_refused_even_when_the_ai_would_try() -> None:
    for text in ("eine Ente als Figur", "a small statue of a lion", "פסל קטן"):
        assert ask(text, facts(shape="outline")).kind == "out_of_scope"
    understood = Understanding.model_validate(facts(shape="stand"))
    assert sharper_facts(understood, "a figure stand").wish == "part"


def test_a_knob_stays_within_the_space() -> None:
    space = {"said": "at most 25 x 25 x 15 mm", "x": 25, "y": 25, "z": 15, "unit": "mm"}
    sizes = [size("shaft", 6), size("overall", 25)]
    text = "knob for a 6 mm shaft, at most 25 x 25 x 15 mm"
    recipe = ask(text, facts(shape="knob", sizes=sizes, max_size=space)).recipe
    assert recipe
    part = asyncio.run(build(recipe))
    assert part.measurements
    assert part.measurements.size == pytest.approx([25, 25, 15])
    assert {p.value for p in recipe.parameters if p.locked} == {6}
    assert not [row for row in part.rows if row.status != "met"]


@pytest.mark.parametrize(("value", "unit", "width"), [(300, "g", 18), (1, "kg", 18), (9, "kg", 32)])
def test_a_hook_is_as_wide_as_its_load_needs(value: float, unit: str, width: float) -> None:
    load = {"said": f"{value} {unit}", "value": value, "unit": unit, "direction": "down"}
    recipe = ask(f"a hook for {value} {unit}", facts(shape="hook", load=load)).recipe
    assert recipe
    assert recipe.parameter("width").value == width


def test_a_knob_for_a_screw_does_not_name_a_shaft() -> None:
    recipe = ask("knob with one M5 screw", facts(shape="knob", screws=screws(1, "M5"))).recipe
    assert recipe
    assert "screw" in recipe.summary
    assert "shaft" not in recipe.summary


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("tray 12 x 9 cm", (120, 90)),
        ('3" by 2" and 1.5" deep', (76.2, 50.8)),
        ('מגש 12 על 9 ס"מ', (120, 90)),
        ("Schale 80 mal 60", (80, 60)),
        ("ring 20x10x3", None),
        ("a tray", None),
    ],
)
def test_a_pair_of_sizes_is_read(text: str, expected: tuple[float, float] | None) -> None:
    found = area(text)
    assert found == (None if expected is None else pytest.approx(expected))


def test_a_deep_box_is_as_high_as_it_is_deep() -> None:
    text, understood = next(case for case in CASES if "1.5" in case[0])
    recipe = ask(text, understood).recipe
    assert recipe
    part = asyncio.run(build(recipe))
    assert part.measurements
    assert part.measurements.size == pytest.approx((80.2, 54.8, 40.1), abs=0.01)


def test_screw_holes_are_no_other_holes() -> None:
    assert not asks_hole("mit zwei Löchern für M4-Schrauben")
    assert not asks_hole("with two screw holes")
    assert asks_hole("with two screw holes and a hole for a cable")


@pytest.mark.parametrize(
    ("text", "kilo"),
    [
        ("A wall bracket holding 5 kg, with two M4 screw holes", 5),
        ("A wall bracket holding 20 kg, with two M4 screw holes", 20),
        ("A shelf bracket holding 25 kg, with two M4 screw holes", 25),
        ("A shelf bracket 80 mm deep holding 30 kg, with two M4 screw holes", 30),
    ],
)
def test_a_bracket_gets_thicker_with_its_load(text: str, kilo: float) -> None:
    deep = [size("depth", 80)] if "80 mm" in text else []
    result = ask(text, facts(shape="bracket", sizes=deep, screws=screws(2), load=kilos(kilo)))
    assert result.recipe
    checks = run_checks(build_part(result.recipe), CheckSettings(), lambda *_: None)
    assert checks.stress.verdict == "looks_ok", checks.stress.headline
    assert (checks.stress.safety_factor or 0) >= 3.5
    chosen = next(d for d in checks.printing.directions if d.id == checks.printing.chosen)
    assert not chosen.needs_supports


@pytest.mark.parametrize(
    ("of", "value"),
    [("thickness", 0.1), ("thickness", 50), ("depth", -100), ("depth", 20), ("depth", 400)],
)
def test_a_shelf_bracket_stays_inside_its_limits(of: str, value: float) -> None:
    text = f"A shelf bracket {value} mm in {of}"
    understood = facts(shape="bracket", sizes=[size(of, value)], load=kilos(5))
    assert usual_design(Understanding.model_validate(understood), text) is None


PLAIN_BRACKETS: list[tuple[str, dict[str, Any]]] = [
    ("A wall bracket", {}),
    ("Wandwinkel, der 5 kg trägt, mit zwei M4-Löchern", {"screws": screws(2)}),
    ('זווית למדף שמחזיקה 10 ק"ג', {"load": kilos(10)}),
    ("Bracket to hold 20 lb on the wall", {"load": kilos(9)}),
    ("bracket that carries between 4 and 9 kg, two M5 screws", {"load": kilos(9)}),
    ("Wall bracket that supports 5 kg", {}),
    ("Wall bracket, mounted with two M4 screws, 5 kg", {"screws": screws(2)}),
    ("Shelf brackets for 10 kg", {"load": kilos(10)}),
    ("L-shaped wall bracket, 5 kg", {}),
    ("Shelf bracket for books, 10 kg", {"load": kilos(10)}),
    ("Wall bracket, 80 mm arm, 5 kg", {"sizes": [size("arm length", 80)]}),
    ("Wandhalterung für 5 kg", {}),
    ("Wall bracket made of PETG for 10 kg", {"material": "PETG", "load": kilos(10)}),
    ("A wall bracket . Heavy, 20 kg", {"load": kilos(20)}),
    ("Wall bracket. Light, up to 5 kg", {}),
    ("Wall bracket, two M4 screws, 80 mm deep, 5 kg", {"sizes": [size("depth", 80)]}),
    ("Wall bracket, 5 mm thick, 5 kg", {"sizes": [size("thickness", 5)]}),
    (
        "A shelf bracket for a 200 mm deep shelf, 10 kg",
        {"load": kilos(10), "sizes": [size("shelf depth", 200)]},
    ),
]
OTHER_BRACKETS: list[tuple[str, dict[str, Any]]] = [
    ("Bracket for a 5 kg lamp", {}),
    ("TV bracket for the wall, 5 kg", {}),
    ("Two wall brackets for 5 kg", {}),
    ("A wall bracket holding 5 kg, with a slot for a belt", {}),
    ("A wall bracket with one M4 screw, holds 5 kg", {"screws": screws(1)}),
    ("A wall bracket holding 300 kg", {"load": kilos(300)}),
    ("A wall bracket 200 mm wide, holds 5 kg", {"sizes": [size("width", 200)]}),
    ("Ceiling bracket, holds 5 kg", {}),
    ("Wall bracket, 4 M4 screws, two in the wall and two in the arm", {"screws": screws(4)}),
    ("Wall bracket, two M4 screws one over the other", {"screws": screws(2)}),
    ("Wall bracket, two M4 screws 40 mm apart", {"screws": screws(2)}),
    ("Wall bracket, two M4 screws 50 mm long", {"sizes": [size("length", 50)]}),
    ("Shelf bracket with 100 mm long M5 screws", {"sizes": [size("screw length", 100)]}),
    ("Shelf bracket screwed to the shelf with two M4 screws", {"screws": screws(2)}),
    ("Wall bracket with 4 holes", {}),
    ("Wall bracket with a 45 degree angle", {}),
    ("Winkel für die Wand, 30 Grad", {}),
    ("Angle of 45 degrees to join two boards", {"load": None}),
    ("Corner bracket to join two boards, 6 holes", {"load": None}),
    ("Wall bracket with an arm on both sides", {}),
    ("A shelf bracket that goes over the shelf", {}),
    ("Shelf bracket, the shelf hangs under it", {}),
    ("A wall bracket for a pot", {}),
    ("Wall bracket that holds 50 N from the side", {}),
    ("Shelf bracket for a heavy load", {"load": None}),
    ("Shelf bracket, 2 M5 screws for the wall and 2 for the shelf", {"screws": screws(4, "M5")}),
    ("Bracket with two M4 screws for the shelf", {"screws": screws(2)}),
    ("Bracket for a shelf with a thickness of 10 mm", {"sizes": [size("thickness", 10)]}),
    ("Bracket for a shelf, thickness 10 mm", {"sizes": [size("thickness", 10)]}),
    ("Wall bracket, 2 M4 screws with a length of 50 mm", {"sizes": [size("length", 50)]}),
    ("Wall bracket with holes for hidden screws", {"screws": screws(2)}),
    ("Two brackets for the wall, 5 kg", {}),
    ("2 brackets for the wall, 5 kg", {}),
    ("Zwei Regalwinkel für 20 kg", {"load": kilos(20)}),
    ("Wall bracket with an arm", {}),
    ("Wall bracket for 5 kg with M4 screws, 40 mm", {"sizes": [size("length", 40)]}),
    ("Wandwinkel für 5 kg, 2 Schrauben mit 40 mm", {"sizes": [size("length", 40)]}),
    ("Wall bracket for 5 kg, 2 screws M4, 40 mm", {"sizes": [size("length", 40)]}),
    ("Wandwinkel für 5 kg, 2 Schrauben M4, 40 mm", {"sizes": [size("length", 40)]}),
    ("Light 5 kg wall bracket", {}),
    ("Wall bracket for 5 kg. Light, 60 mm wide", {"sizes": [size("width", 60)]}),
    ("A light wall bracket for 5 kg", {}),
    ("Wall bracket, 5 kg, light weight", {}),
    ("A wall bracket for a light, 5 kg", {}),
    ("Wall bracket for more than 5 kg", {}),
    ("Shelf bracket for a 10 mm thick shelf", {"sizes": [size("thickness", 10)]}),
    ("Bracket for a wall that is 10 mm thick", {"sizes": [size("thickness", 10)]}),
    ("Bracket for a 200 mm long shelf", {"sizes": [size("length", 200)]}),
    ('זווית למדף בעובי 20 מ"מ', {"sizes": [size("thickness", 20)]}),
]


def bracket_for(text: str, said: dict[str, Any]) -> dict[str, Any] | None:
    understood = facts(**({"shape": "bracket", "load": kilos(5)} | said))
    return usual_design(Understanding.model_validate(understood), text)


@pytest.mark.parametrize(("text", "said"), PLAIN_BRACKETS, ids=[t for t, _ in PLAIN_BRACKETS])
def test_a_plain_bracket_has_a_tested_design(text: str, said: dict[str, Any]) -> None:
    assert bracket_for(text, said)


@pytest.mark.parametrize(("text", "said"), OTHER_BRACKETS, ids=[t for t, _ in OTHER_BRACKETS])
def test_other_brackets_are_left_to_the_ai(text: str, said: dict[str, Any]) -> None:
    """Small words decide about the shape of a bracket. Our design would leave them out without a
    word, so only a text in which every word is known gets it."""
    assert bracket_for(text, said) is None


def test_three_screws_keep_their_places() -> None:
    text = "A wall bracket holding 5 kg, with three M4 screws"
    result = ask(text, facts(shape="bracket", screws=screws(3), load=kilos(5)))
    assert result.recipe
    assert {"hole_edge", "hole_top", "hole_low"} <= {p.id for p in result.recipe.parameters}


def test_a_bracket_without_a_load_says_that_it_is_not_checked() -> None:
    result = ask("a wall bracket with two M4 screws", facts(shape="bracket", screws=screws(2)))
    assert result.recipe
    assert "the strength is not checked" in result.message
    question = {"about": "load", "text": "How much should it hold?", "choices": ["5 kg", "20 kg"]}
    understood = facts(shape="bracket", wish="unclear", questions=[question])
    assert ask("a wall bracket", understood).kind == "questions"
