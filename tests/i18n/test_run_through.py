"""No English sentence of our own comes through: real parts, checks and recorded chats."""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any

import pytest

from part_whisper.ai import recorded_steps
from part_whisper.checks import make_lighter, run_checks
from part_whisper.contracts import CheckSettings, PrinterSettings
from part_whisper.geometry import build_part as build
from part_whisper.geometry import describe
from part_whisper.i18n import gaps, translate
from part_whisper.i18n.catalog import TRANSLATED, catalog
from part_whisper.server.report import make_report
from part_whisper.server.store import load_examples
from tests.ai.test_usual import CASES, ask

EXAMPLES = load_examples()
TEXTS = {
    "message", "label", "group", "name", "summary", "description", "category", "assumptions",
    "headline", "reason", "explanation", "sentence", "suggestion", "warnings", "not_checked",
    "asked", "got", "detail", "text", "reply", "alternative", "changes", "problems",
}  # fmt: skip
"""The fields that the browser translates too, see web/src/i18n/answers.ts"""


def shown(answer: Any, field: str = "") -> Iterator[str]:
    if isinstance(answer, dict):
        for name, value in answer.items():
            yield from shown(value, name)
    elif isinstance(answer, list | tuple):
        for value in answer:
            yield from shown(value, field)
    elif isinstance(answer, str) and field in TEXTS and answer:
        yield answer


def untranslated(*answers: Any) -> dict[str, tuple[str, ...]]:
    texts = {text for answer in answers for text in shown(answer.model_dump())}
    return {text: gaps(text, "he") + gaps(text, "de") for text in texts if gaps(text, "he")}


def quiet(_share: float, _text: str) -> None:
    pass


@pytest.mark.parametrize("name", EXAMPLES)
def test_examples_and_their_checks(name: str) -> None:
    example = EXAMPLES[name]
    part = build(example.recipe)
    built = describe(part)
    checks = run_checks(part, CheckSettings(), quiet)
    assert untranslated(example, built, checks) == {}
    for language in ("de", "he"):
        page = make_report(example.recipe, built, checks, [], language=language)
        words = re.sub(r"<style>.*?</style>|<[^>]*>", "\n", page)
        assert not re.findall(r"\b(?:the|and|with|this|is|are|of)\b", words)


@pytest.mark.parametrize(("text", "understood"), CASES, ids=[text for text, _ in CASES])
def test_our_own_designs(text: str, understood: dict[str, Any]) -> None:
    answer = ask(text, understood)
    assert answer.recipe is not None
    part = build(answer.recipe)
    checks = run_checks(part, CheckSettings(), quiet)
    assert untranslated(answer, describe(part), checks) == {}


def test_an_overloaded_part_on_a_small_printer() -> None:
    recipe = EXAMPLES["wall_bracket"].recipe.model_copy(deep=True)
    assert recipe.requirements.load
    recipe.requirements.load = recipe.requirements.load.model_copy(
        update={"mass_kg": None, "force_n": 2000}
    )
    settings = CheckSettings(printer=PrinterSettings(bed_mm=(50, 50, 50)))
    part = build(recipe)
    assert untranslated(describe(part), run_checks(part, settings, quiet)) == {}


@pytest.mark.slow
def test_the_recorded_chat_and_the_search_for_less_weight() -> None:
    steps = recorded_steps("wall_bracket")
    assert steps
    told: list[str] = []
    lighter = make_lighter(
        steps[0].recipe, CheckSettings(), build, lambda _share, text: told.append(text)
    )
    assert untranslated(*steps, lighter) == {}
    assert [text for text in told if gaps(text, "he")] == []


def test_the_check_is_as_careful_in_every_language() -> None:
    """Nothing promises strength. These words would say more than the English ones."""
    careful = "This is a rough guide. It can't prove that the part is strong enough for real use."
    assert "nicht beweisen" in translate(careful, "de")
    assert "לא" in translate(careful, "he")
    assert translate("Looks OK", "de") == "Sieht gut aus"
    strong = {"de": r"\b[Ss]icher\b|[Gg]arant", "he": r"\bבטוח\b|מובטח"}
    for entry in catalog().groups["headline"]:
        for language in TRANSLATED:
            assert not re.search(strong[language], translate(entry.english, language))
