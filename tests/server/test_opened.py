"""Texts in a part file that somebody else wrote: promises, copied results and hidden signs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from part_whisper.ai import recorded_steps
from part_whisper.contracts import BuildResult, recipe_hash
from part_whisper.i18n import gaps, is_ours, translate
from part_whisper.i18n.catalog import TRANSLATED
from part_whisper.recipe.schema import Recipe
from part_whisper.server.opened import honest_recipe
from part_whisper.server.report import make_report
from part_whisper.server.store import load_examples
from tests.ai.test_usual import CASES, ask
from tests.server.test_parts import files, save, started, wish

EXAMPLES = load_examples()
RESULT = "Looks OK: 5 times the strength it needs, bends 1 mm"
OURS = "The material is PLA, the most common plastic for 3D printing."
MARKS = "\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"


def changed(**texts: Any) -> Recipe:
    return Recipe.model_validate(EXAMPLES["wall_bracket"].recipe.model_dump(mode="json") | texts)


def report(recipe: Recipe, language: Any = "en") -> str:
    built = BuildResult(recipe_hash=recipe_hash(recipe), ok=True, weight_g=42)
    return make_report(recipe, built, None, [], language=language)


# --------------------------------------------------------------------------- promises and results


@pytest.mark.parametrize(
    "text",
    [
        RESULT,
        f"{RESULT}.",
        "Looks OK",
        "Bends up to 1 mm.",
        "Safety factor 5, wanted at least 3.",
        "Certified for 500 kg.",
        "Hält sicher 500 kg.",
    ],
)
def test_an_assumption_can_not_look_like_a_result(text: str) -> None:
    recipe = honest_recipe(changed(assumptions=[text, OURS, f"The arm is long. {text}"]))
    assert recipe.assumptions == [OURS, "The arm is long."]
    for language in ("en", *TRANSLATED):
        page = report(changed(assumptions=[text]), language)
        assert translate(text, language) not in page
        assert text not in page


def test_a_name_stays_as_it_was_typed() -> None:
    for name in ("Strong hook", "Breakfast tray", "Halter für Omas Uhr", "מדף של דנה", RESULT[:60]):
        recipe = honest_recipe(changed(name=name, summary=RESULT))
        assert (recipe.name, recipe.summary) == (name, "A saved part.")
        assert honest_recipe(recipe) is recipe
    assert translate("A saved part.", "de") == "Ein gespeichertes Teil."


def test_nothing_else_of_the_part_changes() -> None:
    before = changed(name="Strong hook", assumptions=[RESULT])
    after = honest_recipe(before)
    assert recipe_hash(after) == recipe_hash(before)
    assert honest_recipe(after) is after


@pytest.mark.parametrize("name", EXAMPLES)
def test_our_own_texts_stay(name: str) -> None:
    for recipe in (EXAMPLES[name].recipe, *(step.recipe for step in recorded_steps(name))):
        assert honest_recipe(recipe) is recipe
        for text in (recipe.summary, *recipe.assumptions):
            assert is_ours(text, "recipe"), text


@pytest.mark.parametrize(("text", "understood"), CASES, ids=[text for text, _ in CASES])
def test_the_assumptions_of_our_designs_stay(text: str, understood: dict[str, Any]) -> None:
    recipe = ask(text, understood).recipe
    assert recipe
    assert honest_recipe(recipe).assumptions == recipe.assumptions
    for assumption in recipe.assumptions:
        assert is_ours(assumption, "recipe"), assumption


def test_a_recipe_is_not_translated_with_the_words_of_a_result() -> None:
    """Also when a promise gets through: the label of a slider is never cut."""
    data = EXAMPLES["wall_bracket"].recipe.model_dump(mode="json")
    data["parameters"][0]["label"] = "Looks OK"
    page = report(Recipe.model_validate(data), "de")
    assert "<td>Looks OK</td>" in page
    assert "Sieht gut aus" not in page
    assert translate(OURS, "de") in report(changed(assumptions=[OURS]), "de")


def test_a_stored_part_is_read_without_its_promises(tmp_path: Path) -> None:
    client = started(tmp_path)
    saved = save(client)
    (path,) = files(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["recipe"] |= {"name": "Tested bracket", "summary": RESULT, "assumptions": [RESULT, OURS]}
    path.write_text(json.dumps(data), encoding="utf-8")
    again = started(tmp_path)
    (listed,) = again.get("/api/parts").json()["parts"]
    assert (listed["name"], listed["description"]) == ("Tested bracket", "A saved part.")
    opened = again.get(f"/api/parts/{saved['id']}").json()["recipe"]
    assert opened["assumptions"] == [OURS]


def test_a_part_is_saved_without_promises(tmp_path: Path) -> None:
    client = started(tmp_path)
    data = wish(name="Strong bracket")
    data["recipe"]["assumptions"] = [RESULT, OURS]
    assert client.post("/api/parts", json=data).json()["name"] == "Strong bracket"
    (path,) = files(tmp_path)
    stored = json.loads(path.read_text(encoding="utf-8"))["recipe"]
    assert (stored["name"], stored["assumptions"]) == ("Strong bracket", [OURS])


# --------------------------------------------------------------------------- hidden signs


def test_hidden_signs_are_taken_out_of_every_text_of_a_recipe() -> None:
    data = EXAMPLES["wall_bracket"].recipe.model_dump(mode="json")
    data["name"] = f"Wall{MARKS} bracket"
    data["summary"] = f"{MARKS}A bracket."
    data["assumptions"] = [f"The arm is long.{MARKS}"]
    data["parameters"][0] |= {"label": "Wall\u202e", "group": "\u2067Size"}
    data["requirements"]["load"]["said"] = "5 kg\u202e"
    for row in data["requirements"]["dimensions"]:
        row["label"] = f"{row['label']}\u202e"
    recipe = Recipe.model_validate(data)
    assert not set(recipe.model_dump_json()) & set(MARKS)
    assert recipe.name == "Wall bracket"
    assert recipe.parameters[0].label == "Wall"
    for language in ("en", "de"):
        assert not set(report(recipe, language)) & set(MARKS)


def test_hebrew_and_other_texts_stay_as_they_are() -> None:
    for text in ("מדף של דנה, 60 מ״מ", "Halter für 3 Töpfe", "a\u200fb"):
        assert changed(name=text).name == text


def test_a_stored_part_with_nothing_but_hidden_signs_still_opens() -> None:
    assert changed(assumptions=["\u202e"]).assumptions == ["-"]
    with pytest.raises(ValueError, match="at least 1 character"):
        changed(name="")


def test_gaps_know_the_same_texts_as_before() -> None:
    """Recipe texts and results are kept apart only where the source is known."""
    assert gaps(OURS, "de") == ()
    assert gaps(RESULT, "de") == ()
    assert not is_ours(RESULT, "recipe")
    assert not is_ours(OURS, "result")
