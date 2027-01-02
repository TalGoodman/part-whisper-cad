"""How an English text finds its entry, and what stands in the holes of the translation."""

from __future__ import annotations

import time

import pytest

from part_whisper.ai.describe import part_name
from part_whisper.i18n import CatalogError, Language, Translator, gaps, number, translate
from part_whisper.i18n.catalog import PLURAL_FORMS, TRANSLATED, Entry, Hole, catalog, check, parse
from part_whisper.i18n.engine import (  # pyright: ignore[reportPrivateUsage]
    BUDGET,
    LONGEST,
    _translate,
)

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


ENGLISH = "The bracket stands on the desk, and a cable runs behind it to the wall. "
HOSTILE = [
    "“a” can't be measured. " * 9 + "Zz q.",
    "“a” can't be measured. " * 12 + "Zz q.",
    "“a” can't be measured. " * 200,
    "A. " * 300,
    "Ab cd. " * 343,
    (ENGLISH * 60)[:4000],
    (ENGLISH * 60)[:LONGEST],
    "A " * 1450,
    "1," * 1450,
    "1 x " * 740 + "mm",
    "Plate, " * 400 + ".",
    "with " + "a slot, " * 370,
    "Blade width: " * 230,
    "{" * 3000,
    "Added: “" * 370,
    "Not done as you asked: " + "a slot; " * 360,
    "holes, " * 200 + "and holes; " * 100,
    "The angle of “" + "“a” " * 700 + "” is 3°. It must lie between 1° and 2°.",
    "a " * 100_000,
]


@pytest.mark.parametrize("language", TRANSLATED)
def test_hostile_texts_take_no_time(language: Language) -> None:
    """Each took up to minutes before there was a budget. Now about 0.03 s, measured alone."""
    translate("The catalog is read.", language)
    for text in HOSTILE:
        start = time.perf_counter()
        translate(text, language)
        assert time.perf_counter() - start < 0.3, text[:40]


@pytest.mark.parametrize("size", [LONGEST, 10_000])
def test_a_whole_request_has_a_limit_too(size: int) -> None:
    """The largest texts that /api/texts takes, and the largest ones that are searched at all"""
    texts = [f"{number} {'“a” ' * size}"[:size] for number in range(100)]
    texts += [f"“{number}” can't be measured. {'Ab cd. ' * size}"[:size] for number in range(100)]
    write = Translator("de")
    start = time.perf_counter()
    done = [write(text) for text in texts]
    assert time.perf_counter() - start < 4  # about 1 s alone
    assert done[-1] == texts[-1]  # the budget was used up before


def test_our_own_texts_stay_far_below_the_budget() -> None:
    long = (
        "It has 60.4 times the strength it needs for this load when it is printed lying on its "
        "left side, and 3 times is wanted. Printed in another direction, it can be much weaker."
    )
    assert _translate(long, "de").cost < BUDGET / 5
    write = Translator("de")
    for _ in range(300):  # more than one report or one answer holds
        assert write("The material is PLA, the most common plastic for 3D printing.")[:3] == "Das"


def test_a_text_inside_a_text_is_translated_once() -> None:
    once = "“Arm” can't be measured. The part has no load any more."
    assert gaps(once, "de") == ()
    assert gaps(f"“Arm” can't be measured. {once}", "de") == ()
    assert gaps("“Arm” can't be measured. “Arm” can't be measured. Zz q.", "de") == ("Zz q",)


def test_gaps_name_what_is_missing() -> None:
    assert gaps("Blade width: 20 mm", "de") == ("Blade",)
    assert gaps("Wall thickness", "de") == ()


def test_a_name_from_a_user_has_no_entry_by_chance() -> None:
    assert translate(part_name("Shelf for Anna"), "de") == "Shelf for Anna"


@pytest.mark.parametrize(
    "text",
    [
        "Plate, 80 x 60 x 8 mm, with a triangular opening, 20 x 17.3 mm.",
        "Plate, 80 x 60 x 8 mm, with 2 triangular openings, 20 x 17.3 mm and a round recess, "
        "12 mm wide.",
        "Wheel, 60 x 60 x 12 mm, with a groove all around, 3 mm wide.",
        "Wheel, 60 x 60 x 12 mm, with 2 grooves all around, 3 mm wide.",
        "Plate, 80 x 60 x 8 mm, with a cutout, 30 x 20 mm.",
        "The holes for M4 screws have to stay, because you asked for it. Say a new value if it "
        "should change.",
        "The part has to print without supports, because you asked for it. Say a new value if it "
        "should change.",
        "Which load should the part hold? Write it as one number, such as 5 kg.",
        "Not done as you asked: a slot for the edge of the 1.6 mm board; 6 holes of 17 mm (there "
        "are 12); 4 compartments.",
        "Not done as you asked: screws that hold in the plastic (the holes go through the part, "
        "so they are wide enough for the whole screw).",
        "Not done as you asked: the weight of 200 g (taken for the part itself). The strength "
        "check uses 5 kg.",
        "Divider lower than the rim by",
        "Lower than the rim by",
    ],
)
def test_whole_sentences_of_the_chat(text: str) -> None:
    """These are put together from several entries, so each piece alone proves too little."""
    for language in TRANSLATED:
        assert set(gaps(text, language)) <= {"Wheel"}, translate(text, language)


@pytest.mark.parametrize("language", TRANSLATED)
@pytest.mark.parametrize(
    "text",
    [
        "0.161 in is tight for an M4 screw. 0.177 in fits.",
        "It is 1.575 in too wide.",
        "That is 0.157 in too little.",
        "The thinnest wall is 0.014 in. At least 0.047 in is wanted.",
        "The thinnest wall is 0.014 in, but one printed line is already 0.016 in wide.",
    ],
)
def test_a_warning_in_inches_is_translated_too(text: str, language: Language) -> None:
    """ " in" is also a small English word, so the words that can follow the unit must be known."""
    result = translate(text, language).replace("\u00a0", " ")
    words = ("tight", "too", "wall", "wanted", "least", "already", "fits", " is ")
    assert not [word for word in words if word in result], result
    assert not gaps(text, language)
