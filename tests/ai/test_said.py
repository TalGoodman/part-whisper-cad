"""What counts as said by the user, in three languages."""

from __future__ import annotations

import pytest

from part_whisper.ai import said
from part_whisper.ai.facts import special_use_in


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (60, "60 mm wide"),
        (80, "8 x 6 cm"),
        (60, "8 x 6 cm"),
        (42.5, "außen 42,5 mm"),
        (25.4, 'a 1" peg'),
        (38.1, "1.5 inches deep"),
        (6.35, "1/4 inch thick"),
        (38.1, "1 1/2 in"),
        (100, 'לוח 100 על 60 מ"מ'),
        (120, 'ברוחב 12 ס"מ'),
        (50, "fünf cm breit"),
    ],
)
def test_sizes_that_were_said(value: float, text: str) -> None:
    assert said.said_length(value, text)


@pytest.mark.parametrize(
    ("value", "text"),
    [(61, "60 mm wide"), (4, "two M4 screws"), (5, "holds my coat"), (600, "60 mm wide")],
)
def test_sizes_that_were_not_said(value: float, text: str) -> None:
    assert not said.said_length(value, text)


@pytest.mark.parametrize(
    ("old", "new", "text"),
    [
        (60, 80, "make it 80 mm wide"),
        (60, 70, "10 mm wider"),
        (60, 50, "1 cm schmaler"),
        (60, 120, "twice as wide"),
        (60, 72, "20 % wider"),
        (60, 30, "half the width"),
    ],
)
def test_changes_that_were_asked_for(old: float, new: float, text: str) -> None:
    assert said.said_change(old, new, text, "width")


@pytest.mark.parametrize(
    ("old", "new", "text"),
    [
        (60, 90, "add a fillet of 5 mm"),
        (60, 58, "round the corners by 2 mm"),
        (60, 120, "add 2 more holes"),
        (60, 120, "add two more holes"),
        (60, 70, "make the holes bigger"),
        (60, 62, "add a 2 mm groove"),
        (60, 70, "add a scale to the side"),
        (60, 5, "it must hold 5 kg"),
    ],
)
def test_changes_that_were_not_asked_for(old: float, new: float, text: str) -> None:
    assert not said.said_change(old, new, text, "width")


@pytest.mark.parametrize(
    ("text", "use"),
    [
        ("a swing for my son", "holds_people"),
        ("Halter für die Schaukel", "holds_people"),
        ("בסיס לנדנדה", "holds_people"),
        ("phone holder for my car", "vehicle"),
        ("Halterung am Fahrrad", "vehicle"),
        ("a bolt-on carabiner anchor", "climbing"),
        ("mount for the compressed air tank", "pressure"),
        ("an eye for the hoist", "lifting"),
        ("bracket for a wheelchair", "medical"),
        ("wheel for a toy car", None),
        ("a card holder", None),
        ("shelf for my guitar", None),
    ],
)
def test_words_of_special_uses(text: str, use: str | None) -> None:
    assert special_use_in(text) == use


@pytest.mark.parametrize(
    ("new", "text", "said_instead"),
    [
        (50, "make the width 80 mm", 80),
        (50, "set the width to 80", 80),
        (50, "width 8 cm please", 80),
        (20, "the width is 1 inch now", 25.4),
        (50, "mach die Breite 80 mm", 80),
        (50, 'תעשה את הרוחב 80 מ"מ', 80),
        (80, "make the width 80 mm", None),
        (80, "make the width 8 cm", None),
        (76, "10 mm wider", None),
        (150, "twice as wide", None),
        (100, "20 percent thicker", None),
        (100, "a bit wider", None),
        (100, "add 5 mm to the width", None),
        (100, "make the 2 holes fit a wide plate", None),
        (100, "10 mm breiter", None),
        (100, 'רחב יותר ב 10 מ"מ', None),
    ],
)
def test_a_clear_size_leaves_no_room_for_another(
    new: float, text: str, said_instead: float | None
) -> None:
    assert said.other_size_said(new, text) == said_instead


@pytest.mark.parametrize(
    "text",
    [
        "a holder with two screws",
        "ein Halter mit 2 Schrauben",
        "it carries 2 kg",
        "rack for 2 pens",
    ],
)
def test_a_number_of_things_is_no_length(text: str) -> None:
    assert not said.said_length(2, text)


@pytest.mark.parametrize("text", ["2 mm thick", "a plate 40 x 2", "40 long and 2 thick", "zwei mm"])
def test_lengths_without_a_unit_still_count(text: str) -> None:
    assert said.said_length(2, text)


@pytest.mark.parametrize(
    ("text", "sizes"),
    [
        ("washer 30x8.4x3", (30, 8.4, 3)),
        ("Scheibe 30 x 8,4 x 3 mm", (30, 8.4, 3)),
        ('דיסקית 3x1x0.5 ס"מ', (30, 10, 5)),
        ("plate 60x80x3", None),
        ("plate 60x40", None),
    ],
)
def test_a_list_of_a_ring(text: str, sizes: tuple[float, float, float] | None) -> None:
    assert said.size_list(text) == sizes


@pytest.mark.parametrize(
    ("text", "count"),
    [("4 screws", 4), ("mit vier Schrauben", 4), ("עם שני ברגים", 2), ("some screws", None)],
)
def test_the_number_of_screws(text: str, count: int | None) -> None:
    assert said.count_before(text, r"screws?|schrauben?|ברגים") == count


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("a quarter inch thick", [("thickness", 6.35)]),
        ("half an inch thick", [("thickness", 12.7)]),
        ("1 1/2 inch high", [("height", 38.1)]),
        ("3/8 in wide", [("width", 9.525)]),
        ("2 cm hoch und 5,5 cm breit", [("height", 20), ("width", 55)]),
        ('גובה 20 מ"מ', [("height", 20)]),
        ("some inches wide", []),
        ("1/0 inch wide", []),
    ],
)
def test_sizes_beside_their_name_are_read(text: str, expected: list[tuple[str, float]]) -> None:
    assert said.named_sizes(text) == [(name, pytest.approx(mm)) for name, mm in expected]
