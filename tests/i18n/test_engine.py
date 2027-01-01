"""How an English text finds its entry, and what stands in the holes of the translation."""

from __future__ import annotations

import time

import pytest

from part_whisper.ai.describe import part_name
from part_whisper.i18n import CatalogError, gaps, number, translate
from part_whisper.i18n.catalog import PLURAL_FORMS, TRANSLATED, Entry, Hole, catalog, check, parse

LTR, AUTO, END = "\u2066", "\u2068", "\u2069"


def plain(text: str) -> str:
    """In Hebrew, with common spaces"""
    return translate(text, "he").replace("\u00a0", " ")


def holes(line: tuple[str | Hole, ...]) -> set[str]:
    return {part.name for part in line if isinstance(part, Hole)}


def read(text: str) -> None:
    groups: dict[str, list[Entry]] = {}
    parse(text, "test", groups)
    check(groups)


def test_every_entry_is_complete() -> None:
    """Reading the catalog already checks this. Here it is in one place, entry by entry."""
    assert len(catalog().entries) > 1000
    for entry in catalog().entries:
        for language in TRANSLATED:
            lines = [line for key, line in entry.lines.items() if key.split(".")[0] == language]
            assert lines, entry.place
            for line in lines:
                assert holes(line) == set(entry.kinds), f"{entry.place}: {entry.english}"
                for part in line:
                    if isinstance(part, Hole) and part.plural:
                        assert len(part.plural) == PLURAL_FORMS[language], entry.place


@pytest.mark.parametrize(
    "text",
    [
        "en: One\nde: Eins",
        "en: {a} of\nde: {b} von\nhe: {a} מ",
        "en: {a:nothing}\nde: {a}\nhe: {a}",
        "en: {a} x\nde: {a#ein x} y\nhe: {a}",
    ],
    ids=["no Hebrew", "another name", "unknown group", "one plural form"],
)
def test_a_wrong_entry_is_refused(text: str) -> None:
    with pytest.raises(CatalogError):
        read(f"[sentence]\n{text}\n")


def test_what_a_user_wrote_stays() -> None:
    for text in ("Halter für Omas Uhr", "מדף של דנה", "My funny thingy.", "42", "", "M4"):
        assert translate(text, "de") == text
        assert translate(text, "he") == text
        assert translate(text, "en") == text


def test_numbers_are_written_as_the_user_writes_them() -> None:
    assert number("4.5 mm", "de") == "4,5 mm"
    assert number("1,234.5 mm", "de") == "1.234,5 mm"
    assert number("4.5 mm", "he") == f"{LTR}4.5 mm{END}"
    assert number("4.5 mm", "en") == "4.5 mm"


def test_a_number_stays_on_one_line_with_its_unit() -> None:
    assert "60\u00a0x\u00a050\u00a0x\u00a060\u00a0mm" in translate(
        "Largest size 60 x 50 x 60 mm", "de"
    )
    assert "\u00a0" not in translate("Largest size 60 x 50 x 60 mm", "en")


def test_several_unknown_sentences_stay_one_text() -> None:
    """Their order must not be turned around by marks around each of them."""
    text = "My own first sentence. And my second one."
    assert translate(text, "he") == text


def test_sizes_run_from_left_to_right_in_hebrew() -> None:
    text = plain("Largest size 60 x 50 x 60 mm")
    assert f"{LTR}60 x 50 x 60 mm{END}" in text
    below = plain("Blade width: -5 mm")
    assert f"{AUTO}Blade{END}" in below
    assert f"{LTR}-5 mm{END}" in below
    for mark in (LTR, AUTO):
        assert mark not in translate("Blade width: -5 mm", "de")


@pytest.mark.parametrize(
    ("count", "german", "hebrew"),
    [(1, "fehlt 1 Loch", "חסר חור אחד"), (2, "fehlen 2 Löcher", "חסרים שני חורים"),
     (5, "fehlen 5 Löcher", "חסרים 5 חורים")],
)  # fmt: skip
def test_plural_forms(count: int, german: str, hebrew: str) -> None:
    text = f"{count} hole{'' if count == 1 else 's'} {'is' if count == 1 else 'are'} missing"
    text += " in the finished part."
    assert german in translate(text, "de")
    assert hebrew in translate(text, "he")


def test_nothing_from_outside_can_turn_the_text_around() -> None:
    """A name with its own direction marks can't reorder the sentence around it."""
    text = translate("Blade\u202e\u2067 width: 20 mm", "he")
    assert "\u202e" not in text
    assert "\u2067" not in text
    assert text.count(END) == text.count(LTR) + text.count(AUTO)


def test_hostile_texts_take_no_time() -> None:
    texts = [
        "A " * 2900,
        "1," * 2900,
        "1 x " * 1400 + "mm",
        "Plate, " * 700 + ".",
        "Blade width: " * 400,
        "{" * 3000,
        "Added: “" * 600,
        "holes, " * 400 + "and holes; " * 200,
        "a " * 100_000,
    ]
    for text in texts:
        start = time.perf_counter()
        translate(text, "he")
        assert time.perf_counter() - start < 3, text[:20]


def test_gaps_name_what_is_missing() -> None:
    assert gaps("Blade width: 20 mm", "de") == ("Blade",)
    assert gaps("Wall thickness", "de") == ()


def test_a_name_from_a_user_has_no_entry_by_chance() -> None:
    assert translate(part_name("Shelf for Anna"), "de") == "Shelf for Anna"
